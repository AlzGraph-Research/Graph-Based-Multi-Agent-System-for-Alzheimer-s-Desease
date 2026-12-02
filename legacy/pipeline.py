#!/usr/bin/env python3
"""Disease name -> Open Targets + STRING + Reactome + PubMed -> graph -> ranking ->
evaluation -> report.md + graph.png + graph.html.

Intermediate data:  data/<disease_id>/
Final outputs:      reports/<disease-name>_<disease_id>/
"""
import os
import re
import sys
import json
import math
import time
import random
import pickle
import argparse
import datetime
import textwrap
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
import numpy as np
import networkx as nx
from scipy import sparse
from scipy.stats import hypergeom, rankdata
import matplotlib
matplotlib.use("Agg")                       # only save files, no window
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from dotenv import load_dotenv

load_dotenv()

# ============================================================ config
DATA_ROOT = Path("../data")
REPORT_ROOT = Path("../reports")

OT_URL = "https://api.platform.opentargets.org/api/v4/graphql"
STRING_API = "https://string-db.org/api/json"
REACTOME_API = "https://reactome.org/ContentService"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
SPECIES = 9606                                  # Homo sapiens (NCBI taxon ID)
CALLER = "pathway_discovery_course_project"

EMAIL = os.environ.get("NCBI_EMAIL")
API_KEY = os.environ.get("NCBI_API_KEY")
PUBMED_SLEEP = 0.12 if API_KEY else 0.35

# pengumpulan data
MAX_GENES = 20000            # jumlah maksimum gen Open Targets yang diunduh (cukup besar, jadi semua gen penyakit terambil)
SEED_MIN_SCORE = 0.5         # skor Open Targets minimum agar sebuah gen menjadi seed (titik awal pencarian gen baru)
MIN_SEEDS = 30               # kalau gen yang lolos ambang kurang dari ini, ambil 30 gen teratas sebagai seed
MAX_SEEDS = 300              # batas atas jumlah seed, supaya jaringan STRING tidak terlalu besar
PARTNERS_PER_SEED = 10       # jumlah mitra interaksi STRING yang diambil per seed (sumber gen kandidat baru)
STRING_MIN_SCORE = 700       # skor interaksi STRING minimum, skala 0-1000 (700 = keyakinan tinggi)
REACTOME_WORKERS = 5         # jumlah permintaan Reactome yang berjalan bersamaan
REACTOME_SLEEP = 0.2         # jeda (detik) setelah tiap panggilan Reactome yang berhasil, supaya tidak membebani server

# analisis
NOVEL_BELOW = 0.3            # gen non-seed dengan skor Open Targets di bawah ini disebut kandidat "baru" (gen yang tidak ada di Open Targets dihitung 0)
RESTART = 0.3                # peluang random walk melompat kembali ke seed di tiap langkah (makin besar, hasil makin dekat ke seed)
HIDE_FRAC = 0.2              # porsi seed yang disembunyikan di tiap pengacakan evaluasi (20%)
N_REPEATS = 20               # berapa kali evaluasi diulang dengan pengacakan berbeda
RANDOM_SEED = 42             # angka acak tetap supaya evaluasi bisa diulang dengan hasil sama (tidak ada hubungannya dengan "seed gen")
MIN_PATHWAY_GENES = 3        # pathway dengan gen di jaringan kurang dari ini diabaikan
TOP_GENES = 10               # jumlah gen kandidat yang masuk laporan
TOP_PATHWAYS = 10            # jumlah pathway teratas yang masuk laporan
PAPERS_PER_GENE = 5          # jumlah artikel PubMed yang diambil per gen kandidat
REPORT_LANGUAGE = "English"  # bahasa teks hipotesis di laporan (ganti ke "Indonesian" untuk bahasa Indonesia)

# visualisation
K_SEEDS = 4                  # known genes shown per candidate
MIN_PPI = 0.7                # minimum STRING score for drawn edges
N_PW_DRAWN = 5

# metode untuk meranking GEN (semua dievaluasi di analysis.py)
GENE_METHODS = ["rwr", "rwr_degnorm", "sp", "aa", "degree"]   # 4 metode graf + 1 pembanding (degree)
# metode graf yang boleh dipilih sebagai "terbaik" (degree tidak ikut, karena hanya pembanding)
GRAPH_GENE_METHODS = ["rwr", "rwr_degnorm", "sp", "aa"]

# metode untuk meranking PATHWAY
PATHWAY_METHODS = ["rwr_mass", "rwr_sqrt", "sp_mean", "aa_mean", "enrichment", "size"]  # 4 metode graf + 2 pembanding
# metode graf yang boleh dipilih sebagai "terbaik" (enrichment dan size hanya pembanding)
GRAPH_PATHWAY_METHODS = ["rwr_mass", "rwr_sqrt", "sp_mean", "aa_mean"]
COLORS = {"candidate": "#D85A30", "known": "#1D9E75", "pathway": "#BA7517", "disease": "#534AB7"}


# ============================================================ helpers
def log(msg=""):
    print(msg, flush=True)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj, indent=2):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def ot_score(G, n):
    return G.nodes[n].get("ot_score") or 0.0


# ============================================================ step 0: choose disease
SEARCH_Q = """
query search($q: String!) {
  search(queryString: $q, entityNames: ["disease"], page: {index: 0, size: 5}) {
    hits { id name description }
  }
}"""


