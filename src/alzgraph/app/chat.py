"""Chat handler for the "Ask the agents" page."""
from __future__ import annotations

import logging
from typing import MutableMapping

from alzgraph.agents.findings import result_to_dict
from alzgraph.agents.graph import answer_question
from alzgraph.app.limits import AgentGate, question_problem

logger = logging.getLogger(__name__)

_FAILED = "Something went wrong while answering. Please try again later."


def _reply(status: str, message: str | None = None, result: dict | None = None) -> dict:
    return {"status": status, "message": message, "result": result}


def handle_question(question: str, session: MutableMapping, gate: AgentGate, kb, llm) -> dict:
    problem = question_problem(question)
    if problem:
        return _reply("invalid", problem)
    if llm is None:
        return _reply("unconfigured", "Agent chat is not configured on this deployment.")
    with gate.admit(session) as adm:
        if not adm.ok:
            messages = {
                "session": f"You have used this session's {gate.session_limit} questions.",
                "daily": "Today's question limit for the public demo is reached. "
                         "Try again after 00:00 UTC.",
                "busy": "Another question is being answered. Try again in a moment.",
            }
            return _reply(adm.reason, messages[adm.reason])
        try:
            result = result_to_dict(answer_question(question.strip(), kb, llm, language="English"))
        except Exception as e:
            logger.error("answer_question failed: %s", type(e).__name__)
            return _reply("ok", _FAILED)
        session.setdefault("history", []).append({"question": question.strip(), "result": result})
        return _reply("ok", None, result)
