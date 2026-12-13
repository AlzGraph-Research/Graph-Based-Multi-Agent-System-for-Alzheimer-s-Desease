"""Focus-driven discovery: candidates, gates, cited cards (Hypothesis + Critic), abstract."""
import json
import re
import time
from dataclasses import asdict
from typing import Callable

from alzgraph.agents.evidence import packet_for, search_literature
from alzgraph.agents.gates import apply_action, evidence_coverage, ranking_sanity
from alzgraph.agents.graph import TraceEvent
from alzgraph.agents.kb import KnowledgeBase
from alzgraph.agents.llm import LLM, Budget, BudgetExceeded
from alzgraph.agents.prompts import for_disease
from alzgraph.agents.schemas import Abstract, GateDecision, HypothesisCard
from alzgraph.agents.tools import find_candidates
from alzgraph.agents.writers import critique, find_pmids, strip_unverified_pmids, write_card
from alzgraph.discovery.schemas import DiscoveryResult, Focus

LANGUAGE = "English"
MAX_REVISIONS = 2
FETCH_K = 3
JSON_CHARS = 3000
STOP_TEXT = "The discovery stopped early: the per-run limit was reached."
_KEY = re.compile(r"sk-[A-Za-z0-9_\-]{6,}")


def _err_text(e: BaseException) -> str:
    return f"{type(e).__name__}: {_KEY.sub('sk-***', str(e))[:120]}"


def _clip(obj, n: int = JSON_CHARS) -> str:
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "...(truncated)"


class _Run:
    def __init__(self, kb: KnowledgeBase, llm: LLM, budget: Budget, emit: Callable[[dict], None]):
        self.kb, self.llm, self.budget, self._emit = kb, llm, budget, emit
        self.trace: list[TraceEvent] = []
        self.papers: dict[str, dict] = {}

    def add(self, step: str, kind: str, detail: dict, t0: float | None = None) -> None:
        ms = int((time.perf_counter() - t0) * 1000) if t0 is not None else 0
        self.trace.append(TraceEvent(step, kind, detail, ms))

    def emit(self, step: str, status: str, detail: dict | None = None) -> None:
        try:
            self._emit({"step": step, "status": status, "detail": detail or {}})
        except Exception:  # noqa: BLE001 - a broken listener must never break the flow
            pass

    def llm_call(self, step: str, label: str, fn):
        before, t0 = self.budget.llm_calls, time.perf_counter()
        out = fn()
        if self.budget.llm_calls > before:
            self.add(step, "llm", {"call": label}, t0)
        return out

    def fetch(self, gene: str, query: str | None, reason: str, k: int = 5) -> list[dict]:
        self.budget.charge_tool()
        t0 = time.perf_counter()
        papers = search_literature(gene, query, self.kb.disease_name, k=k,
                                   disease_query=self.kb.disease_query)
        self.add("hypotheses", "tool", {"tool": "search_literature", "gene": gene,
                                        "query": query, "reason": reason,
                                        "n_papers": len(papers)}, t0)
        for p in papers:
            pmid = str(p.get("pmid") or "")
            if pmid:
                rec = self.papers.setdefault(pmid, {"pmid": pmid, "title": p.get("title"),
                                                    "year": p.get("year"),
                                                    "journal": p.get("journal"), "genes": []})
                if gene not in rec["genes"]:
                    rec["genes"].append(gene)
        return papers


def _run_gates(run: _Run, cands: list[dict]) -> tuple[list[dict], bool]:
    reports, passed = [], True
    for fn in (ranking_sanity, evidence_coverage):
        t0 = time.perf_counter()
        rep = fn(run.kb, cands)
        run.add("gates", "gate", rep.to_dict(), t0)
        reports.append(rep.to_dict())
        passed = passed and rep.passed
    return reports, passed


def _decide(run: _Run, focus: Focus, found: dict, reports: list[dict]) -> tuple[dict, dict]:
    P = for_disease(run.kb.disease_name, run.kb.disease_id)
    user = (f"Focus: {_clip(focus.model_dump())}\n\nGate reports:\n{_clip(reports, 4000)}\n\n"
            f"Candidates:\n{_clip(found['candidates'])}")

    def call():
        run.budget.charge_llm()
        return run.llm.structured("orchestrator", P.gate, user, GateDecision)
    dec = run.llm_call("decide", "gate_decision", call)
    new = found
    if dec.action in ("rerank_degree_normalised", "exclude_hubs"):
        run.budget.charge_tool()
    applied = apply_action(run.kb, dec.action, found, focus.keywords or None,
                           exclude_hubs=focus.exclude_hubs, k=focus.n_candidates)
    if "error" in applied:
        run.add("decide", "error", {"action": dec.action, "error": str(applied["error"])[:200]})
    else:
        new = applied
    new = {**new, "candidates": new["candidates"][:focus.n_candidates]}
    run.add("decide", "decision", {"action": dec.action, "reason": dec.reason,
                                   "candidates": [c["gene"] for c in new["candidates"]]})
    return new, {"action": dec.action, "reason": dec.reason}


