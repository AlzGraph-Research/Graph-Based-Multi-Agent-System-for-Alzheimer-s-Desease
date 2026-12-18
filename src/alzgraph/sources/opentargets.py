"""Open Targets: disease search and disease-gene associations."""
import sys

import requests

from alzgraph.config import MAX_GENES, OT_URL
from alzgraph.io import log, now_utc, read_json, write_json


SEARCH_TIMEOUT_S = 10  # the web typeahead waits on this query

SEARCH_Q = """
query search($q: String!, $size: Int!) {
  search(queryString: $q, entityNames: ["disease"], page: {index: 0, size: $size}) {
    hits { id name description }
  }
}"""


def ot_gql(query, variables, timeout=60):
    r = requests.post(OT_URL, json={"query": query, "variables": variables}, timeout=timeout)
    r.raise_for_status()
    body = r.json()
    if body.get("errors") and not body.get("data"):
        raise RuntimeError(str(body["errors"])[:300])
    return body["data"]


def search_diseases(q: str, size: int = 8) -> list[dict]:
    """Diseases in Open Targets matching `q`, best first: `{id, name, description}`."""
    hits = ot_gql(SEARCH_Q, {"q": q, "size": size}, timeout=SEARCH_TIMEOUT_S)["search"]["hits"]
    return [{"id": h["id"], "name": h["name"], "description": h.get("description") or ""}
            for h in hits]


def choose_disease(name, auto):
    hits = search_diseases(name, size=5)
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


def disease_name(efo_id):
    return ot_gql("query n($id: String!) { disease(efoId: $id) { name } }",
                  {"id": efo_id})["disease"]["name"]


SYNONYMS_Q = ("query synonyms($id: String!) "
              "{ disease(efoId: $id) { synonyms { relation terms } dbXRefs } }")


def disease_synonyms(efo_id) -> tuple[list[str], list[str]]:
    d = ot_gql(SYNONYMS_Q, {"id": efo_id})["disease"] or {}
    exact = [t for s in d.get("synonyms") or [] if s.get("relation") == "hasExactSynonym"
             for t in s.get("terms") or []]
    mesh = [x.split(":", 1)[1] for x in d.get("dbXRefs") or [] if x.upper().startswith("MESH:")]
    return exact, mesh
