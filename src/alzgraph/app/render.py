"""Safe rendering of untrusted text (agent output, KB strings) for Streamlit."""

from __future__ import annotations

import json
import re
import string

from alzgraph.agents.graph import IN_SILICO_LINE

_PUNCT = frozenset(string.punctuation)
_PMID_RE = re.compile(r"\d{1,9}")
_REACTOME_RE = re.compile(r"R-HSA-\d+")
_ENSG_RE = re.compile(r"ENSG\d{11}")
_WJ = "\u2060"
_AUTOLINK_SCHEME_RE = re.compile(r"(https?)(?=\\:)", re.IGNORECASE)
_AUTOLINK_WWW_RE = re.compile(r"(www)(?=\\\.)", re.IGNORECASE)


def md_escape(text) -> str:
    """Backslash-escape every ASCII punctuation character; None becomes ''."""
    if text is None:
        return ""
    out = "".join("\\" + c if c in _PUNCT else c for c in str(text))
    # Streamlit's GFM autolink-literal pass runs after backslash escapes are removed, so break
    # the http(s)://, www. and e-mail patterns with a word joiner.
    out = _AUTOLINK_SCHEME_RE.sub(lambda m: m.group(1) + _WJ, out)
    out = _AUTOLINK_WWW_RE.sub(lambda m: m.group(1) + _WJ, out)
    return out.replace("\\@", _WJ + "\\@")


def pubmed_url(pmid) -> str | None:
    s = str(pmid) if pmid is not None else ""
    return f"https://pubmed.ncbi.nlm.nih.gov/{s}/" if _PMID_RE.fullmatch(s) else None


def reactome_url(pid) -> str | None:
    s = str(pid) if pid is not None else ""
    return f"https://reactome.org/content/detail/{s}" if _REACTOME_RE.fullmatch(s) else None


def opentargets_url(gene_id) -> str | None:
    s = str(gene_id) if gene_id is not None else ""
    return f"https://platform.opentargets.org/target/{s}" if _ENSG_RE.fullmatch(s) else None


def _cite(c) -> str:
    url = pubmed_url(c)
    if url:
        return f"[PMID {c}]({url})"
    return md_escape(c)


def card_markdown(card: dict) -> str:
    lines = [f"### {md_escape(card.get('gene'))}", ""]
    chain = card.get("chain") or []
    if chain:
        lines += [f"**Chain:** {' → '.join(md_escape(c) for c in chain)}", ""]
    lines += [f"**Rationale:** {md_escape(card.get('rationale'))}", ""]
    evidence = card.get("graph_evidence") or []
    if evidence:
        lines.append("**Graph evidence:**")
        lines += [f"- {md_escape(e)}" for e in evidence]
        lines.append("")
    claims = card.get("claims") or []
    if claims:
        lines.append("**Claims:**")
        for cl in claims:
            cites = ", ".join(_cite(c) for c in (cl.get("citations") or []))
            tail = f" ({cites})" if cites else ""
            lines.append(f"- {md_escape(cl.get('text'))}{tail}")
        lines.append("")
    lines += [f"**Uncertainty:** {md_escape(card.get('uncertainty'))}", "", f"_{IN_SILICO_LINE}_"]
    return "\n".join(lines)


def result_markdown(question: str, result: dict) -> str:
    parts = [
        "# AlzGraph answer",
        "",
        f"**Question:** {md_escape(question)}",
        "",
        "## Answer",
        "",
        md_escape(result.get("answer")),
        "",
    ]
    for card in result.get("cards") or []:
        parts += [card_markdown(card), ""]
    pmids = result.get("cited_pmids") or []
    if pmids:
        parts += ["## Cited PMIDs", ""]
        parts += [f"- {_cite(p)}" for p in pmids]
        parts.append("")
    parts.append(f"_{IN_SILICO_LINE}_")
    return "\n".join(parts)


def trace_rows(trace: list[dict]) -> list[dict]:
    rows = []
    for t in trace or []:
        detail = json.dumps(t.get("detail"), ensure_ascii=False, separators=(",", ":"), default=str)
        rows.append(
            {"ms": t.get("ms"), "step": t.get("step"), "kind": t.get("kind"), "detail": detail[:300]}
        )
    return rows
