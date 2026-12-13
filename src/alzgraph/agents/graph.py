"""The agent flow: Orchestrator, Hypothesis and Critic wired with the tools into a LangGraph."""
import json
import re
import time
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from langgraph.graph import END, StateGraph

from alzgraph.agents import tools as tools_mod
from alzgraph.agents.evidence import packet_for, search_literature
from alzgraph.agents.gates import apply_action, evidence_coverage, ranking_sanity
from alzgraph.agents.kb import KnowledgeBase
from alzgraph.agents.llm import LLM, Budget, BudgetExceeded, is_llm_failure
from alzgraph.agents.prompts import ALZHEIMER, ALZHEIMER_ID, for_disease
from alzgraph.agents.schemas import FinalAnswer, GateDecision, HypothesisCard, Plan
from alzgraph.agents.tools import resolve_gene
from alzgraph.agents.writers import critique, find_pmids, strip_unverified_pmids, write_card

STOP_LINE = "(Stopped early: the per-question limit was reached.)"
IN_SILICO_LINE = "These are in-silico hypotheses from a knowledge graph, not clinical findings."
SORRY_TEXT = "Sorry, the language model could not be reached. Please try again."
INTERNAL_ERROR_TEXT = "Sorry, something went wrong while answering. Please try again."
MAX_QUESTION_CHARS = 2000
EMPTY_QUESTION_TEXT = "Please type a question."
LONG_QUESTION_TEXT = f"Please ask a shorter question (at most {MAX_QUESTION_CHARS} characters)."
MAX_STEPS = 4
MAX_REVISIONS = 2
TOP_TARGETS = 3
FETCH_K = 3
RESULT_CHARS = 1500

Kind = Literal["llm", "tool", "gate", "decision", "verdict", "error", "budget"]


@dataclass
class TraceEvent:
    step: str
    kind: Kind
    detail: dict
    ms: int


@dataclass
class AgentResult:
    answer: str
    language: str
    cards: list[HypothesisCard]
    trace: list[TraceEvent]
    cited_pmids: list[str]
    stopped_by_budget: bool
    error: str | None


class State(TypedDict, total=False):
    """Plain data only; kb, llm and budget live in the closure context."""
    question: str
    plan: dict | None
    language: str
    refused: bool
    tool_results: list[dict]
    candidates: dict | None
    keywords: list[str] | None
    gate_reports: list[dict]
    gates_passed: bool
    decision: dict | None
    fetch_more: bool
    targets: list[str] | None
    extra: dict[str, list[dict]]
    feedback: dict[str, list[str]]
    drafts: dict[str, dict]
    rounds: dict[str, int]
    accepted: list[dict]
    answer: str | None
    cited_pmids: list[str]
    stop: str | None
    error: str | None
    error_step: str | None
    error_kind: str | None


class _TaggedLLM:
    """Wraps the LLM so any exception raised by a model call is marked as an LLM failure."""

    def __init__(self, llm: LLM):
        self._llm = llm

    def structured(self, role, system, user, schema):
        try:
            return self._llm.structured(role, system, user, schema)
        except Exception as e:
            try:
                e.llm_failure = True
            except AttributeError:
                pass
            raise


_KEY = re.compile(r"sk-[A-Za-z0-9_\-]{6,}")


def _redact(s: str) -> str:
    return _KEY.sub("sk-***", s)[:120]


def _err_text(e: BaseException) -> str:
    """Class name plus at most 120 characters of the message, with key-like tokens masked."""
    return f"{type(e).__name__}: {_redact(str(e))}"


def _failure_text(e: BaseException) -> str:
    return SORRY_TEXT if is_llm_failure(e) else INTERNAL_ERROR_TEXT


@dataclass
class _Ctx:
    kb: KnowledgeBase
    llm: LLM
    budget: Budget
    trace: list[TraceEvent] = field(default_factory=list)
    language: str | None = None  # forced answer language; None = follow the question

    def add(self, step: str, kind: Kind, detail: dict, t0: float | None = None) -> None:
        ms = int((time.perf_counter() - t0) * 1000) if t0 is not None else 0
        self.trace.append(TraceEvent(step, kind, detail, ms))


def plan_question(question: str, llm: LLM, budget: Budget, disease: str = ALZHEIMER,
                  disease_id: str = ALZHEIMER_ID) -> Plan:
    """The plan node's core: one orchestrator call, steps truncated to MAX_STEPS."""
    budget.charge_llm()
    plan = llm.structured("orchestrator", for_disease(disease, disease_id).plan,
                          f"Question: {question}", Plan)
    return plan.model_copy(update={"steps": list(plan.steps[:MAX_STEPS])})


