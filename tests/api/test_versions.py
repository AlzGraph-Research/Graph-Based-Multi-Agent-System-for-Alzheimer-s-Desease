from alzgraph.discovery.report import version_rows


def test_versions_rows_match_report_table(client, store):
    store.new_version("MONDO_TEST", "Test disease", {"seed_min_score": 0.3}, 1, "user",
                      changed={"seed_min_score": [0.5, 0.3]})
    metas = store.versions("MONDO_TEST")
    r = client.get("/api/runs/MONDO_TEST/versions")
    assert r.status_code == 200
    rows = r.json()
    # newest first, every version (the new one is still queued), same builder as the report
    assert [x["version"] for x in rows] == [2, 1]
    assert rows == list(reversed(version_rows(metas)))
    assert rows[0]["status"] == "queued" and rows[1]["status"] == "done"
    assert set(rows[0]) >= {"version", "trigger", "changed", "status", "counts", "best_auroc",
                            "created_at"}
    assert rows[0]["changes"] == {"seed_min_score": [0.5, 0.3]}
    assert rows[0]["changed"] == "seed_min_score=0.5→0.3" and rows[1]["changes"] == {}


def test_versions_unknown_disease_is_404(client):
    assert client.get("/api/runs/NOPE/versions").status_code == 404
    assert client.get("/api/runs/a.b/versions").status_code == 404
