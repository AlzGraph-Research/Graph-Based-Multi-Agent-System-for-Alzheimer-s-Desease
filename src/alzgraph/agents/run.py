"""CLI: python -m alzgraph.agents ask "<question>" [--snapshot PATH] [--trace]"""
import argparse
import json
import sys
import zipfile

from alzgraph.agents.graph import answer_question
from alzgraph.agents.kb import load_kb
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
    args = parser.parse_args(argv)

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