def _llm(ctx: _Ctx, step: str, label: str, fn):
    """Run one LLM-backed call (which charges the budget) and trace it if a call was made."""
    before, t0 = ctx.budget.llm_calls, time.perf_counter()
    out = fn()
    if ctx.budget.llm_calls > before:
        ctx.add(step, "llm", {"call": label}, t0)
    return out


def _truncate(obj, n: int = RESULT_CHARS) -> str:
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "...(truncated)"


def _tool_args(step: dict) -> tuple[dict | None, str | None]:
    tool = step["tool"]
    kws = [k for k in (step.get("keywords") or []) if k and k.strip()]
    if tool == "search_pathways":
        return ({"keywords": kws}, None) if kws else (None, "keywords")
    if tool == "find_candidates":
        return {"keywords": kws or None, "exclude_hubs": bool(step.get("exclude_hubs"))}, None
    if tool == "explain_gene":
        return ({"gene": step["gene"]}, None) if step.get("gene") else (None, "gene")
    if tool == "paths_between":
        if step.get("gene") and step.get("gene_b"):
            return {"a": step["gene"], "b": step["gene_b"]}, None
        return None, "gene, gene_b"
    if tool == "pathway_info":
        return ({"pathway_id": step["pathway_id"]}, None) if step.get("pathway_id") \
            else (None, "pathway_id")
    return None, "known tool"


def _summary(result: dict) -> dict:
    if "error" in result:
        return {"error": str(result["error"])[:200]}
    if "candidates" in result and isinstance(result["candidates"], list):
        return {"n_candidates": len(result["candidates"]),
                "genes": [c["gene"] if isinstance(c, dict) else c
                          for c in result["candidates"][:10]],
                "empty_reason": result.get("empty_reason")}
    if "role" in result and "gene" in result:  # explain_gene
        return {"gene": result["gene"], "role": result["role"], "rank": result.get("rank")}
    if "pathways" in result:
        return {"n_pathways": len(result["pathways"])}
    if "paths" in result:
        return {"n_paths": len(result["paths"])}
    return {"keys": sorted(result)[:10]}


def _card_lines(accepted: list[dict]) -> str:
    return "\n".join(f"{c['gene']}: {c['rationale']}" for c in accepted)


