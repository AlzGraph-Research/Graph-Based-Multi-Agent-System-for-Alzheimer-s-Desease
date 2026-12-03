from alzgraph.agents.graph import AgentResult
from alzgraph.app import chat
from alzgraph.app.chat import handle_question
from alzgraph.app.limits import AgentGate, DailyCounter


def _gate(limit=5):
    return AgentGate(DailyCounter(100), session_limit=limit)


def _refused(*a, **k):
    return AgentResult(answer="refused", language="English", cards=[], trace=[],
                       cited_pmids=[], stopped_by_budget=False, error=None)


def test_handle_question_counts_refusals(monkeypatch):
    monkeypatch.setattr(chat, "answer_question", _refused)
    s = {}
    out = handle_question(" why? ", s, _gate(), object(), object())
    assert out["status"] == "ok" and out["result"]["answer"] == "refused"
    assert s["questions_used"] == 1 and len(s["history"]) == 1
    assert s["history"][0]["question"] == " why? " or s["history"][0]["question"] == "why?"


def test_handle_question_invalid_not_counted():
    s = {}
    out = handle_question("", s, _gate(), object(), object())
    assert out["status"] == "invalid" and out["message"] and out["result"] is None
    assert s.get("questions_used", 0) == 0


def test_handle_question_unconfigured():
    s = {}
    out = handle_question("hi?", s, _gate(), object(), None)
    assert out["status"] == "unconfigured"
    assert out["message"] == "Agent chat is not configured on this deployment."
    assert s.get("questions_used", 0) == 0


def test_handle_question_session_limit_message(monkeypatch):
    monkeypatch.setattr(chat, "answer_question", _refused)
    s, g = {}, _gate(1)
    handle_question("a?", s, g, object(), object())
    out = handle_question("b?", s, g, object(), object())
    assert out["status"] == "session"
    assert out["message"] == "You have used this session's 1 questions."


def test_handle_question_exception_is_generic(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret sk-123")
    monkeypatch.setattr(chat, "answer_question", boom)
    s = {}
    out = handle_question("a?", s, _gate(), object(), object())
    assert out["status"] == "ok" and out["result"] is None
    assert "sk-123" not in out["message"]
    assert s["questions_used"] == 1


def test_handle_question_failure_logs_class_only(monkeypatch, caplog):
    import logging

    def boom(*a, **k):
        raise ValueError("secret sk-abc123")

    monkeypatch.setattr(chat, "answer_question", boom)
    with caplog.at_level(logging.ERROR, logger=chat.__name__):
        out = handle_question("why?", {}, _gate(), object(), object())
    assert out["status"] == "ok" and out["message"]
    assert "ValueError" in caplog.text
    assert "secret" not in caplog.text and "sk-abc123" not in caplog.text


def test_handle_question_forces_english(monkeypatch):
    seen = {}

    def spy(*a, **k):
        seen.update(k)
        return _refused()
    monkeypatch.setattr(chat, "answer_question", spy)
    gate = AgentGate(DailyCounter(5), session_limit=5)
    chat.handle_question("Gen apa yang terkait?", {}, gate, kb=None, llm=object())
    assert seen.get("language") == "English"