def ot_gql(query, variables):
    r = requests.post(OT_URL, json={"query": query, "variables": variables}, timeout=60)
    r.raise_for_status()
    body = r.json()
    if body.get("errors") and not body.get("data"):
        raise RuntimeError(str(body["errors"])[:300])
    return body["data"]


def choose_disease(name, auto):
    hits = ot_gql(SEARCH_Q, {"q": name})["search"]["hits"]
    if not hits:
        sys.exit(f"No disease found in Open Targets for '{name}'.")
    log("\nMatching diseases in Open Targets:")
    for i, h in enumerate(hits, 1):
        desc = (h.get("description") or "")[:90]
        log(f"  {i}. {h['name']}  [{h['id']}]  {desc}")
    pick = 0
    if not auto and len(hits) > 1:
        ans = input("Pick a number [1]: ").strip()
        if ans.isdigit() and 1 <= int(ans) <= len(hits):
            pick = int(ans) - 1
    log(f"-> using {hits[pick]['name']} [{hits[pick]['id']}]")
    return hits[pick]["id"], hits[pick]["name"]


# ============================================================ step 1: Open Targets
ASSOC_Q = """
query assoc($efoId: String!, $index: Int!, $size: Int!) {
  disease(efoId: $efoId) {
    name
    associatedTargets(page: {index: $index, size: $size}) {
      count
      rows {
        target { id approvedSymbol approvedName }
        score
        datasourceScores { id score }
      }
    }
  }
}"""


def step_opentargets(efo_id, work, refresh):
    path = work / "opentargets.json"
    if path.exists() and not refresh:
        log("[1/7] Open Targets: using cached file")
        return read_json(path)
    log("[1/7] Open Targets: downloading disease-gene associations ...")
    rows, index, size, d = [], 0, 500, None
    while len(rows) < MAX_GENES:
        d = ot_gql(ASSOC_Q, {"efoId": efo_id, "index": index, "size": size})["disease"]
        if d is None:
            raise RuntimeError(f"No disease found for {efo_id}")
        page = d["associatedTargets"]["rows"]
        if not page:
            break
        rows += page
        index += 1
        if len(rows) >= d["associatedTargets"]["count"]:
            break
    rows = rows[:MAX_GENES]
    out = {
        "source": "opentargets", "retrieved_at": now_utc(),
        "disease": {"id": efo_id, "name": d["name"]},
        "total_associations": d["associatedTargets"]["count"],
        "records": [{
            "gene_id": r["target"]["id"], "symbol": r["target"]["approvedSymbol"],
            "name": r["target"]["approvedName"], "score": r["score"],
            "datasource_scores": {s["id"]: s["score"] for s in r["datasourceScores"]},
        } for r in rows],
    }
    write_json(path, out)
    log(f"      fetched {len(rows)} of {out['total_associations']} genes")
    return out


# ============================================================ step 2: STRING
def string_post(method, params):
    params = {**params, "species": SPECIES, "caller_identity": CALLER}
    r = requests.post(f"{STRING_API}/{method}", data=params, timeout=120)
    r.raise_for_status()
    time.sleep(1)
    return r.json()


def norm_score(x):
    x = float(x)
    return x / 1000 if x > 1 else x


def step_string(ot, work, refresh):
    path = work / "string.json"
    if path.exists() and not refresh:
        log("[2/7] STRING: using cached file")
        return read_json(path)
    log("[2/7] STRING: building the protein interaction network ...")
    ranked = sorted(ot["records"], key=lambda r: r["score"], reverse=True)
    seeds = [r for r in ranked if r["score"] >= SEED_MIN_SCORE]
    if len(seeds) < MIN_SEEDS:
        seeds = ranked[:MIN_SEEDS]
    seeds = seeds[:MAX_SEEDS]
    symbol_to_ensg = {r["symbol"]: r["gene_id"] for r in seeds}

    hits = string_post("get_string_ids", {"identifiers": "\r".join(symbol_to_ensg), "limit": 1})
    seed_string_to_ensg = {}
    for h in hits:
        ensg = symbol_to_ensg.get(h["queryItem"])
        if ensg:
            seed_string_to_ensg[h["stringId"]] = ensg
    if not seed_string_to_ensg:
        raise RuntimeError("No seed gene could be mapped to STRING IDs.")

    partners = string_post("interaction_partners", {
        "identifiers": "\r".join(seed_string_to_ensg),
        "limit": PARTNERS_PER_SEED, "required_score": STRING_MIN_SCORE})
    node_ids = set(seed_string_to_ensg)
    for p in partners:
        node_ids.update([p["stringId_A"], p["stringId_B"]])

    network = string_post("network", {
        "identifiers": "\r".join(sorted(node_ids)),
        "required_score": STRING_MIN_SCORE, "add_nodes": 0})

    names, edges = {}, {}
    for row in partners + network:
        a, b = row["stringId_A"], row["stringId_B"]
        names[a], names[b] = row["preferredName_A"], row["preferredName_B"]
        key = tuple(sorted((a, b)))
        if key in edges:
            continue
        edges[key] = {
            "string_id_a": a, "string_id_b": b,
            "symbol_a": row["preferredName_A"], "symbol_b": row["preferredName_B"],
            "score": norm_score(row["score"]),
            "channel_scores": {
                "neighborhood": norm_score(row["nscore"]), "fusion": norm_score(row["fscore"]),
                "cooccurrence": norm_score(row["pscore"]), "coexpression": norm_score(row["ascore"]),
                "experiments": norm_score(row["escore"]), "databases": norm_score(row["dscore"]),
                "textmining": norm_score(row["tscore"])},
        }
    nodes = [{"string_id": sid, "symbol": names.get(sid), "is_seed": sid in seed_string_to_ensg,
              "gene_id": seed_string_to_ensg.get(sid)} for sid in sorted(node_ids)]
    out = {"source": "string", "retrieved_at": now_utc(), "disease": ot["disease"],
           "nodes": nodes, "records": list(edges.values())}
    write_json(path, out)
    log(f"      seeds mapped {len(seed_string_to_ensg)}/{len(symbol_to_ensg)}, "
        f"nodes {len(nodes)}, edges {len(edges)}")
    return out