def _build(ctx: _Ctx):
    kb, llm, budget = ctx.kb, ctx.llm, ctx.budget
    P = for_disease(kb.disease_name, kb.disease_id)

    def guarded(name, fn):
        def node(state: State) -> dict:
            upd: dict = {}
            try:
                fn(state, upd)
            except BudgetExceeded as e:
                ctx.add(name, "budget", {"message": str(e)})
                upd["stop"] = "budget"
            except Exception as e:  # noqa: BLE001 - any failure ends the run gracefully
                err = _err_text(e)
                ctx.add(name, "error", {"error": err})
                upd.update(stop="error", error=err, error_step=name,
                           error_kind="llm" if is_llm_failure(e) else "internal")
            return upd
        return node

    def plan_node(state, upd):
        t0 = time.perf_counter()
        plan = plan_question(state["question"], llm, budget, kb.disease_name, kb.disease_id)
        ctx.add("plan", "llm", {"call": "plan", "in_scope": plan.in_scope,
                                "n_steps": len(plan.steps),
                                "focus_genes": list(plan.focus_genes)}, t0)
        upd.update(plan=plan.model_dump(), language=ctx.language or plan.language or "English")
        if not plan.in_scope:
            upd.update(refused=True, answer=P.refusal, cited_pmids=[])

    def run_tools_node(state, upd):
        results, candidates, keywords = [], None, None
        upd.update(tool_results=results)
        if not state["plan"]["steps"]:
            ctx.add("run_tools", "tool", {"note": "no tool steps planned"})
        for step in state["plan"]["steps"]:
            args, missing = _tool_args(step)
            if args is None:
                ctx.add("run_tools", "error", {"tool": step["tool"], "missing": missing})
                continue
            budget.charge_tool()
            t0 = time.perf_counter()
            try:
                if step["tool"] == "paths_between":
                    res = tools_mod.TOOLS["paths_between"](kb, args["a"], args["b"])
                else:
                    res = tools_mod.TOOLS[step["tool"]](kb, **args)
            except Exception as e:  # noqa: BLE001 - a broken tool step is skipped
                ctx.add("run_tools", "error", {"tool": step["tool"], "args": args,
                                               "error": _err_text(e)}, t0)
                continue
            ctx.add("run_tools", "tool", {"tool": step["tool"], "args": args,
                                          "result": _summary(res)}, t0)
            results.append({"tool": step["tool"], "args": args, "result": res})
            if step["tool"] == "find_candidates" and "error" not in res:
                candidates, keywords = res, args["keywords"]
        upd.update(candidates=candidates, keywords=keywords)

    def gate_node(state, upd):
        cands = state["candidates"]["candidates"]
        passed, reports = True, []
        upd["gate_reports"] = reports
        for fn in (ranking_sanity, evidence_coverage):
            t0 = time.perf_counter()
            rep = fn(kb, cands)
            ctx.add("gate", "gate", rep.to_dict(), t0)
            reports.append(rep.to_dict())
            passed = passed and rep.passed
        upd["gates_passed"] = passed

    def decide_node(state, upd):
        upd["decision"] = {"action": None}  # marks the single decide round as used
        prev = state["candidates"]
        cands = prev["candidates"]
        reports = state.get("gate_reports") or []
        user = (f"Question: {state['question']}\n\nGate reports:\n{_truncate(reports, 4000)}\n\n"
                f"Candidates:\n{_truncate(cands, 3000)}")

        def call():
            budget.charge_llm()
            return llm.structured("orchestrator", P.gate, user, GateDecision)
        dec = _llm(ctx, "decide", "gate_decision", call)
        new = prev
        if dec.action in ("rerank_degree_normalised", "exclude_hubs"):
            budget.charge_tool()
            new = apply_action(kb, dec.action, prev, state.get("keywords"))
            if "error" in new:
                ctx.add("decide", "error", {"action": dec.action, "error": _redact(str(new["error"]))})
                new = prev
        else:
            new = apply_action(kb, dec.action, prev, state.get("keywords"))
        new_c = new.get("candidates") or []
        ctx.add("decide", "decision", {
            "action": dec.action, "reason": dec.reason,
            "candidates": [c["gene"] for c in new_c],
            "n_hubs": sum(1 for c in new_c if c.get("is_hub"))})
        upd.update(candidates=new, decision={"action": dec.action, "reason": dec.reason},
                   fetch_more=dec.action == "fetch_more_literature")

    def _resolve_targets(state) -> list[str]:
        targets: list[str] = []
        for name in state["plan"]["focus_genes"]:
            g = resolve_gene(kb, name)
            if g is None:
                ctx.add("hypothesize", "error", {"dropped_gene": name})
            elif g not in targets:
                targets.append(g)
        for g in targets[TOP_TARGETS:]:
            ctx.add("hypothesize", "error", {"dropped_gene": g, "reason": "limit"})
        targets = targets[:TOP_TARGETS]
        if not targets and state.get("candidates"):
            targets = [c["gene"] for c in state["candidates"]["candidates"]
                       if c["gene"] in kb.G][:TOP_TARGETS]
        return targets

    def hypothesize_node(state, upd):
        extra = {g: list(v) for g, v in (state.get("extra") or {}).items()}
        feedback = dict(state.get("feedback") or {})
        drafts: dict = {}
        upd.update(extra=extra, feedback=feedback, drafts=drafts)
        if state.get("targets") is None:
            targets = _resolve_targets(state)
            upd.update(targets=targets, rounds={g: 0 for g in targets})
            feedback.update({g: [] for g in targets})
            if not targets:
                ctx.add("hypothesize", "error", {"note": "no gene targets"})
            for g in targets:
                # fetch live papers once per target: when the gate decision asked for more
                # literature, or when the target has no papers before its first card
                if state.get("fetch_more"):
                    reason = "fetch_more_literature"
                elif not packet_for(kb, g, extra.get(g, ()))["pmids"]:
                    reason = "no_papers"
                else:
                    continue
                budget.charge_tool()
                t0 = time.perf_counter()
                papers = search_literature(g, None, kb.disease_name, k=FETCH_K,
                                           disease_query=kb.disease_query)
                extra.setdefault(g, []).extend(papers)
                ctx.add("hypothesize", "tool", {"tool": "search_literature", "gene": g,
                                                "reason": reason, "n_papers": len(papers)}, t0)
        for g in list(feedback):
            fb = feedback[g]
            packet = packet_for(kb, g, extra.get(g, ()))
            card = _llm(ctx, "hypothesize", f"write_card {g}",
                        lambda: write_card(llm, budget, kb, g, packet, state["language"], fb))
            drafts[g] = card.model_dump()
            del feedback[g]

    def critique_node(state, upd):
        accepted = list(state.get("accepted") or [])
        rounds = dict(state["rounds"])
        extra = {g: list(v) for g, v in (state.get("extra") or {}).items()}
        feedback = dict(state.get("feedback") or {})
        drafts = dict(state.get("drafts") or {})
        upd.update(accepted=accepted, rounds=rounds, extra=extra, feedback=feedback,
                   drafts=drafts)
        for g in list(drafts):
            card = HypothesisCard(**drafts[g])
            packet = packet_for(kb, g, extra.get(g, ()))
            t0 = time.perf_counter()
            v = _llm(ctx, "critique", f"critique {g}", lambda: critique(llm, budget, card, packet,
                                                                           kb.disease_name))
            ctx.add("critique", "verdict", {"gene": g, "verdict": v.verdict,
                                            "problems": list(v.problems),
                                            "literature_query": v.literature_query}, t0)
            del drafts[g]
            if v.verdict == "accept":
                accepted.append(card.model_dump())
                continue
            if rounds.get(g, 0) >= MAX_REVISIONS:
                ctx.add("critique", "error", {"dropped_card": g, "problems": list(v.problems)})
                continue
            rounds[g] = rounds.get(g, 0) + 1
            fb = list(v.problems)
            if v.verdict == "need_more_evidence":
                budget.charge_tool()
                t1 = time.perf_counter()
                papers = search_literature(g, v.literature_query, kb.disease_name,
                                           disease_query=kb.disease_query)
                extra.setdefault(g, []).extend(papers)
                ctx.add("critique", "tool", {"tool": "search_literature", "gene": g,
                                             "query": v.literature_query,
                                             "n_papers": len(papers)}, t1)
                if not fb and v.literature_query:
                    fb = [f"find support for: {v.literature_query}"]
            feedback[g] = fb

    def compose_node(state, upd):
        accepted = state.get("accepted") or []
        # only PMIDs that accepted claims cite: the Critic checked exactly these abstracts
        allowed = {c for card in accepted for cl in card["claims"] for c in cl["citations"]}
        tool_txt = "\n".join(f"- {r['tool']}({_truncate(r['args'], 200)}): "
                             f"{_truncate(r['result'])}" for r in state.get("tool_results") or [])
        user = (f"Question: {state['question']}\nLanguage: {state['language']}\n\n"
                f"Tool results:\n{tool_txt or '(none)'}\n\n")
        if state.get("decision") and state["decision"].get("action"):
            user += f"Gate decision: {json.dumps(state['decision'], ensure_ascii=False)}\n\n"
            after = (state.get("candidates") or {}).get("candidates") or []
            user += f"Candidates after gate decision:\n{_truncate(after, 3000)}\n\n"
        user += f"Accepted hypothesis cards:\n{json.dumps(accepted, ensure_ascii=False, indent=1)}"

        def call():
            budget.charge_llm()
            return llm.structured("orchestrator", P.answer, user, FinalAnswer)
        final = _llm(ctx, "compose", "final_answer", call)
        removed_pmids = [p for p in final.cited_pmids if p not in allowed]
        cited = [p for p in dict.fromkeys(final.cited_pmids) if p in allowed]
        answer, removed_text = strip_unverified_pmids(final.answer, allowed)
        if not cited:
            cited = [p for p in find_pmids(answer) if p in allowed]
        if removed_pmids or removed_text:
            ctx.add("compose", "error", {"removed_pmids": removed_pmids,
                                         "removed_text": removed_text})
        upd.update(answer=answer, cited_pmids=cited)

    def finish_node(state: State) -> dict:
        upd: dict = {}
        if state.get("stop") == "budget":
            lines = _card_lines(state.get("accepted") or [])
            tail = f"{IN_SILICO_LINE}\n{STOP_LINE}"
            upd["answer"] = f"{lines}\n\n{tail}" if lines else tail
            upd["cited_pmids"] = []
        elif state.get("stop") == "error":
            upd["answer"] = SORRY_TEXT if state.get("error_kind") == "llm" else INTERNAL_ERROR_TEXT
            upd["cited_pmids"] = []
        ctx.add("finish", "budget", {"llm_calls": budget.llm_calls,
                                     "tool_calls": budget.tool_calls,
                                     "stop": state.get("stop")})
        return upd

    def stopped(state) -> bool:
        return bool(state.get("stop"))

    def after_plan(state):
        return "finish" if stopped(state) or state.get("refused") else "run_tools"

    def after_tools(state):
        if stopped(state):
            return "finish"
        if state.get("candidates") and state["candidates"].get("candidates"):
            return "gate"
        return "hypothesize" if state["plan"]["focus_genes"] else "compose"

    def after_gate(state):
        if stopped(state):
            return "finish"
        if state.get("gates_passed") or state.get("decision"):
            return "hypothesize"
        if state["plan"]["focus_genes"]:
            return "hypothesize"
        return "decide"

    def after_decide(state):
        return "finish" if stopped(state) else "hypothesize"

    def after_hypothesize(state):
        if stopped(state):
            return "finish"
        return "critique" if state.get("drafts") else "compose"

    def after_critique(state):
        if stopped(state):
            return "finish"
        return "hypothesize" if state.get("feedback") else "compose"

    def after_compose(state):
        return "finish"

    g = StateGraph(State)
    g.add_node("plan", guarded("plan", plan_node))
    g.add_node("run_tools", guarded("run_tools", run_tools_node))
    g.add_node("gate", guarded("gate", gate_node))
    g.add_node("decide", guarded("decide", decide_node))
    g.add_node("hypothesize", guarded("hypothesize", hypothesize_node))
    g.add_node("critique", guarded("critique", critique_node))
    g.add_node("compose", guarded("compose", compose_node))
    g.add_node("finish", finish_node)
    g.set_entry_point("plan")
    g.add_conditional_edges("plan", after_plan, ["run_tools", "finish"])
    g.add_conditional_edges("run_tools", after_tools, ["gate", "hypothesize", "compose", "finish"])
    g.add_conditional_edges("gate", after_gate, ["decide", "hypothesize", "finish"])
    g.add_conditional_edges("decide", after_decide, ["hypothesize", "finish"])
    g.add_conditional_edges("hypothesize", after_hypothesize, ["critique", "compose", "finish"])
    g.add_conditional_edges("critique", after_critique, ["hypothesize", "compose", "finish"])
    g.add_conditional_edges("compose", after_compose, ["finish"])
    g.add_edge("finish", END)
    return g.compile()


