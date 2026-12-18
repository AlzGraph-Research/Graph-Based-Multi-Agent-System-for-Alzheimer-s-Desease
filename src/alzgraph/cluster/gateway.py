"""A free, OpenAI-compatible "makeshift API" for the agents' LLM calls. No API key is
bought and no API is billed.

It answers `POST /v1/chat/completions` (with `response_format` JSON-schema structured
output), which is all `alzgraph.agents.llm.OpenAILLM` uses. Point the app at it with:

    LLM_BASE_URL=http://<gateway>:8800/v1   LLM_API_KEY=$GATEWAY_TOKEN   LLM_MODEL=auto

Behind it is a load-balanced pool of free backends:

- `claude-code`: the Claude Code CLI in headless mode (`claude -p --json-schema ...`),
  signed in with your Claude Pro/Max subscription (`claude` login, or the long-lived token
  from `claude setup-token` as CLAUDE_CODE_OAUTH_TOKEN). ANTHROPIC_API_KEY and
  ANTHROPIC_AUTH_TOKEN are removed from its environment, so it can never fall back to
  billed API usage.
- `gemini-cli`: the official Gemini CLI in headless mode (`gemini -p ... --output-format
  json`), free with a personal Google login (or a free AI Studio key).
- `gemini-api`: the Gemini API with a FREE AI Studio key (GEMINI_API_KEY from a project
  without billing). Note that on the free tier Google may use prompts to improve its
  products: the prompts here are public-database facts, no patient data.
- `upstream`: another gateway (e.g. one on a laptop where Claude Code is signed in),
  reached over the tailnet.

Keep the gateway inside your tailnet (it binds 127.0.0.1 by default) and use it for your
own research runs: a personal Claude subscription may not be used to serve other people,
so the public demo should use only the Gemini backends.

The pool sends each request to the healthy backend with the fewest calls in flight
(weighted), retries once on invalid JSON, and fails over to the next backend. A backend
that hits a usage limit cools down for `limit_cooldown_s`; one with a daily cap stops for
the day once it is reached.
"""

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import date

logger = logging.getLogger(__name__)

LIMIT_HINTS = re.compile(r"rate.?limit|usage limit|quota|429|resource.?exhausted|too many requests|"
                         r"limit reached|exceeded", re.IGNORECASE)


class BackendError(RuntimeError):
    def __init__(self, message: str, limited: bool = False):
        super().__init__(message)
        self.limited = limited


def _strip_fences(text: str) -> str:
    text = text.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if m:
        return m[1]
    # a model that wrapped the JSON in prose: take the outermost object
    if not text.startswith("{"):
        a, b = text.find("{"), text.rfind("}")
        if a != -1 and b > a:
            return text[a:b + 1]
    return text


def check_json(text: str, schema: dict | None) -> str:
    """`text` as compact JSON, checked against the schema's top-level required keys.
    (The client validates fully with its pydantic model.)"""
    try:
        obj = json.loads(_strip_fences(text))
    except json.JSONDecodeError as e:
        raise BackendError(f"not JSON: {e}") from e
    if schema:
        if schema.get("type") == "object" and not isinstance(obj, dict):
            raise BackendError("JSON is not an object")
        missing = [k for k in schema.get("required", []) if isinstance(obj, dict) and k not in obj]
        if missing:
            raise BackendError(f"JSON misses required keys {missing}")
    return json.dumps(obj, ensure_ascii=False)


def schema_instructions(schema: dict | None) -> str:
    if not schema:
        return ""
    return ("\n\nAnswer with ONE JSON object only, no prose and no code fences. It must "
            "validate against this JSON Schema:\n" + json.dumps(schema, separators=(",", ":")))


def _clean_env(drop: tuple[str, ...]) -> dict:
    return {k: v for k, v in os.environ.items() if k not in drop}


