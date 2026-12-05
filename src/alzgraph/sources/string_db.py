"""STRING: protein interaction network."""
import time

import requests

from alzgraph.config import CALLER, MIN_SEEDS, SPECIES, STRING_API
from alzgraph.io import log, now_utc, read_json, write_json
from alzgraph.pipeline.settings import CollectSettings


def string_post(method, params):
    params = {**params, "species": SPECIES, "caller_identity": CALLER}
    r = requests.post(f"{STRING_API}/{method}", data=params, timeout=120)
    r.raise_for_status()
    time.sleep(1)
    return r.json()


def norm_score(x):
    x = float(x)
    return x / 1000 if x > 1 else x


def select_seeds(records, settings: CollectSettings):
    """Open Targets records used as seeds: above the score threshold (or the top MIN_SEEDS
    when too few pass it), capped at max_seeds."""
    ranked = sorted(records, key=lambda r: r["score"], reverse=True)
    seeds = [r for r in ranked if r["score"] >= settings.seed_min_score]
    if len(seeds) < MIN_SEEDS:
        seeds = ranked[:MIN_SEEDS]
    return seeds[:settings.max_seeds]


def step_string(ot, work, refresh, settings: CollectSettings | None = None):
    settings = settings or CollectSettings()
    path = work / "string.json"
    if path.exists() and not refresh:
        log("[2/7] STRING: using cached file")
        return read_json(path)
    log("[2/7] STRING: building the protein interaction network ...")
    seeds = select_seeds(ot["records"], settings)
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
        "limit": settings.partners_per_seed, "required_score": settings.string_min_score})
    node_ids = set(seed_string_to_ensg)
    for p in partners:
        node_ids.update([p["stringId_A"], p["stringId_B"]])

    network = string_post("network", {
        "identifiers": "\r".join(sorted(node_ids)),
        "required_score": settings.string_min_score, "add_nodes": 0})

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