# ============================================================ step 3: Reactome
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


# ============================================================ step 4: PubMed counts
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
    records, failed = {}, 0
    for i, symbol in enumerate(genes, 1):
        try:
            n_co = int(esearch(f'"{symbol}"[Title/Abstract] AND ({dpart})')["count"])
            n_gene = int(esearch(f'"{symbol}"[Title/Abstract]')["count"])
        except Exception:
            failed += 1
            continue
        records[symbol] = {"symbol": symbol, "gene_id": genes[symbol],
                           "n_cooccurrence": n_co, "n_gene_total": n_gene}
        if i % 100 == 0:
            log(f"      {i}/{len(genes)}")
    out = {"source": "pubmed", "retrieved_at": now_utc(), "disease": ot["disease"],
           "n_disease_papers": n_disease, "records": list(records.values())}
    write_json(path, out)
    log(f"      done, {failed} failed")
    return out


# ============================================================ step 5: build graph
def build_graph(ot, st, rc, pm):
    disease_id, disease_name = ot["disease"]["id"], ot["disease"]["name"]
    G = nx.Graph(disease_id=disease_id, disease_name=disease_name, built_at=now_utc(),
                 n_disease_papers=pm["n_disease_papers"])
    G.add_node(disease_id, node_type="disease", name=disease_name)

    ensg_to_symbol = {}
    for r in ot["records"]:
        ensg_to_symbol[r["gene_id"]] = r["symbol"]
        G.add_node(r["symbol"], node_type="gene", gene_id=r["gene_id"], name=r["name"],
                   in_opentargets=True, ot_score=r["score"])
        G.add_edge(disease_id, r["symbol"], edge_type="disease_gene", source="opentargets",
                   weight=r["score"], datasource_scores=r["datasource_scores"])

    string_id_to_gene, alias = {}, {}
    for n in st["nodes"]:
        canon = ensg_to_symbol.get(n["gene_id"]) if n.get("gene_id") else None
        canon = canon or n.get("symbol")
        if canon is None:
            continue
        if n.get("symbol") and n["symbol"] != canon:
            alias[n["symbol"]] = canon
        string_id_to_gene[n["string_id"]] = canon
        if canon not in G:
            G.add_node(canon, node_type="gene", gene_id=n.get("gene_id"), name=None,
                       in_opentargets=False, ot_score=None)
        G.nodes[canon].update(in_string=True, is_seed=bool(n["is_seed"]), string_id=n["string_id"])

    for e in st["records"]:
        a, b = string_id_to_gene.get(e["string_id_a"]), string_id_to_gene.get(e["string_id_b"])
        if a is None or b is None or a == b:
            continue
        G.add_edge(a, b, edge_type="ppi", source="string", weight=e["score"],
                   channel_scores=e["channel_scores"])

    for p in rc["pathways"]:
        G.add_node(p["pathway_id"], node_type="pathway", name=p["name"],
                   in_disease=p["in_disease"], n_network_genes=p["n_genes"])
    for r in rc["records"]:
        gene = alias.get(r["symbol"], r["symbol"])
        if gene in G:
            G.add_edge(gene, r["pathway_id"], edge_type="gene_pathway", source="reactome", weight=1.0)

    for r in pm["records"]:
        gene = alias.get(r["symbol"], r["symbol"])
        if gene in G:
            G.nodes[gene].update(n_cooccurrence=r["n_cooccurrence"], n_gene_total=r["n_gene_total"])

    for _, d in G.nodes(data=True):
        if d["node_type"] == "gene":
            d.setdefault("in_string", False)
            d.setdefault("is_seed", False)
            d.setdefault("string_id", None)
    return G


# ============================================================ step 6: ranking + evaluation
def ppi_graph(G):
    H = nx.Graph()
    for u, v, d in G.edges(data=True):
        if d["edge_type"] == "ppi":
            H.add_edge(u, v, weight=d["weight"], length=max(1 - d["weight"], 1e-3))
    return H


def pathway_members(G, universe):
    members = defaultdict(set)
    for u, v, d in G.edges(data=True):
        if d["edge_type"] != "gene_pathway":
            continue
        gene, pw = (u, v) if G.nodes[u]["node_type"] == "gene" else (v, u)
        if gene in universe:
            members[pw].add(gene)
    return {pw: g for pw, g in members.items() if len(g) >= MIN_PATHWAY_GENES}


