import json
import os
import stat
import sys

import pytest
from fastapi.testclient import TestClient

from alzgraph.cluster.gateway import (Backend, BackendError, ClaudeCodeBackend,
                                      GeminiCliBackend, NoBackend, Pool, build_app, check_json)

SCHEMA = {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]}


def fake_cli(tmp_path, name, stdout: str, code: int = 0):
    """A fake CLI that records its argv, stdin and environment, then prints `stdout`."""
    log = tmp_path / f"{name}.log"
    script = tmp_path / name
    script.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\n"
        f"open({str(log)!r}, 'w').write(json.dumps({{'argv': sys.argv[1:], "
        "'stdin': sys.stdin.read(), 'env': dict(os.environ)}))\n"
        f"sys.stdout.write({stdout!r})\nsys.exit({code})\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    if os.name == "nt":  # no shebangs on Windows: a .cmd wrapper, like the real npm CLIs
        wrapper = tmp_path / f"{name}.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{script}" %*\r\n')
        return str(wrapper), log
    return str(script), log


def test_check_json_strips_fences_and_checks_required():
    assert json.loads(check_json('```json\n{"x": 1}\n```', SCHEMA)) == {"x": 1}
    assert json.loads(check_json('Sure! {"x": 2} hope that helps', SCHEMA)) == {"x": 2}
    with pytest.raises(BackendError):
        check_json('{"y": 1}', SCHEMA)
    with pytest.raises(BackendError):
        check_json("no json here", SCHEMA)


def test_claude_code_uses_the_subscription_never_the_api(tmp_path, monkeypatch):
    out = json.dumps({"type": "result", "is_error": False, "result": "",
                      "structured_output": {"x": 7}})
    binary, log = fake_cli(tmp_path, "claude", out)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-never-be-used")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "also-not")
    b = ClaudeCodeBackend("claude-code", "claude", binary=binary)
    assert json.loads(b.complete("be terse", "question", SCHEMA, None)) == {"x": 7}
    seen = json.loads(open(log).read())
    assert "ANTHROPIC_API_KEY" not in seen["env"] and "ANTHROPIC_AUTH_TOKEN" not in seen["env"]
    argv = seen["argv"]
    assert argv[:2] == ["-p", "--output-format"] and "--json-schema" in argv
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--system-prompt") + 1] == "be terse"
    assert seen["stdin"] == "question"


def test_claude_code_result_text_fallback_and_limits(tmp_path):
    binary, _ = fake_cli(tmp_path, "claude", json.dumps({"is_error": False,
                                                         "result": '```json\n{"x": 3}\n```'}))
    assert json.loads(ClaudeCodeBackend("c", "claude", binary=binary).complete(
        "s", "u", SCHEMA, None)) == {"x": 3}
    binary, _ = fake_cli(tmp_path, "claude2", json.dumps(
        {"is_error": True, "result": "Claude usage limit reached. Resets at 5pm"}))
    with pytest.raises(BackendError) as e:
        ClaudeCodeBackend("c", "claude", binary=binary).complete("s", "u", SCHEMA, None)
    assert e.value.limited


def test_gemini_cli_free_login_only(tmp_path, monkeypatch):
    binary, log = fake_cli(tmp_path, "gemini", json.dumps({"response": '{"x": 4}'}))
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    b = GeminiCliBackend("gemini-cli", "gemini", binary=binary)
    assert json.loads(b.complete("sys", "user", SCHEMA, None)) == {"x": 4}
    seen = json.loads(open(log).read())
    assert "GOOGLE_GENAI_USE_VERTEXAI" not in seen["env"]
    assert "JSON Schema" in seen["stdin"] and seen["stdin"].startswith("sys")


class Fake(Backend):
    def __init__(self, name, family, answers):
        super().__init__(name, family)
        self.answers = list(answers)
        self.calls = 0

    def complete(self, system, user, schema, model):
        self.calls += 1
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def test_pool_fails_over_and_cools_down():
    bad = Fake("bad", "claude", [BackendError("usage limit reached", limited=True)])
    good = Fake("good", "gemini", ['{"x": 1}', '{"x": 2}'])
    pool = Pool([bad, good])
    pool.backends.sort(key=lambda b: b.name)  # "bad" first on ties
    text, used = pool.complete("s", "u", SCHEMA)
    assert used == "good" and bad.cooldown_until > 0
    text, used = pool.complete("s", "u", SCHEMA)
    assert used == "good" and bad.calls == 1  # still cooling down


def test_pool_retries_invalid_json_once_on_the_same_backend():
    b = Fake("b", "claude", [BackendError("not JSON: x"), '{"x": 1}'])
    assert Pool([b]).complete("s", "u", SCHEMA) == ('{"x": 1}', "b")


def test_pool_routes_by_family_and_caps():
    c = Fake("c", "claude", ['{"x": 1}'])
    g = Fake("g", "gemini", ['{"x": 2}'])
    g.daily_cap = 0
    pool = Pool([c, g])
    assert pool.complete("s", "u", SCHEMA, model="claude")[1] == "c"
    with pytest.raises(NoBackend):
        pool.complete("s", "u", SCHEMA, model="gemini")


def test_openai_compatible_endpoint():
    pool = Pool([Fake("g", "gemini", ['{"x": 5}'])])
    c = TestClient(build_app(pool, token="t"))
    body = {"model": "auto", "messages": [{"role": "system", "content": "s"},
                                          {"role": "user", "content": "u"}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "o", "schema": SCHEMA, "strict": True}}}
    assert c.post("/v1/chat/completions", json=body).status_code == 401
    r = c.post("/v1/chat/completions", json=body, headers={"authorization": "Bearer t"})
    assert r.status_code == 200
    assert json.loads(r.json()["choices"][0]["message"]["content"]) == {"x": 5}


def test_openai_sdk_parses_gateway_answers(monkeypatch):
    """The app's own LLM client, pointed at the gateway, gets a parsed pydantic object."""
    from openai import OpenAI
    from pydantic import BaseModel

    from alzgraph.agents.llm import OpenAILLM

    class Out(BaseModel):
        x: int

    app = build_app(Pool([Fake("g", "gemini", ['{"x": 9}'])]), token="t")
    http = TestClient(app, base_url="http://gw")  # an httpx.Client served by the app
    client = OpenAI(api_key="t", base_url="http://gw/v1", http_client=http)
    monkeypatch.setenv("LLM_API_KEY", "t")
    monkeypatch.setenv("LLM_MODEL", "auto")
    assert OpenAILLM(client=client).structured("critic", "s", "u", Out).x == 9