def _run(cmd: list[str], stdin: str, env: dict, timeout: float) -> str:
    # resolve on PATH first: on Windows the CLIs are `claude.cmd` / `gemini.cmd`, which
    # CreateProcess does not find from the bare name
    cmd = [shutil.which(cmd[0], path=env.get("PATH")) or cmd[0], *cmd[1:]]
    with tempfile.TemporaryDirectory(prefix="alzgraph-llm-") as cwd:  # no project files
        try:
            p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, env=env,
                               cwd=cwd, timeout=timeout)
        except subprocess.TimeoutExpired as e:
            raise BackendError(f"{cmd[0]} timed out after {timeout:.0f}s") from e
        except FileNotFoundError as e:
            raise BackendError(f"{cmd[0]} is not installed") from e
    if p.returncode != 0:
        msg = (p.stderr or p.stdout or "").strip()[-500:]
        raise BackendError(f"{cmd[0]} exit {p.returncode}: {msg}", limited=bool(LIMIT_HINTS.search(msg)))
    return p.stdout


# --- backends ---------------------------------------------------------------------------

@dataclass
class Backend:
    name: str
    family: str  # "claude" | "gemini"
    weight: float = 1.0
    max_concurrent: int = 2
    daily_cap: int | None = None
    timeout_s: float = 180.0
    in_flight: int = 0
    cooldown_until: float = 0.0
    used_today: int = 0
    day: date = field(default_factory=date.today)
    ok: int = 0
    failed: int = 0
    last_error: str | None = None

    def complete(self, system: str, user: str, schema: dict | None, model: str | None) -> str:
        raise NotImplementedError

    def status(self) -> dict:
        return {"name": self.name, "family": self.family, "in_flight": self.in_flight,
                "cooling_down_s": max(0, round(self.cooldown_until - time.time())),
                "used_today": self.used_today, "daily_cap": self.daily_cap, "ok": self.ok,
                "failed": self.failed, "last_error": self.last_error}


@dataclass
class ClaudeCodeBackend(Backend):
    """Claude Code headless mode on a Claude subscription (no API billing)."""
    binary: str = "claude"
    model: str | None = "sonnet"
    max_concurrent: int = 1

    def complete(self, system, user, schema, model):
        cmd = [self.binary, "-p", "--output-format", "json", "--no-session-persistence",
               "--tools", "", "--strict-mcp-config", "--system-prompt", system]
        if schema:
            cmd += ["--json-schema", json.dumps(schema, separators=(",", ":"))]
        m = model if model and model.startswith(("claude-", "sonnet", "opus", "haiku")) else self.model
        if m:
            cmd += ["--model", m]
        env = _clean_env(("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"))
        out = _run(cmd, user, env, self.timeout_s)
        try:
            data = json.loads(out)
        except json.JSONDecodeError as e:
            raise BackendError(f"claude printed no JSON: {out[:200]}") from e
        if data.get("is_error"):
            msg = str(data.get("result") or data.get("subtype") or "error")
            raise BackendError(f"claude: {msg[:300]}", limited=bool(LIMIT_HINTS.search(msg)))
        structured = data.get("structured_output")
        if structured is not None:
            return json.dumps(structured, ensure_ascii=False)
        return check_json(str(data.get("result", "")), schema)


@dataclass
class GeminiCliBackend(Backend):
    """The official Gemini CLI in headless mode (free with a Google login)."""
    binary: str = "gemini"
    model: str | None = None
    max_concurrent: int = 2

    def complete(self, system, user, schema, model):
        prompt = f"{system}{schema_instructions(schema)}\n\n---\n\n{user}"
        cmd = [self.binary, "-p", "-", "--output-format", "json"]
        m = model if model and model.startswith("gemini-") else self.model
        if m:
            cmd += ["-m", m]
        # never Vertex AI (billed): only the free Google login or a free AI Studio key
        env = _clean_env(("GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT",
                          "GOOGLE_APPLICATION_CREDENTIALS"))
        out = _run(cmd, prompt, env, self.timeout_s)
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            return check_json(out, schema)
        if data.get("error"):
            msg = json.dumps(data["error"])[:300]
            raise BackendError(f"gemini: {msg}", limited=bool(LIMIT_HINTS.search(msg)))
        return check_json(str(data.get("response", "")), schema)


