"""Offline provenance regression tests across the actual research modules."""

from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator import store
from test_comparisons import study
from test_structure import academic_pdf

PATH = "/api/research/impact"


def inspect(client, scope, kind, native_id, *, direction="downstream", depth=8, limit=80):
    return client.post(PATH, json=scope | {"kind": kind, "native_id": native_id, "direction": direction,
                                          "depth": depth, "limit": limit})


def node(graph, kind, native):
    return next(item for item in graph["nodes"] if item["kind"] == kind and item["native_id"] == str(native))


def root(graph):
    return next(item for item in graph["nodes"] if item["id"] == graph["root"])


def gap_and_plan(client, scope):
    gap = client.post("/api/research/gaps/generate", json=scope).json()["created"][0]
    review = client.post(f"/api/research/gaps/{gap}/reviews", json=scope | {
        "decision": "narrow_scope", "note": "Use the matched protocol.",
    })
    assert review.status_code == 201, review.text
    plan = client.post("/api/research/experiments", json=scope | {"gap_id": gap})
    assert plan.status_code == 201, plan.text
    return gap, plan.json()["id"]


def test_registry_traces_native_artifacts_and_review_changes(tmp_path):
    path = tmp_path / "impact.sqlite3"
    corpus = store.Corpus(path)
    corpus.initialize()
    left = study(corpus, "left", "The optical assay improved growth.", {"limitation": "External validation was omitted."})
    right = study(corpus, "right", "The optical assay decreased growth.")
    scope = {"paper_ids": [left[0], right[0]]}
    with TestClient(create_app(path), base_url="http://localhost") as client:
        gap, plan = gap_and_plan(client, scope)
        compare = client.post("/api/research/comparisons", json=scope | {"left_id": left[1], "right_id": right[1]}).json()
        matrix_args = scope | {"dimensions": ["claims", "gaps"]}
        matrix = client.post("/api/research/synthesis", json=matrix_args).json()
        assert client.post("/api/research/synthesis", json=matrix_args).json()["id"] == matrix["id"]
        graph = inspect(client, scope, "passage", left[2]).json()
        assert node(graph, "claim", left[1])["state"] == "current"
        assert node(graph, "gap", gap)["state"] == "current"
        assert node(graph, "experiment", plan)["state"] == "current"
        assert node(graph, "comparison", compare["id"])["state"] == "current"
        assert node(graph, "synthesis", matrix["id"])["state"] == "current"
        standalone = client.post("/api/research/experiments", json=scope | {
            "fields": {"question": "Does calibration predict growth?"}, "premise_ids": [left[2]],
        }).json()
        successor = client.post("/api/research/experiments", json=scope | {
            "previous_id": standalone["id"], "fields": {"hypothesis": "Calibration could change the observed growth."},
        }).json()
        assert root(inspect(client, scope, "experiment", standalone["id"]).json())["state"] == "superseded"
        assert root(inspect(client, scope, "experiment", successor["id"]).json())["state"] == "current"
        assert inspect(client, {"paper_ids": [left[0]]}, "experiment", plan).status_code == 404
        narrow = inspect(client, {"paper_ids": [left[0]]}, "passage", left[2]).json()
        assert all(n["kind"] not in {"comparison", "experiment", "synthesis", "gap"} for n in narrow["nodes"])
        first_review = client.post(f"/api/research/claims/{left[1]}/reviews", json=scope | {
            "decision": "confirmed", "note": "First adjudication.",
        })
        assert first_review.status_code == 201
        graph = inspect(client, scope, "claim", left[1]).json()
        affected = node(graph, "experiment", plan)
        cause = affected["cause"]["id"]
        assert affected["state"] == "requires_review" and affected["distance"] >= 2
        assert affected["cause"]["cause"] == "claim_review_changed"
        assert node(graph, "comparison", compare["id"])["state"] == "requires_review"
        assert node(graph, "synthesis", matrix["id"])["state"] == "requires_review"
        assert node(graph, "claim_review", first_review.json()["review_id"])["state"] == "current"
        payload = scope | {"node_id": affected["id"], "event_id": cause, "decision": "reviewed"}
        assert client.post(PATH + "/review", json=payload).json()["review"]["decision"] == "reviewed"
        assert client.post(PATH + "/review", json=payload).status_code == 201
        assert client.post(f"/api/research/claims/{left[1]}/reviews", json=scope | {
            "decision": "rejected", "note": "Corrected finding.",
        }).status_code == 201
        assert client.post(PATH + "/review", json=payload).status_code == 422
    with TestClient(create_app(path), base_url="http://localhost") as client:
        assert root(inspect(client, scope, "experiment", plan, direction="upstream").json())["state"] == "requires_review"
        assert client.get(f"/api/evidence/{left[2]}").status_code == 200
        assert client.delete("/api/papers/" + left[0]).status_code == 204
        tombstones = inspect(client, scope, "paper", left[0]).json()
        assert root(tombstones)["state"] == "missing_source"
        assert node(tombstones, "experiment", plan)["state"] == "invalidated"
        assert node(tombstones, "synthesis", matrix["id"])["state"] == "missing_source"
        assert "External validation was omitted" not in str(tombstones)
        assert client.get(f"/api/evidence/{left[2]}").status_code == 404
        replacement = study(corpus, "new-version", "The revised paper provides independent calibration.")
        assert root(inspect(client, {"paper_ids": [replacement[0]]}, "paper", replacement[0]).json())["state"] == "current"
        assert client.post(f"/api/research/experiments/{plan}/inspect", json=scope).status_code == 404