def answer_question(question: str, kb: KnowledgeBase, llm: LLM,
                    budget: Budget | None = None, language: str | None = None) -> AgentResult:
    """Answer one question. Never raises for LLM, budget or tool errors.

    `language` forces the answer language (the public app uses "English"); by default the
    answer follows the language of the question.
    """
    ctx = _Ctx(kb=kb, llm=_TaggedLLM(llm), budget=budget if budget is not None else Budget(),
               language=language)
    q = (question or "").strip()
    if not q or len(q) > MAX_QUESTION_CHARS:
        reason = "empty" if not q else "too_long"
        ctx.add("guard", "error", {"reason": reason, "chars": len(q)})
        return AgentResult(answer=EMPTY_QUESTION_TEXT if not q else LONG_QUESTION_TEXT,
                           language="English", cards=[], trace=ctx.trace, cited_pmids=[],
                           stopped_by_budget=False, error=None)
    init: State = {"question": question, "plan": None, "language": "English",
                   "refused": False, "tool_results": [], "candidates": None, "keywords": None,
                   "gate_reports": [], "gates_passed": False, "decision": None, "fetch_more": False,
                   "targets": None, "extra": {}, "feedback": {}, "drafts": {}, "rounds": {},
                   "accepted": [], "answer": None, "cited_pmids": [], "stop": None,
                   "error": None, "error_step": None, "error_kind": None}
    try:
        state = _build(ctx).invoke(init, {"recursion_limit": 50})
    except Exception as e:  # noqa: BLE001 - last-resort guard around the graph itself
        err = _err_text(e)
        ctx.add("finish", "error", {"error": err})
        return AgentResult(answer=_failure_text(e), language="English", cards=[], trace=ctx.trace,
                           cited_pmids=[], stopped_by_budget=False, error=err)
    return AgentResult(answer=state.get("answer") or "",
                       language=state.get("language") or "English",
                       cards=[HypothesisCard(**c) for c in state.get("accepted") or []],
                       trace=ctx.trace, cited_pmids=list(state.get("cited_pmids") or []),
                       stopped_by_budget=state.get("stop") == "budget",
                       error=state.get("error"))