@dataclass
class GeminiApiBackend(Backend):
    """The Gemini API with a free AI Studio key."""
    api_key: str = ""
    model: str = "gemini-flash-latest"
    max_concurrent: int = 4
    _client: object = None

    def complete(self, system, user, schema, model):
        from google import genai
        from google.genai import errors, types
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        config = types.GenerateContentConfig(system_instruction=system, temperature=0,
                                             response_mime_type="application/json"
                                             if schema else None,
                                             response_json_schema=schema)
        try:
            resp = self._client.models.generate_content(
                model=model if model and model.startswith("gemini-") else self.model,
                contents=user, config=config)
        except errors.APIError as e:
            raise BackendError(f"gemini-api: {e}"[:300], limited=e.code == 429) from e
        return check_json(resp.text or "", schema) if schema else (resp.text or "")


@dataclass
class UpstreamBackend(Backend):
    """Another gateway, e.g. on a laptop where Claude Code is signed in."""
    url: str = ""
    token: str | None = None
    proxy: str | None = None

    def complete(self, system, user, schema, model):
        import httpx
        body = {"model": model or "auto",
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}]}
        if schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "out", "schema": schema}}
        headers = {"authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            r = httpx.post(self.url.rstrip("/") + "/chat/completions", json=body,
                           headers=headers, timeout=self.timeout_s, proxy=self.proxy)
        except httpx.HTTPError as e:
            raise BackendError(f"upstream {self.url}: {e}") from e
        if r.status_code != 200:
            raise BackendError(f"upstream {r.status_code}: {r.text[:200]}",
                               limited=r.status_code == 429)
        return r.json()["choices"][0]["message"]["content"]


# --- the pool -------------------------------------------------------------------------

class NoBackend(RuntimeError):
    pass


class Pool:
    def __init__(self, backends: list[Backend], limit_cooldown_s: float = 600.0,
                 error_cooldown_s: float = 30.0, clock=time.time):
        self.backends = backends
        self.limit_cooldown_s = limit_cooldown_s
        self.error_cooldown_s = error_cooldown_s
        self.clock = clock
        self._cv = threading.Condition()

    def _eligible(self, family: str | None) -> list[Backend]:
        now, today = self.clock(), date.today()
        out = []
        for b in self.backends:
            if b.day != today:
                b.day, b.used_today = today, 0
            if family and b.family != family:
                continue
            if b.cooldown_until > now or (b.daily_cap is not None and b.used_today >= b.daily_cap):
                continue
            out.append(b)
        return out

    def _pick(self, family: str | None, tried: set[str], wait_s: float) -> Backend:
        deadline = time.monotonic() + wait_s
        with self._cv:
            while True:
                cands = [b for b in self._eligible(family) if b.name not in tried]
                if not cands:
                    raise NoBackend("no LLM backend is available (all cooling down, at their "
                                    "daily cap, or already tried)")
                free = [b for b in cands if b.in_flight < b.max_concurrent]
                if free:
                    b = min(free, key=lambda b: ((b.in_flight + 1) / b.weight, b.used_today))
                    b.in_flight += 1
                    b.used_today += 1
                    return b
                left = deadline - time.monotonic()
                if left <= 0:
                    raise NoBackend("all LLM backends are busy")
                self._cv.wait(min(left, 1.0))

    def complete(self, system: str, user: str, schema: dict | None = None,
                 model: str | None = None, wait_s: float = 120.0) -> tuple[str, str]:
        """Return (content, backend name)."""
        family = None
        if model and model != "auto":
            family = "claude" if model.startswith(("claude", "sonnet", "opus", "haiku")) else \
                "gemini" if model.startswith("gemini") else None
        tried: set[str] = set()
        errors: list[str] = []
        while True:
            try:
                b = self._pick(family, tried, wait_s)
            except NoBackend as e:
                raise NoBackend(f"{e}; errors: {' | '.join(errors) or 'none'}") from None
            tried.add(b.name)
            try:
                try:
                    text = b.complete(system, user, schema, model)
                except BackendError as e:
                    if e.limited or "not JSON" not in str(e) and "misses" not in str(e):
                        raise
                    text = b.complete(system, user + f"\n\nYour last answer was invalid "
                                      f"({e}). Answer with the JSON object only.", schema, model)
                with self._cv:
                    b.ok += 1
                    b.last_error = None
                return text, b.name
            except Exception as e:  # noqa: BLE001 - fail over to the next backend
                limited = isinstance(e, BackendError) and e.limited
                with self._cv:
                    b.failed += 1
                    b.last_error = str(e)[:300]
                    b.cooldown_until = self.clock() + (self.limit_cooldown_s if limited
                                                       else self.error_cooldown_s)
                errors.append(f"{b.name}: {e}"[:300])
                logger.warning("LLM backend %s failed: %s", b.name, e)
            finally:
                with self._cv:
                    b.in_flight -= 1
                    self._cv.notify_all()


