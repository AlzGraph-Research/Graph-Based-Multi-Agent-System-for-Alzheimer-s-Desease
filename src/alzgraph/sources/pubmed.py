"""PubMed: co-mention counts and evidence abstracts."""
import os
import re
import time
import xml.etree.ElementTree as ET

import requests

from alzgraph.config import API_KEY, CALLER, EMAIL, EUTILS, PAPERS_PER_GENE, PUBMED_SLEEP
from alzgraph.io import log, now_utc, read_json, write_json
from alzgraph.sources import opentargets

CACHE_SAVE_EVERY = 25
MAX_SYNONYMS_CHECKED = 20
MAX_SYNONYMS = 6
MIN_SYNONYM_PAPERS = 20
MAX_MESH_HEADINGS = 2
MIN_DISEASE_PAPERS = 100

_NOT_A_PHRASE = re.compile(r'[,;\[\]()"]|\s-\s|\bNOS\b|\bunspecified\b', re.IGNORECASE)
_MESH_DESCRIPTOR = re.compile(r"D\d{6}")


def eutils(endpoint, params):
    params = {**params, "tool": CALLER}
    if EMAIL:
        params["email"] = EMAIL
    if API_KEY:
        params["api_key"] = API_KEY
    for attempt in range(4):
        r = requests.get(f"{EUTILS}/{endpoint}", params=params, timeout=60)
        if r.status_code == 429:
            time.sleep(2 * (attempt + 1))
            continue
        r.raise_for_status()
        time.sleep(PUBMED_SLEEP)
        return r
    raise RuntimeError("PubMed rate limit kept failing")


def esearch(term, retmax=0, sort=None):
    params = {"db": "pubmed", "term": term, "retmode": "json", "retmax": retmax}
    if sort:
        params["sort"] = sort
    data = eutils("esearch.fcgi", params).json()
    if "esearchresult" not in data:
        raise RuntimeError(str(data)[:200])
    return data["esearchresult"]


def usable_synonym(term: str) -> bool:
    t = term.strip()
    return len(t) >= 4 and any(c.islower() for c in t) and not _NOT_A_PHRASE.search(t)


def _phrase(text: str) -> str:
    return " ".join((text or "").replace('"', " ").split())


def _unique(texts) -> list[str]:
    out, seen = [], set()
    for t in map(_phrase, texts):
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def build_disease_query(name: str, synonyms=(), mesh_headings=()) -> str:
    return " OR ".join([f'"{p}"[Title/Abstract]' for p in _unique([name, *synonyms])]
                       + [f'"{h}"[MeSH Terms]' for h in _unique(mesh_headings)])


def disease_part(disease_name):
    return build_disease_query(disease_name)


def mesh_heading(descriptor_id: str) -> str | None:
    uid = "68" + descriptor_id[1:]
    data = eutils("esummary.fcgi", {"db": "mesh", "id": uid, "retmode": "json"}).json()
    terms = ((data.get("result") or {}).get(uid) or {}).get("ds_meshterms") or []
    return terms[0] if terms else None


def lookup_disease_terms(disease: dict) -> tuple[list[str], list[str]]:
    try:
        exact, mesh_ids = opentargets.disease_synonyms(disease["id"])
    except Exception as e:
        log(f"      disease synonyms unavailable ({str(e)[:80]}), searching by the name only")
        return [], []
    seen, candidates = {_phrase(disease["name"]).lower()}, []
    for term in exact:
        p = _phrase(term)
        if usable_synonym(term) and p.lower() not in seen:
            seen.add(p.lower())
            candidates.append(p)
    counted = []
    for p in candidates[:MAX_SYNONYMS_CHECKED]:
        try:
            n = int(esearch(f'"{p}"[Title/Abstract]')["count"])
        except Exception:
            continue
        if n >= MIN_SYNONYM_PAPERS:
            counted.append((n, p))
    synonyms = [p for _, p in sorted(counted, key=lambda c: -c[0])[:MAX_SYNONYMS]]
    headings = []
    for mid in [m for m in mesh_ids if _MESH_DESCRIPTOR.fullmatch(m)][:MAX_MESH_HEADINGS]:
        try:
            heading = mesh_heading(mid)
        except Exception:
            continue
        if heading:
            headings.append(heading)
    return synonyms, headings


def _save_cache(path, disease_name, query, cache):
    tmp = path.with_name(path.name + ".tmp")
    write_json(tmp, {"disease_name": disease_name, "query": query, "genes": cache})
    os.replace(tmp, path)


