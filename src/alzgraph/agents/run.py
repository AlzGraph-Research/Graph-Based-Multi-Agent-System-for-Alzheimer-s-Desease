"""CLI: python -m alzgraph.agents ask "<question>" [--snapshot PATH] [--trace]"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from alzgraph.agents.graph import answer_question
from alzgraph.agents.findings import default_questions, run_findings
from alzgraph.agents.kb import DEFAULT_SNAPSHOT, load_kb
from alzgraph.agents.llm import OpenAILLM
from alzgraph.snapshot import SnapshotError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m alzgraph.agents",
                                     description="Ask the Alzheimer knowledge-graph agents.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ask = sub.add_parser("ask", help="answer one question")
    ask.add_argument("question")
    ask.add_argument("--snapshot", default=None, help="path to the data snapshot zip")
    ask.add_argument("--trace", action="store_true", help="print one line per trace event")
    fnd = sub.add_parser("findings", help="run the fixed question set and write a findings JSON")
    fnd.add_argument("--out", required=True, help="output JSON path")
    fnd.add_argument("--snapshot", default=None, help="path to the data snapshot zip")
    fnd.add_argument("--top", type=int, default=10, help="number of top candidate genes")
    fnd.add_argument("--yes", action="store_true", help="confirm the paid LLM calls")
    args = parser.parse_args(argv)

    if args.cmd == "findings":
        return _findings(args)

    try:
        kb = load_kb(args.snapshot)
        llm = OpenAILLM()
    except zipfile.BadZipFile as e:
        print(f"error: the snapshot is not a valid zip file ({e}). Download or export it again.",
              file=sys.stderr)
        return 2
    except (FileNotFoundError, SnapshotError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    result = answer_question(args.question, kb, llm)
    print(result.answer)
    print(f"PMIDs: {', '.join(result.cited_pmids) if result.cited_pmids else 'none'}")
    if args.trace:
        print()
        for ev in result.trace:
            detail = json.dumps(ev.detail, ensure_ascii=False, default=str)
            print(f"{ev.ms:>6} ms  {ev.step:<11} {ev.kind:<8} {detail[:300]}")
    return 0


def _commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, timeout=10, check=True)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _findings(args) -> int:
    path = Path(args.snapshot or os.environ.get("ALZGRAPH_SNAPSHOT") or DEFAULT_SNAPSHOT)
    try:
        kb = load_kb(args.snapshot)
        questions = default_questions(kb, top_n=args.top)
        if not args.yes:
            print(f"{len(questions)} questions: this calls the paid LLM; re-run with --yes")
            return 1
        llm = OpenAILLM()
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
    except zipfile.BadZipFile as e:
        print(f"error: the snapshot is not a valid zip file ({e}). Download or export it again.",
              file=sys.stderr)
        return 2
    except (FileNotFoundError, SnapshotError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")

    def _save(d):
        part.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    doc = run_findings(kb, llm, questions, snapshot_name=path.name, snapshot_sha256=sha,
                       model=os.environ.get("LLM_MODEL", ""), commit=_commit(),
                       now=datetime.now(timezone.utc).isoformat(), on_entry=_save)
    _save(doc)
    os.replace(part, out)
    n_cards = sum(len(e["cards"]) for e in doc["entries"])
    print(f"wrote {len(doc['entries'])} entries, {n_cards} accepted cards to {out}")
    return 0