def rwr(H, seeds, restart=RESTART, tol=1e-9, max_iter=500):
    """Random walk with restart: node -> visiting probability."""
    nodes = list(H.nodes)
    idx = {n: i for i, n in enumerate(nodes)}
    A = sparse.csr_matrix(nx.to_scipy_sparse_array(H, nodelist=nodes, weight="weight"))
    deg = np.asarray(A.sum(axis=1)).ravel()
    W = (sparse.diags(1.0 / np.where(deg == 0, 1, deg)) @ A).T.tocsr()
    start = [idx[s] for s in seeds if s in idx]
    p0 = np.zeros(len(nodes))
    p0[start] = 1.0 / len(start)
    p = p0.copy()
    for _ in range(max_iter):
        p_next = (1 - restart) * (W @ p) + restart * p0
        done = np.abs(p_next - p).sum() < tol
        p = p_next
        if done:
            break
    return dict(zip(nodes, p))


def adamic_adar(H, seeds):
    score = defaultdict(float)
    for z in seeds:
        if z not in H:
            continue
        w = 1.0 / math.log(H.degree(z) + 1)
        for g in H[z]:
            if g not in seeds:
                score[g] += w
    return score


def gene_scores(H, visible):
    nodes = list(H.nodes)
    p = rwr(H, visible)
    deg = dict(H.degree(weight="weight"))
    dist = nx.multi_source_dijkstra_path_length(H, {s for s in visible if s in H}, weight="length")
    aa = adamic_adar(H, visible)
    return {
        "rwr": p,
        "rwr_degnorm": {n: (p[n] / math.sqrt(deg[n]) if deg[n] > 0 else 0.0) for n in nodes},
        "sp": {n: (1.0 / (1.0 + dist[n]) if n in dist else 0.0) for n in nodes},
        "aa": {n: aa.get(n, 0.0) for n in nodes},
        "degree": deg,
    }


def enrichment(members, universe, hits):
    """Hypergeometric test per pathway: pathway_id -> (p_value, hits_in_pathway)."""
    N, K = len(universe), len(hits & universe)
    out = {}
    for pw, genes in members.items():
        n, k = len(genes), len(genes & hits)
        out[pw] = (float(hypergeom.sf(k - 1, N, n, K)) if k > 0 else 1.0, k)
    return out


def pathway_scores(members, gs, hits, universe):
    enr = enrichment(members, universe, hits)
    out = defaultdict(dict)
    for pw, genes in members.items():
        mass = sum(gs["rwr"][g] for g in genes)
        out["rwr_mass"][pw] = mass
        out["rwr_sqrt"][pw] = mass / math.sqrt(len(genes))
        out["sp_mean"][pw] = float(np.mean([gs["sp"][g] for g in genes]))
        out["aa_mean"][pw] = float(np.mean([gs["aa"][g] for g in genes]))
        out["enrichment"][pw] = -math.log10(max(enr[pw][0], 1e-300))
        out["size"][pw] = len(genes)
    return out