def _cached_counts(path, query) -> dict:
    if not path.exists():
        return {}
    stored = read_json(path)
    if not (isinstance(stored, dict) and isinstance(stored.get("genes"), dict)):
        return {}
    used = stored.get("query") or disease_part(stored.get("disease_name") or "")
    return stored["genes"] if used == query else {}


def step_pubmed(ot, st, work, refresh):
    path = work / "pubmed_counts.json"
    if path.exists() and not refresh:
        log("[4/7] PubMed counts: using cached file")
        return read_json(path)
    disease_name = ot["disease"]["name"]
    synonyms, headings = lookup_disease_terms(ot["disease"])
    dpart = build_disease_query(disease_name, synonyms, headings)
    genes = {n["symbol"]: n["gene_id"] for n in st["nodes"] if n.get("symbol")}
    n_disease = int(esearch(dpart)["count"])
    log(f"[4/7] PubMed: counting co-mentions for {len(genes)} genes "
        f"({'with' if API_KEY else 'WITHOUT'} API key); disease search: {dpart}")
    if n_disease < MIN_DISEASE_PAPERS:
        log(f"      only {n_disease} papers match the disease search, so few genes will have "
            f"co-mentions or evidence")
    cache_path = work / "pubmed_counts_cache.json"
    cache = {} if refresh else _cached_counts(cache_path, dpart)
    todo = [s for s in genes if s not in cache]
    failed = 0
    for i, symbol in enumerate(todo, 1):
        try:
            n_co = int(esearch(f'"{symbol}"[Title/Abstract] AND ({dpart})')["count"])
            n_gene = int(esearch(f'"{symbol}"[Title/Abstract]')["count"])
            cache[symbol] = {"n_cooccurrence": n_co, "n_gene_total": n_gene}
        except Exception:
            failed += 1
        if i % CACHE_SAVE_EVERY == 0:
            _save_cache(cache_path, disease_name, dpart, cache)
        if i % 100 == 0:
            log(f"      {i}/{len(todo)}")
    if todo:
        _save_cache(cache_path, disease_name, dpart, cache)
    records = [{"symbol": s, "gene_id": genes[s], **cache[s]} for s in genes if s in cache]
    out = {"source": "pubmed", "retrieved_at": now_utc(), "disease": ot["disease"],
           "disease_query": dpart,
           "disease_terms": {"phrases": _unique([disease_name, *synonyms]),
                             "mesh_headings": _unique(headings)},
           "n_disease_papers": n_disease, "records": records}
    write_json(path, out)
    log(f"      done, {failed} failed")
    return out


def parse_articles(xml_text):
    root = ET.fromstring(xml_text)
    papers = []
    for art in root.findall(".//PubmedArticle"):
        title_el = art.find(".//ArticleTitle")
        abstract = " ".join("".join(t.itertext()) for t in art.findall(".//Abstract/AbstractText"))
        year = art.findtext(".//JournalIssue/PubDate/Year")
        if not year:
            year = (art.findtext(".//JournalIssue/PubDate/MedlineDate") or "")[:4] or None
        papers.append({"pmid": art.findtext(".//MedlineCitation/PMID"),
                       "title": "".join(title_el.itertext()) if title_el is not None else None,
                       "journal": art.findtext(".//Journal/Title"), "year": year,
                       "abstract": abstract})
    return papers


def _needs_search(have, k, query, legacy_query) -> bool:
    if not have:
        return True
    if have.get("query", legacy_query) != query:
        return True
    return len(have["papers"]) < k and have["total_papers"] > len(have["papers"])


def fetch_evidence(genes, disease_name, work, k=PAPERS_PER_GENE, disease_query=None):
    path = work / "pubmed_evidence.json"
    store = read_json(path) if path.exists() else {}
    legacy = disease_part(disease_name)
    dpart = disease_query or legacy
    for symbol in genes:
        if not _needs_search(store.get(symbol), k, dpart, legacy):
            continue
        try:
            res = esearch(f'"{symbol}"[Title/Abstract] AND ({dpart})',
                          retmax=k, sort="relevance")
            papers = []
            if res["idlist"]:
                xml = eutils("efetch.fcgi", {"db": "pubmed", "id": ",".join(res["idlist"]),
                                             "rettype": "abstract", "retmode": "xml"}).text
                papers = parse_articles(xml)
            store[symbol] = {"total_papers": int(res["count"]), "papers": papers,
                             "query": dpart}
        except Exception as e:
            log(f"      evidence for {symbol} failed: {str(e)[:80]}")
    write_json(path, store)
    return store