def test_cell_incarnations_and_cycles_keep_traversal_bounded(tmp_path):
    path = tmp_path / "impact.sqlite3"
    corpus = store.Corpus(path)
    pdf = academic_pdf()
    paper = store.fingerprint(pdf)
    scope = {"paper_ids": [paper]}
    with TestClient(create_app(path), base_url="http://localhost") as client:
        assert client.post("/api/papers", files={"files": ("table.pdf", pdf, "application/pdf")}).status_code == 200
        source = f"{paper}.layout1.grid.1.2.2"
        calculation = client.post("/api/research/numerical", json=scope | {
            "operation": "convert", "target_unit": "ms", "operands": [{"source_id": source, "original": "1.25", "unit": "s"}],
        }).json()
        graph = inspect(client, scope, "table_cell", source).json()
        assert root(graph)["navigation"]["page"] == 2
        cell = root(graph)["id"]
        dependent = node(graph, "calculation", calculation["id"])
        with corpus.connect() as db:
            db.execute("INSERT INTO impact_edges VALUES(?,?,?,1)", (cell, dependent["id"], "fixture_cycle"))
        cyclic = inspect(client, scope, "table_cell", source).json()
        assert {cell, dependent["id"]} == {item["id"] for item in cyclic["nodes"]}
        short = inspect(client, scope, "table_cell", source, limit=1).json()
        assert len(short["nodes"]) == 1 and short["truncated"]
        with corpus.connect() as db:
            db.execute("UPDATE paper_layouts SET layout=json_set(layout,'$.grids[0].cells[3].text','2.50') WHERE paper_id=?",
                       (paper,))
        prior = client.post(PATH, json=scope | {"node_id": cell}).json()
        assert root(prior)["state"] == "missing_source"
        assert node(prior, "calculation", calculation["id"])["state"] == "invalidated"
        assert root(inspect(client, scope, "table_cell", source).json())["id"] != cell