def _card_for(run: _Run, gene: str, fetch_more: bool, dropped: list[dict]) -> HypothesisCard | None:
    kb = run.kb
    extra: list[dict] = []
    if fetch_more:
        extra += run.fetch(gene, None, "fetch_more_literature", FETCH_K)
    elif not packet_for(kb, gene, extra)["pmids"]:
        extra += run.fetch(gene, None, "no_papers", FETCH_K)
    feedback: list[str] = []
    for rounds in range(MAX_REVISIONS + 1):
        packet = packet_for(kb, gene, extra)
        card = run.llm_call("hypotheses", f"write_card {gene}",
                            lambda: write_card(run.llm, run.budget, kb, gene, packet, LANGUAGE,
                                               feedback))
        t0 = time.perf_counter()
        v = run.llm_call("hypotheses", f"critique {gene}",
                         lambda: critique(run.llm, run.budget, card, packet, kb.disease_name))
        run.add("hypotheses", "verdict", {"gene": gene, "verdict": v.verdict,
                                          "problems": list(v.problems),
                                          "literature_query": v.literature_query}, t0)
        if v.verdict == "accept":
            return card
        if rounds >= MAX_REVISIONS:
            run.add("hypotheses", "error", {"dropped_card": gene, "problems": list(v.problems)})
            dropped.append({"gene": gene, "problems": list(v.problems)})
            return None
        feedback = list(v.problems)
        if v.verdict == "need_more_evidence":
            extra += run.fetch(gene, v.literature_query, "need_more_evidence")
            if not feedback and v.literature_query:
                feedback = [f"find support for: {v.literature_query}"]
    return None


def _abstract(run: _Run, focus: Focus, cands: list[dict],
              cards: list[HypothesisCard]) -> tuple[str, list[str]]:
    P = for_disease(run.kb.disease_name, run.kb.disease_id)
    allowed = {c for card in cards for cl in card.claims for c in cl.citations}
    user = (f"Language: {LANGUAGE}\nFocus: {_clip(focus.model_dump())}\n\n"
            f"Candidates:\n{_clip([c['gene'] for c in cands])}\n\n"
            f"Accepted hypothesis cards:\n"
            f"{json.dumps([c.model_dump() for c in cards], ensure_ascii=False, indent=1)}")

    def call():
        run.budget.charge_llm()
        return run.llm.structured("orchestrator", P.abstract, user, Abstract)
    out = run.llm_call("abstract", "abstract", call)
    removed = [p for p in out.cited_pmids if p not in allowed]
    cited = [p for p in dict.fromkeys(out.cited_pmids) if p in allowed]
    text, removed_text = strip_unverified_pmids(out.text, allowed)
    if not cited:
        cited = [p for p in find_pmids(text) if p in allowed]
    if removed or removed_text:
        run.add("abstract", "error", {"removed_pmids": removed, "removed_text": removed_text})
    return text, cited


def discover(kb: KnowledgeBase, llm: LLM, focus: Focus,
             emit: Callable[[dict], None] = lambda e: None,
             budget: Budget | None = None) -> DiscoveryResult:
    """Run one discovery. Never raises for LLM, budget or tool errors."""
    run = _Run(kb, llm, budget if budget is not None else Budget(max_llm_calls=24,
                                                                  max_tool_calls=20), emit)
    found: dict = {"method": focus.method, "matched_pathways": [], "candidates": []}
    reports: list[dict] = []
    decision: dict | None = None
    cards: list[HypothesisCard] = []
    dropped: list[dict] = []
    abstract, cited, error, stopped = "", [], None, False
    step = "candidates"
    try:
        run.emit("candidates", "running")
        t0 = time.perf_counter()
        found = find_candidates(kb, focus.keywords, focus.method, focus.exclude_hubs,
                                k=focus.n_candidates)
        if "error" in found:
            error = str(found["error"])
            found = {"method": focus.method, "matched_pathways": [], "candidates": [],
                     "error": error}
            run.add("candidates", "error", {"error": error}, t0)
            abstract = f"The discovery could not run: {error}"
        elif not found["candidates"]:
            run.add("candidates", "tool", {"n_candidates": 0}, t0)
            abstract = f"No candidate matched the focus: {found.get('empty_reason')}."
        else:
            run.add("candidates", "tool", {"n_candidates": len(found["candidates"]),
                                           "genes": [c["gene"] for c in found["candidates"]]}, t0)
        run.emit("candidates", "done", {"n_candidates": len(found["candidates"])})
        if not abstract:
            step = "gates"
            run.emit("gates", "running")
            reports, passed = _run_gates(run, found["candidates"])
            run.emit("gates", "done", {"passed": passed})
            fetch_more = False
            if not passed:
                step = "decide"
                run.emit("decide", "running")
                found, decision = _decide(run, focus, found, reports)
                fetch_more = decision["action"] == "fetch_more_literature"
                run.emit("decide", "done", decision)
            step = "hypotheses"
            run.emit("hypotheses", "running")
            for c in found["candidates"][:focus.n_cards]:
                card = _card_for(run, c["gene"], fetch_more, dropped)
                if card is not None:
                    cards.append(card)
            run.emit("hypotheses", "done", {"accepted": len(cards), "dropped": len(dropped)})
            step = "abstract"
            run.emit("abstract", "running")
            abstract, cited = _abstract(run, focus, found["candidates"], cards)
            run.emit("abstract", "done", {"cited_pmids": cited})
    except BudgetExceeded as e:
        stopped = True
        run.add(step, "budget", {"message": str(e)})
        abstract = STOP_TEXT
    except Exception as e:  # noqa: BLE001 - any failure ends the run gracefully
        error = _err_text(e)
        run.add(step, "error", {"error": error})
        abstract = f"The discovery could not finish: {error}"
    run.add("finish", "budget", {"llm_calls": run.budget.llm_calls,
                                 "tool_calls": run.budget.tool_calls,
                                 "stop": "budget" if stopped else None})
    return DiscoveryResult(candidates=found, gate_reports=reports, decision=decision,
                           cards=cards, dropped=dropped, abstract=abstract, cited_pmids=cited,
                           trace=[asdict(ev) for ev in run.trace], stopped_by_budget=stopped,
                           error=error, papers=run.papers)