def auroc(scores, positives):
    names = list(scores)
    y = np.array([n in positives for n in names])
    n_pos, n_neg = int(y.sum()), int((~y).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ranks = rankdata([scores[n] for n in names])
    return float((ranks[y].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def top_k(scores, k):
    return set(sorted(scores, key=scores.get, reverse=True)[:k])


def stat(values):
    v = [x for x in values if not math.isnan(x)]
    return {"mean": float(np.mean(v)) if v else float("nan"),
            "std": float(np.std(v)) if v else float("nan"), "n": len(v)}


def evaluate(H, members, seeds, known_nonseed):
    """Hide part of the known disease genes and check whether they are found again."""
    info = {"repeats": N_REPEATS, "hide_fraction": HIDE_FRAC, "seeds": len(seeds)}
    if len(seeds) < 10:
        info["note"] = "Too few seed genes for a meaningful evaluation."
        return {"info": info}
    rng = random.Random(RANDOM_SEED)
    universe = set(H.nodes)
    res = defaultdict(lambda: defaultdict(list))
    n_truth = []
    n_hide = max(1, int(len(seeds) * HIDE_FRAC))
    for _ in range(N_REPEATS):
        hidden = set(rng.sample(sorted(seeds), n_hide))
        visible = seeds - hidden
        gs = gene_scores(H, visible)
        cands = [n for n in H.nodes if n not in visible and n not in known_nonseed]
        for m in GENE_METHODS:
            sc = {n: gs[m][n] for n in cands}
            res["gene_auroc"][m].append(auroc(sc, hidden))
            res["gene_recall20"][m].append(len(top_k(sc, 20) & hidden) / len(hidden))
        enr_hidden = enrichment(members, universe, hidden)
        truth = {pw for pw, (p, k) in enr_hidden.items() if p < 0.05 and k >= 2}
        if len(truth) < 3:
            continue
        n_truth.append(len(truth))
        ps = pathway_scores(members, gs, visible, universe)
        for m in PATHWAY_METHODS:
            res["pw_auroc"][m].append(auroc(ps[m], truth))
            res["pw_prec10"][m].append(len(top_k(ps[m], 10) & truth) / 10)
    summary = {k: {m: stat(v) for m, v in d.items()} for k, d in res.items()}
    info["usable_pathway_splits"] = len(n_truth)
    summary["info"] = info
    return summary


def best_method(part, methods, fallback):
    vals = {m: part.get(m, {}).get("mean", float("nan")) for m in methods}
    vals = {m: v for m, v in vals.items() if not math.isnan(v)}
    return max(vals, key=vals.get) if vals else fallback


# ============================================================ PubMed evidence + LLM hypotheses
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


def fetch_evidence(genes, disease_name, work):
    path = work / "pubmed_evidence.json"
    store = read_json(path) if path.exists() else {}
    dpart = disease_part(disease_name)
    for symbol in genes:
        if symbol in store:
            continue
        try:
            res = esearch(f'"{symbol}"[Title/Abstract] AND ({dpart})',
                          retmax=PAPERS_PER_GENE, sort="relevance")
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


SYSTEM_PROMPT = (
    "You are a careful biomedical writing assistant. Use ONLY the evidence packet you are given. "
    "Cite papers as [PMID:12345678] using PMIDs that appear in the packet. "
    "Never invent facts, papers or numbers. If the evidence is thin, say so plainly. "
    "Association is not causation: present everything as a hypothesis.")


def build_packet(G, H, gene, score, gene_to_pw, top_pw, seeds, papers, n_total):
    neighbors = sorted(((nb, H[gene][nb]["weight"]) for nb in H[gene] if nb in seeds),
                       key=lambda x: x[1], reverse=True)[:5]
    return {
        "gene": gene, "name": G.nodes[gene].get("name"),
        "network": {
            "score": round(score[gene], 6), "string_degree": H.degree(gene),
            "known_disease_gene_neighbors": [
                {"gene": nb, "string_score": round(w, 3),
                 "channels": {k: round(v, 2) for k, v in G.edges[gene, nb]["channel_scores"].items() if v > 0}}
                for nb, w in neighbors]},
        "pathways": [{"id": pw, "name": G.nodes[pw]["name"], "in_top_ranked_pathways": pw in top_pw}
                     for pw in sorted(gene_to_pw.get(gene, []))[:8]],
        "pubmed": {
            "cooccurrence_with_disease": G.nodes[gene].get("n_cooccurrence"),
            "papers_total_for_gene": G.nodes[gene].get("n_gene_total"),
            "papers_found": n_total,
            "papers": [{"pmid": p["pmid"], "year": p["year"], "title": p["title"],
                        "abstract": (p["abstract"] or "")[:700]} for p in papers]},
    }


def write_hypothesis(client, disease_name, packet, max_retries=6):
    from openai import RateLimitError
    prompt = (f"Disease: {disease_name}\nWrite in {REPORT_LANGUAGE}, 100-140 words, a hypothesis for "
              f"why gene {packet['gene']} may be involved in this disease. Cover: (1) network "
              f"evidence, (2) pathway context, (3) literature evidence, (4) uncertainty.\n\n"
              f"EVIDENCE PACKET (JSON):\n{json.dumps(packet, ensure_ascii=False)}")
    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=os.environ["LLM_MODEL"], max_tokens=350,
                messages=[{"role": "system", "content": SYSTEM_PROMPT},
                          {"role": "user", "content": prompt}])
            txt = resp.choices[0].message.content or ""
            return re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()
        except RateLimitError as e:
            m = re.search(r"try again in ([\d.]+)(ms|s)", str(e))
            wait = (float(m.group(1)) / (1000 if m.group(2) == "ms" else 1) + 1) if m else 15 * (attempt + 1)
            log(f"      LLM rate limit, waiting {wait:.0f}s")
            time.sleep(wait)
        except Exception as e:
            log(f"      LLM error: {str(e)[:120]}")
            return None
    return None


# ============================================================ step 7: visualisation
def build_subgraph(G, H, score, seeds, top_genes, top_pw, members):
    S = nx.Graph()
    known = set()
    for g in top_genes:
        near = sorted((nb for nb in H[g] if nb in seeds and H[g][nb]["weight"] >= MIN_PPI),
                      key=lambda nb: H[g][nb]["weight"], reverse=True)[:K_SEEDS]
        known.update(near)

    def tip(n):
        return (f"{n}\nscore: {score[n]:.5f}\nSTRING degree: {H.degree(n)}\n"
                f"Open Targets score: {ot_score(G, n):.2f}")

    for g in top_genes:
        S.add_node(g, kind="candidate", label=g, score=score[g], title=tip(g))
    for k in known:
        S.add_node(k, kind="known", label=k, score=score[k], title=tip(k))
    shown = set(top_genes) | known
    for u, v in H.subgraph(shown).edges:
        w = H[u][v]["weight"]
        if w >= MIN_PPI:
            S.add_edge(u, v, kind="ppi", weight=w, title=f"STRING score {w:.2f}")
    for pw in top_pw[:N_PW_DRAWN]:
        here = members[pw] & shown
        if here:
            name = G.nodes[pw]["name"]
            S.add_node(pw, kind="pathway", label=name, score=0.0, title=f"{pw}\n{name}")
            for g in here:
                S.add_edge(g, pw, kind="gene_pathway", weight=1.0)
    did = G.graph["disease_id"]
    S.add_node(did, kind="disease", label=G.graph["disease_name"], score=0.0,
               title=G.graph["disease_name"])
    for k in known:
        S.add_edge(did, k, kind="disease_gene", weight=0.2,
                   title=f"Open Targets score {ot_score(G, k):.2f}")
    return S


def draw_png(S, path, title):
    pos = nx.spring_layout(S, seed=7, k=1.5 / np.sqrt(max(len(S), 1)), iterations=300)
    fig, ax = plt.subplots(figsize=(16, 11))

    def edges_of(kind):
        return [(u, v) for u, v, d in S.edges(data=True) if d["kind"] == kind]

    ppi = edges_of("ppi")
    nx.draw_networkx_edges(S, pos, edgelist=ppi, ax=ax, edge_color="#9AA0A6",
                           width=[0.6 + 3.5 * S[u][v]["weight"] for u, v in ppi])
    nx.draw_networkx_edges(S, pos, edgelist=edges_of("gene_pathway"), ax=ax,
                           style="dashed", edge_color="#E1B87F", width=1.0)
    nx.draw_networkx_edges(S, pos, edgelist=edges_of("disease_gene"), ax=ax,
                           edge_color="#C9C5F0", width=0.8, alpha=0.6)
    cand = [d["score"] for _, d in S.nodes(data=True) if d["kind"] == "candidate"]
    top = max(cand) if cand and max(cand) > 0 else 1.0
    spec = {"known": ("o", lambda n: 350), "pathway": ("s", lambda n: 1100),
            "disease": ("D", lambda n: 1500),
            "candidate": ("o", lambda n: 500 + 1800 * S.nodes[n]["score"] / top)}
    for kind, (shape, size) in spec.items():
        nodes = [n for n, d in S.nodes(data=True) if d["kind"] == kind]
        if nodes:
            nx.draw_networkx_nodes(S, pos, nodelist=nodes, node_color=COLORS[kind], node_shape=shape,
                                   node_size=[size(n) for n in nodes], edgecolors="white",
                                   linewidths=1.5, ax=ax)
    gene_labels = {n: d["label"] for n, d in S.nodes(data=True) if d["kind"] in ("candidate", "known")}
    other = {n: textwrap.fill(d["label"], 22) for n, d in S.nodes(data=True)
             if d["kind"] in ("pathway", "disease")}
    nx.draw_networkx_labels(S, pos, labels=gene_labels, font_size=9, font_weight="bold", ax=ax)
    nx.draw_networkx_labels(S, pos, labels=other, font_size=7, ax=ax,
                            bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.8))
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=COLORS["candidate"], markersize=12,
               label="candidate gene (size = score)"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor=COLORS["known"], markersize=10,
               label="known disease gene"),
        Line2D([0], [0], marker="s", color="w", markerfacecolor=COLORS["pathway"], markersize=11,
               label="Reactome pathway"),
        Line2D([0], [0], marker="D", color="w", markerfacecolor=COLORS["disease"], markersize=10,
               label="disease")]
    ax.legend(handles=handles, loc="lower left", frameon=False)
    ax.set_title(title, fontsize=15)
    fig.text(0.5, 0.01, "Line thickness = STRING score. Dashed = pathway membership. "
             "Shows network proximity, not causation.", ha="center", fontsize=9)
    ax.axis("off")
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def write_html(S, path):
    try:
        from pyvis.network import Network
    except ImportError:
        log("      pyvis not installed -> skipping interactive HTML (python -m pip install pyvis)")
        return None
    net = Network(height="800px", width="100%", bgcolor="#ffffff", font_color="#222222",
                  cdn_resources="in_line")
    net.barnes_hut(gravity=-6000, spring_length=150)
    shapes = {"candidate": "dot", "known": "dot", "pathway": "box", "disease": "diamond"}
    top = max([d["score"] for _, d in S.nodes(data=True) if d["kind"] == "candidate"] or [1.0]) or 1.0
    for n, d in S.nodes(data=True):
        size = 16 + 24 * d["score"] / top if d["kind"] == "candidate" else 14
        label = d["label"][:32] if d["kind"] == "pathway" else d["label"]
        net.add_node(n, label=label, title=d["title"], color=COLORS[d["kind"]],
                     shape=shapes[d["kind"]], size=size)
    for u, v, d in S.edges(data=True):
        if d["kind"] == "ppi":
            net.add_edge(u, v, width=1 + 4 * d["weight"], color="#9AA0A6", title=d["title"])
        elif d["kind"] == "gene_pathway":
            net.add_edge(u, v, dashes=True, color="#E1B87F", width=1)
        else:
            net.add_edge(u, v, color="#C9C5F0", width=1, title=d.get("title", ""))
    net.write_html(str(path))
    return path


