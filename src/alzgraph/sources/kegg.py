"""KEGG: human pathways per gene (web platform only; never part of a public release)."""
import time

import requests

from alzgraph.config import KEGG_API
from alzgraph.io import log, now_utc, read_json, write_json

ENDPOINTS = {"genes": "/list/hsa", "links": "/link/pathway/hsa", "pathways": "/list/pathway/hsa"}
NAME_SUFFIX = " - Homo sapiens (human)"
DISEASE_PREFIX = "hsa05"  # KEGG "Human Diseases" maps: kept out of ranking and evaluation
# global and overview maps (hsa01100 Metabolic pathways, hsa01200 Carbon metabolism, ...):
# umbrella maps of up to ~1,500 genes would dominate size-sensitive rankings, and
# Reactome's per-gene mapping returns low-level pathways only
OVERVIEW_PREFIXES = ("hsa011", "hsa012")
RETRY_STATUS = {429, 503}
# KEGG map number ranges (first two digits) -> top-level category
CATEGORIES = {"00": "metabolism", "01": "metabolism", "02": "environmental_information",
              "03": "genetic_information", "04": "cellular_and_organismal",
              "05": "human_diseases", "07": "drug_development"}


def kegg_get(path: str) -> str:
    """The text of one KEGG REST call. Raises RuntimeError when it keeps failing."""
    url = KEGG_API + path
    problem = None
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=60)
        except requests.RequestException as e:
            problem = type(e).__name__
        else:
            if r.status_code == 200:
                if not r.text.strip():
                    raise RuntimeError(f"KEGG request failed: {url} (empty response)")
                return r.text
            problem = f"HTTP {r.status_code}"
            if r.status_code < 500 and r.status_code not in RETRY_STATUS:
                break
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"KEGG request failed: {url} ({problem})")


def _rows(text: str):
    for line in text.splitlines():
        if line.strip():
            yield line.split("\t")


def _strip_path(pid: str) -> str:
    return pid.strip().removeprefix("path:")


def parse_genes(text: str) -> dict[str, list[str]]:
    """`list/hsa` -> KEGG gene id -> symbols, the official one first.

    The symbols are the last column (the second in KEGG's older two-column form) up to the
    first `;`, split on `, `."""
    genes = {}
    for cols in _rows(text):
        if len(cols) < 2:
            continue
        symbols = [s.strip() for s in cols[-1].split(";")[0].split(", ") if s.strip()]
        if symbols:
            genes[cols[0].strip()] = symbols
    return genes


def parse_links(text: str) -> list[tuple[str, str]]:
    """`link/pathway/hsa` -> (KEGG gene id, pathway id like hsa04010)."""
    return [(cols[0].strip(), _strip_path(cols[1])) for cols in _rows(text) if len(cols) >= 2]


def parse_pathways(text: str) -> dict[str, str]:
    """`list/pathway/hsa` -> pathway id -> name without the species suffix."""
    return {_strip_path(cols[0]): cols[1].strip().removesuffix(NAME_SUFFIX)
            for cols in _rows(text) if len(cols) >= 2}


def is_excluded(pathway_id: str) -> bool:
    """Human Diseases maps and global/overview maps never enter pathways or records."""
    return pathway_id.startswith((DISEASE_PREFIX, *OVERVIEW_PREFIXES))


def is_disease_map(pathway_id: str) -> bool:
    return pathway_id.startswith(DISEASE_PREFIX)


def category(pathway_id: str) -> str:
    return CATEGORIES.get(pathway_id.removeprefix("hsa")[:2], "other")


def _network_symbols(genes: dict[str, list[str]], network: set[str]) -> dict[str, str]:
    """KEGG gene id -> the network's symbol for it: the official symbol when the network
    uses it, else an alias the network uses that is no other gene's official symbol."""
    official = {syms[0] for syms in genes.values()}
    out = {}
    for gid, syms in genes.items():
        if syms[0] in network:
            out[gid] = syms[0]
            continue
        alias = next((s for s in syms[1:] if s in network and s not in official), None)
        if alias:
            out[gid] = alias
    return out


def _responses(work, refresh) -> dict[str, str]:
    cache_path = work / "kegg_cache.json"
    if cache_path.exists() and not refresh:
        cache = read_json(cache_path)
        if set(cache) == set(ENDPOINTS):
            return cache
    cache = {key: kegg_get(path) for key, path in ENDPOINTS.items()}
    write_json(cache_path, cache, indent=None)
    return cache


def step_kegg(st, work, refresh):
    # KEGG REST is free for academic use only: its data stays in the private store (the
    # web platform's HF dataset) and never goes into a GitHub release.
    path = work / "kegg.json"
    if path.exists() and not refresh:
        log("KEGG: using cached file")
        return read_json(path)
    log("KEGG: downloading genes, pathway links and pathway names ...")
    raw = _responses(work, refresh)
    names = parse_pathways(raw["pathways"])
    symbol_of = _network_symbols(parse_genes(raw["genes"]),
                                 {n["symbol"] for n in st["nodes"] if n.get("symbol")})

    links = parse_links(raw["links"])
    excluded = sorted({p for p in names if is_excluded(p)}
                      | {p for _, p in links if is_excluded(p)})
    records, pathways, seen = [], {}, set()
    for gid, pid in links:
        symbol = symbol_of.get(gid)
        if symbol is None or is_excluded(pid) or (symbol, pid) in seen:
            continue
        seen.add((symbol, pid))
        records.append({"symbol": symbol, "pathway_id": pid})
        pw = pathways.setdefault(pid, {"pathway_id": pid, "name": names.get(pid, pid),
                                       "category": category(pid), "n_genes": 0})
        pw["n_genes"] += 1
    out = {"source": "kegg", "retrieved_at": now_utc(), "disease": st["disease"],
           "pathways": list(pathways.values()), "records": records, "excluded": excluded}
    write_json(path, out)
    log(f"      {len(pathways)} KEGG pathways, {len(records)} memberships, "
        f"{len(excluded)} disease and overview maps excluded")
    return out


def without_any_pathway(rc: dict, kegg: dict | None) -> list[str]:
    """Reactome's genes without a pathway, minus those KEGG places in one."""
    in_kegg = {r["symbol"] for r in (kegg or {}).get("records", [])}
    return [g for g in rc.get("genes_without_pathways", []) if g not in in_kegg]
