"""PubMed: co-mention counts and evidence abstracts."""
import os
import time
import xml.etree.ElementTree as ET

import requests

from alzgraph.config import API_KEY, CALLER, EMAIL, EUTILS, PAPERS_PER_GENE, PUBMED_SLEEP
from alzgraph.io import log, now_utc, read_json, write_json

CACHE_SAVE_EVERY = 25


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


def disease_part(disease_name):
    return f'"{disease_name}"[Title/Abstract]'


def _save_cache(path, disease_name, cache):
    tmp = path.with_name(path.name + ".tmp")
    write_json(tmp, {"disease_name": disease_name, "genes": cache})
    os.replace(tmp, path)


def step_pubmed(ot, st, work, refresh):
    path = work / "pubmed_counts.json"
    if path.exists() and not refresh:
        log("[4/7] PubMed counts: using cached file")
        return read_json(path)
    dpart = disease_part(ot["disease"]["name"])
    genes = {n["symbol"]: n["gene_id"] for n in st["nodes"] if n.get("symbol")}
    n_disease = int(esearch(dpart)["count"])
    log(f"[4/7] PubMed: counting co-mentions for {len(genes)} genes "
        f"({'with' if API_KEY else 'WITHOUT'} API key) ...")
    disease_name = ot["disease"]["name"]
    cache_path = work / "pubmed_counts_cache.json"
    cache = {}
    if cache_path.exists():
        stored = read_json(cache_path)
        if isinstance(stored, dict) and stored.get("disease_name") == disease_name                 and isinstance(stored.get("genes"), dict):
            cache = stored["genes"]
    if refresh:
        cache = {}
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
            _save_cache(cache_path, disease_name, cache)
        if i % 100 == 0:
            log(f"      {i}/{len(todo)}")
    if todo:
        _save_cache(cache_path, disease_name, cache)
    records = [{"symbol": s, "gene_id": genes[s], **cache[s]} for s in genes if s in cache]
    out = {"source": "pubmed", "retrieved_at": now_utc(), "disease": ot["disease"],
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


def fetch_evidence(genes, disease_name, work, k=PAPERS_PER_GENE):
    path = work / "pubmed_evidence.json"
    store = read_json(path) if path.exists() else {}
    dpart = disease_part(disease_name)
    for symbol in genes:
        have = store.get(symbol)
        if have and not (len(have["papers"]) < k and have["total_papers"] > len(have["papers"])):
            continue
        try:
            res = esearch(f'"{symbol}"[Title/Abstract] AND ({dpart})',
                          retmax=k, sort="relevance")
            papers = []
            if res["idlist"]:
                xml = eutils("efetch.fcgi", {"db": "pubmed", "id": ",".join(res["idlist"]),
                                             "rettype": "abstract", "retmode": "xml"}).text
                papers = parse_articles(xml)
            store[symbol] = {"total_papers": int(res["count"]), "papers": papers}
        except Exception as e:
            log(f"      evidence for {symbol} failed: {str(e)[:80]}")
    write_json(path, store)
    return store