# ============================================================ report
def md_table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def fmt(s):
    return f"{s['mean']:.3f} ± {s['std']:.3f}" if s and not math.isnan(s["mean"]) else "n/a"


LIMITATIONS = """\
- The STRING network was built around the seed genes, so the candidate pool is biased towards their neighbours.
- "Known disease-pathway links" are derived by enrichment of known genes in Reactome pathways (within-network universe, no multiple-testing correction), not taken from a curated disease-pathway database.
- Open Targets literature evidence and STRING text-mining/database channels overlap with the knowledge being hidden, so the evaluation may be optimistic.
- Random-walk scores favour well-connected genes; compare the degree-normalised rank given for each candidate.
- PubMed co-mention is not evidence of causation, and gene-symbol ambiguity can inflate counts.
- Hypothesis texts are generated by an LLM from the evidence packet; check every claim against the cited papers before use.
- Results come from one disease and random splits, and will vary with parameters."""


def write_report(path, G, H, ot, run, seeds, summary, best_gene, best_pw, top_genes, top_pw,
                 members, enr, gs, rank_dn, texts, packets, gene_to_pw):
    name = G.graph["disease_name"]
    L = [f"# Candidate mechanisms for {name}",
         f"_Generated {datetime.date.today()} | disease ID {G.graph['disease_id']}_", "",
         "## Method",
         f"Known disease genes (Open Targets, {len(seeds)} seeds out of {len(ot['records'])} "
         f"retrieved, {ot['total_associations']} in total) were placed on a STRING "
         "protein-interaction network. Genes were ranked with random walk with restart, shortest "
         "paths and Adamic-Adar link prediction, and Reactome pathways were scored from their "
         f"member genes. A gene counts as novel if its Open Targets score is below {NOVEL_BELOW}. "
         f"Selected gene method: **{best_gene}**; pathway method: **{best_pw}**.", "",
         "## Evaluation (hidden-link recovery)"]
    info = summary["info"]
    if "note" in info:
        L += [info["note"], ""]
    else:
        L += [f"{info['repeats']} random splits, {int(info['hide_fraction'] * 100)}% of the "
              f"{info['seeds']} seed genes hidden each time. Pathway truth = pathways enriched "
              f"(p<0.05) among the hidden genes ({info.get('usable_pathway_splits', 0)} usable splits).", "",
              "**Gene level**", "",
              md_table(["Method", "AUROC", "Recall@20"],
                       [[m, fmt(summary.get("gene_auroc", {}).get(m)),
                         fmt(summary.get("gene_recall20", {}).get(m))] for m in GENE_METHODS]), "",
              "**Pathway level**", "",
              md_table(["Method", "AUROC", "Precision@10"],
                       [[m, fmt(summary.get("pw_auroc", {}).get(m)),
                         fmt(summary.get("pw_prec10", {}).get(m))] for m in PATHWAY_METHODS]), "",
              "AUROC near 0.5 means no better than random. Graph methods should beat the baselines "
              "(degree, enrichment, size) to be worth using.", ""]

    L += ["## Candidate genes", "",
          md_table(["#", "Gene", "Name", "Score", "STRING degree", "Rank (deg-norm)", "OT score",
                    "PubMed co-mentions"],
                   [[i, g, G.nodes[g].get("name") or "-", f"{gs[best_gene][g]:.5f}", H.degree(g),
                     rank_dn[g], f"{ot_score(G, g):.2f}", G.nodes[g].get("n_cooccurrence")]
                    for i, g in enumerate(top_genes, 1)]), "",
          "## Top-ranked pathways", ""]
    rows = []
    for i, pw in enumerate(top_pw, 1):
        p, k = enr[pw]
        status = "known (enriched in known genes)" if (p < 0.05 and k >= 2) else "NEW (weak support)"
        cand = ", ".join(g for g in top_genes if g in members[pw]) or "-"
        rows.append([i, pw, G.nodes[pw]["name"], len(members[pw]), f"{p:.2e}", status, cand])
    L += [md_table(["#", "Pathway ID", "Name", "Genes", "p (known genes)", "Status",
                    "Candidate genes"], rows), "", "## Hypotheses", ""]

    for i, (g, pk, txt) in enumerate(zip(top_genes, packets, texts), 1):
        L += [f"### {i}. {g}" + (f" ({pk['name']})" if pk["name"] else ""),
              f"Score {pk['network']['score']} | STRING degree {pk['network']['string_degree']} | "
              f"PubMed co-mentions with disease: {pk['pubmed']['cooccurrence_with_disease']}", ""]
        if txt:
            allowed = {p["pmid"] for p in pk["pubmed"]["papers"]}
            unknown = set(re.findall(r"PMID[:\s]*(\d+)", txt)) - allowed
            L += [txt, ""]
            if unknown:
                L += [f"> WARNING: cited PMIDs not in the evidence packet: {sorted(unknown)}", ""]
        else:
            L += ["_Hypothesis text not generated (LLM skipped or unavailable)._", ""]
        if pk["pubmed"]["papers"]:
            L += ["References:"] + [f"- PMID:{p['pmid']} ({p['year']}) {p['title']}"
                                    for p in pk["pubmed"]["papers"]] + [""]
        else:
            L += ["_No PubMed paper mentions this gene together with the disease._", ""]
    L += ["## Limitations", LIMITATIONS, ""]
    Path(path).write_text("\n".join(L), encoding="utf-8")


