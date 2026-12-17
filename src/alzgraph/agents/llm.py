"""LLM client (OpenAI structured outputs), per-question budget, and the LLM protocol."""
import os
import re
from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
Role = Literal["orchestrator", "hypothesis", "critic"]
# 30 s suits an API; LLM_TIMEOUT_S raises it for the free CLI-backed gateway
CLIENT_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S") or 30)
CLIENT_MAX_RETRIES = 1


class BudgetExceeded(Exception):
    pass


class LLMError(RuntimeError):
    """The language model could not give a usable answer (for example a refusal)."""


def is_llm_failure(e: BaseException) -> bool:
    """True for errors that come from the language model rather than from our own code."""
    return (isinstance(e, LLMError) or bool(getattr(e, "llm_failure", False))
            or type(e).__module__.split(".")[0] == "openai")


@dataclass
class Budget:
    max_llm_calls: int = 16
    max_tool_calls: int = 20
    llm_calls: int = 0
    tool_calls: int = 0

    def charge_llm(self) -> None:
        if self.llm_calls >= self.max_llm_calls:
            raise BudgetExceeded(f"LLM call limit {self.max_llm_calls} reached")
        self.llm_calls += 1

    def charge_tool(self) -> None:
        if self.tool_calls >= self.max_tool_calls:
            raise BudgetExceeded(f"tool call limit {self.max_tool_calls} reached")
        self.tool_calls += 1


class LLM(Protocol):
    def structured(self, role: Role, system: str, user: str, schema: type[T]) -> T: ...


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"missing required environment variable {name}")
    return value


class OpenAILLM:
    """Does not charge the budget; callers charge before calling."""

    def __init__(self, client=None):
        api_key = _require("LLM_API_KEY")
        self.model = _require("LLM_MODEL")
        self.orchestrator_model = os.environ.get("ORCHESTRATOR_MODEL") or self.model
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url=os.environ.get("LLM_BASE_URL") or None,
                            timeout=CLIENT_TIMEOUT_S, max_retries=CLIENT_MAX_RETRIES)
        self.client = client

    def structured(self, role: Role, system: str, user: str, schema: type[T]) -> T:
        model = self.orchestrator_model if role == "orchestrator" else self.model
        parse = getattr(getattr(self.client.chat, "completions", None), "parse", None)
        if parse is None:
            parse = self.client.beta.chat.completions.parse
        resp = parse(model=model, temperature=0,
                     messages=[{"role": "system", "content": system},
                               {"role": "user", "content": user}],
                     response_format=schema)
        message = resp.choices[0].message
        if message.parsed is None:
            raise LLMError(f"model refused: {message.refusal}")
        return message.parsed


_SECRET = re.compile(
    r"\b(?:sk|pk|rk|hf|gsk|xai|ghp|gho|ghs|github_pat|key|token)[-_][A-Za-z0-9_\-]{6,}"
    r"|\bAKIA[0-9A-Z]{16}\b|\bBearer\s+[A-Za-z0-9._~+/\-]+=*", re.IGNORECASE)


def redact_secrets(text: str) -> str:
    """`text` with the configured LLM_API_KEY and anything shaped like a key or bearer
    token replaced by "***" (for error text that goes to logs and traces)."""
    key = os.environ.get("LLM_API_KEY")
    if key and len(key) >= 4:
        text = text.replace(key, "***")
    return _SECRET.sub("***", text)


def llm_from_env() -> OpenAILLM | None:
    """The configured LLM (LLM_API_KEY, LLM_MODEL, ...), or None when no key is set. The API
    and the collection worker process both build theirs with this."""
    if not os.environ.get("LLM_API_KEY"):
        return None
    return OpenAILLM()