def pool_from_env() -> Pool:
    """Backends from the environment (GATEWAY_BACKENDS, comma-separated; default: every
    backend whose CLI or key is present)."""
    names = [n.strip() for n in os.environ.get("GATEWAY_BACKENDS", "").split(",") if n.strip()]
    cap = lambda k: int(os.environ[k]) if os.environ.get(k) else None  # noqa: E731
    backends: list[Backend] = []
    if (not names and shutil.which("claude")) or "claude-code" in names:
        backends.append(ClaudeCodeBackend("claude-code", "claude",
                                          model=os.environ.get("CLAUDE_CODE_MODEL", "sonnet"),
                                          daily_cap=cap("CLAUDE_CODE_DAILY_CAP")))
    if (not names and shutil.which("gemini")) or "gemini-cli" in names:
        backends.append(GeminiCliBackend("gemini-cli", "gemini",
                                         model=os.environ.get("GEMINI_CLI_MODEL") or None,
                                         daily_cap=cap("GEMINI_CLI_DAILY_CAP")))
    if os.environ.get("GEMINI_API_KEY") and (not names or "gemini-api" in names):
        backends.append(GeminiApiBackend("gemini-api", "gemini",
                                         api_key=os.environ["GEMINI_API_KEY"],
                                         model=os.environ.get("GEMINI_API_MODEL",
                                                              "gemini-flash-latest"),
                                         daily_cap=cap("GEMINI_API_DAILY_CAP")))
    for i, url in enumerate(u for u in os.environ.get("GATEWAY_UPSTREAMS", "").split(",") if u):
        backends.append(UpstreamBackend(f"upstream-{i}", os.environ.get(
            "GATEWAY_UPSTREAM_FAMILY", "claude"), url=url.strip(),
            token=os.environ.get("GATEWAY_UPSTREAM_TOKEN"),
            proxy=os.environ.get("TAILNET_PROXY")))
    return Pool(backends)


def build_app(pool: Pool, token: str | None):
    import hmac

    from fastapi import Depends, FastAPI, HTTPException, Request

    def auth(request: Request) -> None:
        if token and not hmac.compare_digest(
                request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "bad gateway token")

    app = FastAPI(title="alzgraph free LLM gateway")

    @app.get("/health")
    def health():
        return {"backends": [b.status() for b in pool.backends]}

    @app.get("/v1/models", dependencies=[Depends(auth)])
    def models():
        ids = ["auto"] + sorted({b.family for b in pool.backends})
        return {"object": "list", "data": [{"id": i, "object": "model", "owned_by": "gateway"}
                                           for i in ids]}

    @app.post("/v1/chat/completions", dependencies=[Depends(auth)])
    def chat(body: dict):
        system_parts, user_parts = [], []
        for m in body.get("messages", []):
            content = m.get("content")
            if isinstance(content, list):
                content = "\n".join(p.get("text", "") for p in content if isinstance(p, dict))
            (system_parts if m.get("role") in ("system", "developer") else user_parts).append(
                str(content or ""))
        rf = body.get("response_format") or {}
        schema = None
        if rf.get("type") == "json_schema":
            schema = (rf.get("json_schema") or {}).get("schema")
        elif rf.get("type") == "json_object":
            schema = {"type": "object"}
        try:
            text, used = pool.complete("\n\n".join(system_parts), "\n\n".join(user_parts),
                                       schema, body.get("model"))
        except NoBackend as e:
            raise HTTPException(503, str(e)) from e
        return {"id": "chatcmpl-" + uuid.uuid4().hex, "object": "chat.completion",
                "created": int(time.time()), "model": used,
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": text,
                                         "refusal": None}}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}

    return app