# ============================================================ main
def main():
    ap = argparse.ArgumentParser(description="Disease name -> report.md + graph visualisation")
    ap.add_argument("disease", nargs="*", help="disease name (asked interactively if omitted)")
    ap.add_argument("--auto", action="store_true", help="pick the first search hit without asking")
    ap.add_argument("--refresh", action="store_true", help="ignore cached data and re-download")
    ap.add_argument("--skip-llm", action="store_true", help="do not write LLM hypotheses")
    ap.add_argument("--no-open", action="store_true", help="do not open the results when done")
    args = ap.parse_args()

    name = " ".join(args.disease).strip() or input("Disease name: ").strip()
    if not name:
        sys.exit("No disease name given.")
    efo_id, disease_name = choose_disease(name, args.auto)

    work = DATA_ROOT / efo_id
    slug = re.sub(r"[^a-z0-9]+", "-", disease_name.lower()).strip("-")
    out_dir = REPORT_ROOT / f"{slug}_{efo_id}"
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    ot = step_opentargets(efo_id, work, args.refresh)
    st = step_string(ot, work, args.refresh)
    rc = step_reactome(st, work, args.refresh)
    pm = step_pubmed(ot, st, work, args.refresh)

    log("[5/7] Building the graph ...")
    G = build_graph(ot, st, rc, pm)
    with open(work / "graph.pkl", "wb") as f:
        pickle.dump(G, f)
    H = ppi_graph(G)
    seeds = {n for n in H.nodes if G.nodes[n]["is_seed"]}
    if not seeds:
        sys.exit("No seed genes ended up in the interaction network. Cannot rank candidates.")
    universe = set(H.nodes)
    members = pathway_members(G, universe)
    known_nonseed = {n for n in H.nodes if n not in seeds and ot_score(G, n) >= NOVEL_BELOW}
    log(f"      graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges | "
        f"PPI: {H.number_of_nodes()} genes, {H.number_of_edges()} edges | seeds {len(seeds)}")

    log("[6/7] Ranking and evaluating (this takes a few minutes) ...")
    summary = evaluate(H, members, seeds, known_nonseed)
    write_json(work / "evaluation.json", summary)
    best_gene = best_method(summary.get("gene_auroc", {}), GRAPH_GENE_METHODS, "rwr")
    best_pw = best_method(summary.get("pw_auroc", {}), GRAPH_PATHWAY_METHODS, "rwr_sqrt")
    log(f"      best gene method: {best_gene} | best pathway method: {best_pw}")

    gs = gene_scores(H, seeds)
    ps = pathway_scores(members, gs, seeds, universe)
    enr = enrichment(members, universe, seeds)
    novel = [n for n in H.nodes if n not in seeds and ot_score(G, n) < NOVEL_BELOW]
    top_genes = sorted(novel, key=lambda n: gs[best_gene][n], reverse=True)[:TOP_GENES]
    rank_dn = {n: i for i, n in enumerate(sorted(novel, key=lambda n: gs["rwr_degnorm"][n],
                                                 reverse=True), 1)}
    top_pw = sorted(members, key=lambda pw: ps[best_pw][pw], reverse=True)[:TOP_PATHWAYS]
    gene_to_pw = defaultdict(set)
    for pw, genes in members.items():
        for g in genes:
            gene_to_pw[g].add(pw)
    log(f"      novel genes: {len(novel)} | top candidates: {', '.join(top_genes)}")

    evidence = fetch_evidence(top_genes, disease_name, work) if top_genes else {}
    packets = [build_packet(G, H, g, gs[best_gene], gene_to_pw, set(top_pw), seeds,
                            evidence.get(g, {}).get("papers", []),
                            evidence.get(g, {}).get("total_papers", 0)) for g in top_genes]

    texts = [None] * len(top_genes)
    llm_ok = (not args.skip_llm) and all(os.environ.get(k) for k in
                                         ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"))
    if llm_ok and top_genes:
        from openai import OpenAI
        client = OpenAI(base_url=os.environ["LLM_BASE_URL"], api_key=os.environ["LLM_API_KEY"])
        hyp_path = work / "hypotheses.json"
        cache = read_json(hyp_path) if (hyp_path.exists() and not args.refresh) else {}
        for i, pk in enumerate(packets):
            g = pk["gene"]
            if g not in cache:
                log(f"      hypothesis {i + 1}/{len(packets)}: {g}")
                res = write_hypothesis(client, disease_name, pk)
                if res:
                    cache[g] = res
                    write_json(hyp_path, cache)
            texts[i] = cache.get(g)
    elif not args.skip_llm:
        log("      LLM settings missing in .env -> hypotheses skipped")

    log("[7/7] Writing report and drawing the graph ...")
    report_path = out_dir / "report.md"
    write_report(report_path, G, H, ot, None, seeds, summary, best_gene, best_pw, top_genes, top_pw,
                 members, enr, gs, rank_dn, texts, packets, gene_to_pw)

    png_path, html_path = out_dir / "graph.png", None
    if top_genes:
        S = build_subgraph(G, H, gs[best_gene], seeds, top_genes, top_pw, members)
        draw_png(S, png_path, f"Top {len(top_genes)} candidates for {disease_name}")
        html_path = write_html(S, out_dir / "graph.html")
    else:
        log("      no novel candidate genes -> graph not drawn (try raising NOVEL_BELOW)")

    log(f"\nDone in {(time.time() - t0) / 60:.1f} min. Results in: {out_dir.resolve()}")
    log(f"  {report_path.name}" + (f", {png_path.name}" if top_genes else "")
        + (f", {html_path.name}" if html_path else ""))
    if not args.no_open and top_genes:
        webbrowser.open("file://" + str((html_path or png_path).resolve()))


if __name__ == "__main__":
    main()