def test_migration_backfills_schema_13_and_preserves_citations(tmp_path):
    corpus = store.Corpus(tmp_path / "schema13.sqlite3")
    with corpus.connect() as db:
        for sql in (*store.SCHEMA, *store.OCR_MIGRATION, store.LAYOUT_MIGRATION, *store.JOB_MIGRATION,
                    *store.RETRIEVAL_MIGRATION, *store.CLAIM_MIGRATION, *store.COMPARISON_MIGRATION,
                    *store.DISCOVERY_MIGRATION, *store.GAP_MIGRATION, *store.REPRODUCIBILITY_MIGRATION,
                    *store.NUMERICAL_MIGRATION, *store.STRESS_MIGRATION, *store.EXPERIMENT_MIGRATION):
            db.execute(sql)
        db.execute("PRAGMA user_version=13")
    left = study(corpus, "older", "The optical assay has a known limitation.", {"limitation": "Calibration is uncertain."})
    scope = {"paper_ids": [left[0]]}
    from navigator.gaps import generate, review_gap
    from navigator.experiment import Draft, save
    gap = generate(corpus, scope["paper_ids"])["created"][0]
    review_gap(corpus, gap, scope["paper_ids"], "narrow_scope", "Earlier scope review.")
    plan = save(corpus, Draft(**scope, gap_id=gap))
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        graph = inspect(client, scope, "experiment", plan["id"], direction="upstream").json()
        assert node(graph, "passage", left[2])["navigation"]["id"] == left[2]
        assert node(graph, "claim", left[1])["state"] == "current"
        assert client.get(f"/api/evidence/{left[2]}").json()["quote"].startswith("The optical assay")
        with corpus.connect() as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 16
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_revised_passage_stays_resolvable_and_requires_plan_reassessment(tmp_path):
    corpus = store.Corpus(tmp_path / "impact.sqlite3")
    corpus.initialize()
    paper = study(corpus, "sample", "The oldsource optical assay showed growth.")
    scope = {"paper_ids": [paper[0]]}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        proposed = client.post("/api/research/experiments", json=scope | {
            "fields": {"question": "Does the assay improve optical measurements?"}, "premise_ids": [paper[2]],
        }).json()
        with corpus.connect() as db:
            db.execute("UPDATE passages SET quote=replace(quote,'oldsource','revisedsource') WHERE id=?", (paper[2],))
        assert "revisedsource" in client.get("/api/evidence/" + paper[2]).json()["quote"]
        assert corpus.search("oldsource", [paper[0]], None, 5) == []
        graph = inspect(client, scope, "experiment", proposed["id"], direction="upstream").json()
        assert root(graph)["state"] == "stale"
        assert root(graph)["cause"]["node_id"] == node(graph, "passage", paper[2])["id"]
        assert client.post(f"/api/research/experiments/{proposed['id']}/inspect", json=scope).json()["stale"]
        refreshed = client.post("/api/research/experiments", json=scope | {"previous_id": proposed["id"], "premise_ids": [paper[2]]})
        assert refreshed.status_code == 201, refreshed.text
        assert "revisedsource" in refreshed.json()["researcher_evidence"][0]["quote"]
        assert root(inspect(client, scope, "experiment", refreshed.json()["id"]).json())["state"] == "current"
        with corpus.connect() as db:
            db.execute("DELETE FROM passages WHERE id=?", (paper[2],))
        assert client.get("/api/evidence/" + paper[2]).status_code == 404
        assert root(inspect(client, scope, "claim", paper[1]).json())["state"] == "invalidated"


def test_counterexample_screening_reaches_the_originating_gap_and_plan(tmp_path):
    from test_discovery import SampleTransport

    corpus = store.Corpus(tmp_path / "screened.sqlite3")
    corpus.initialize()
    paper = study(corpus, "optical", "Optical trees were measured.", {"limitation": "Calibration was not reported."})
    scope = {"paper_ids": [paper[0]]}
    with TestClient(create_app(corpus.path, discovery_transport=SampleTransport()), base_url="http://localhost") as client:
        gap, _ = gap_and_plan(client, scope)
        search = client.post(f"/api/research/gaps/{gap}/challenge", json=scope | {"allow_external": True}).json()
        candidate = search["counterexamples"][0]["id"]
        plan = client.post("/api/research/experiments", json=scope | {"gap_id": gap}).json()["id"]
        review = client.post(f"/api/research/gaps/{gap}/counterexamples/{candidate}/reviews", json=scope | {
            "verdict": "related_but_different", "note": "The comparison study uses a different calibration protocol.",
        })
        assert review.status_code == 201, review.text
        graph = inspect(client, scope, "gap", gap).json()
        assert node(graph, "experiment", plan)["cause"]["cause"] == "counterexample_review_changed"
        assert any(item["kind"] == "counterexample_review" for item in graph["nodes"])
        assert client.post(f"/api/research/experiments/{plan}/inspect", json=scope).json()["stale"]
