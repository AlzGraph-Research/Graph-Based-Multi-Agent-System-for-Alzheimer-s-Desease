"""Reactome: pathways per gene."""
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from alzgraph.config import REACTOME_API, REACTOME_SLEEP, REACTOME_WORKERS, SPECIES
from alzgraph.io import log, now_utc, read_json, write_json


def reactome_pathways_for(symbol):
    """[] = nothing found (404). None = the request failed."""
    url = f"{REACTOME_API}/data/mapping/UniProt/{symbol}/pathways"
    for attempt in range(3):
        try:
            r = requests.get(url, params={"species": SPECIES},
                             headers={"accept": "application/json"}, timeout=30)
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 404:
            return []
        if 400 <= r.status_code < 500:
            return None
        if r.status_code >= 500:
            time.sleep(2 * (attempt + 1))
            continue
        time.sleep(REACTOME_SLEEP)
        return r.json()
    return None


def step_reactome(st, work, refresh):
    path = work / "reactome.json"
    if path.exists() and not refresh:
        log("[3/7] Reactome: using cached file")
        return read_json(path)
    cache_path = work / "reactome_cache.json"
    cache = read_json(cache_path) if (cache_path.exists() and not refresh) else {}
    genes = {n["symbol"]: n["gene_id"] for n in st["nodes"] if n.get("symbol")}
    todo = [s for s in genes if s not in cache]
    log(f"[3/7] Reactome: {len(todo)} genes to query ({len(genes) - len(todo)} cached) ...")

    done, failed = 0, 0
    with ThreadPoolExecutor(max_workers=REACTOME_WORKERS) as pool:
        futures = {pool.submit(reactome_pathways_for, s): s for s in todo}
        for fut in as_completed(futures):
            symbol, res = futures[fut], fut.result()
            done += 1
            if res is None:
                failed += 1
            else:
                cache[symbol] = [{"pathway_id": p.get("stId"), "name": p.get("displayName"),
                                  "in_disease": p.get("isInDisease")} for p in res]
            if done % 100 == 0:
                write_json(cache_path, cache, indent=None)
                log(f"      {done}/{len(todo)}")
    write_json(cache_path, cache, indent=None)

    records, pathways = [], {}
    for symbol, ensg in genes.items():
        for p in cache.get(symbol, []):
            records.append({"symbol": symbol, "gene_id": ensg,
                            "pathway_id": p["pathway_id"], "pathway_name": p["name"]})
            pw = pathways.setdefault(p["pathway_id"], {
                "pathway_id": p["pathway_id"], "name": p["name"],
                "in_disease": p["in_disease"], "n_genes": 0})
            pw["n_genes"] += 1
    without = [s for s in genes if not cache.get(s)]
    out = {"source": "reactome", "retrieved_at": now_utc(), "disease": st["disease"],
           "pathways": list(pathways.values()), "records": records,
           "genes_without_pathways": without}
    write_json(path, out)
    log(f"      {len(pathways)} pathways, {len(without)} genes without pathway, "
        f"{failed} failed calls")
    return out
