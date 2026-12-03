"""Offline and mocked contract acceptance of the real workflow checkpoints."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep, time

import pytest
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.comparisons import compare
from navigator.impact import Query, inspect, signal
from navigator.numerical import Calculation, run as calculate
from navigator.providers import ProviderBudgetExceeded, ProviderFailure, WorkflowBudget
from navigator.research_provider import ResearchProvider
from navigator.workflows import Action, Definition, ProviderMeter, WorkflowConflict, WorkflowQueue
from test_comparisons import study
from test_orchestration import SETTINGS, add_corpus, envelope, FIRST, SECOND


@pytest.fixture
def corpus(tmp_path):
    return add_corpus(tmp_path / "workflows.sqlite3")


def definition(template="paper_analysis", scope=None, **kwargs):
    return Definition(template=template, objective="Evaluate carbon spectroscopy", paper_ids=scope or [FIRST], **kwargs)


def terminal(client, run):
    deadline = monotonic() + 6
    while monotonic() < deadline:
        response = client.post(f"/api/workflows/{run['id']}/inspect", json={"paper_ids": run["definition"]["paper_ids"]})
        assert response.status_code == 200
        view = response.json()
        if view["status"] not in {"running", "queued"}:
            return view
        sleep(0.05)
    pytest.fail("The background workflow did not settle.")


def test_api_runs_real_scoped_checkpoints_and_erases_payload_with_source(corpus):
    definition_payload = definition(request_key="a" * 32).model_dump()
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        assert client.post("/api/workflows", json=definition_payload | {"operations": ["arbitrary"]}).status_code == 422
        assert client.post("/api/workflows", json=definition_payload | {"template": "arbitrary"}).status_code == 422
        created = client.post("/api/workflows", json=definition_payload)
        assert created.status_code == 201, created.text
        run = created.json()
        assert client.post("/api/workflows", json=definition_payload).json()["id"] == run["id"]
        assert client.post("/api/workflows", json=definition_payload | {"objective": "Changed objective"}).status_code == 409
        endpoint = f"/api/workflows/{run['id']}"
        assert client.post(endpoint + "/start", json={"paper_ids": [SECOND]}).status_code == 404
        assert client.post("/api/workflows/history", json={"paper_ids": [SECOND]}).json() == []
        assert client.post(endpoint + "/start", json={"paper_ids": [FIRST]}).status_code == 200
        assert client.post(endpoint + "/start", json={"paper_ids": [FIRST]}).status_code == 200
        result = terminal(client, run)
        assert result["status"] == "completed", result
        assert [step["attempts"] for step in result["steps"]] == [1, 1]
        assert all(s["paper_id"] == FIRST for s in result["steps"][0]["result"]["sources"])
        assert result["steps"][0]["result"]["sources"]
        report = result["steps"][1]["result"]["artifacts"][0]
        response = client.post(f"/api/research/reproducibility/{report['id']}/inspect", json={"paper_ids": [FIRST]})
        assert response.status_code == 200
        graph = inspect(corpus, Query(paper_ids=[FIRST], kind="workflow", native_id=run["id"], direction="upstream"))
        assert {"passage", "workflow", "reproducibility"}.issubset({item["kind"] for item in graph["nodes"]})
        assert client.delete(f"/api/papers/{FIRST}").status_code == 204
        assert client.post(endpoint + "/inspect", json={"paper_ids": [FIRST]}).status_code == 404
        with corpus.connect() as db:
            assert db.execute("SELECT count(*) FROM workflow_steps").fetchone()[0] == 0
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_comparison_stress_and_stale_saved_artifact(corpus):
    first = study(corpus, "Trial One", "Climate calibration improved to 40%.", {"numerical_result": "40%"})
    second = study(corpus, "Trial Two", "Climate calibration declined to 50%.", {"numerical_result": "50%"})
    queue = WorkflowQueue(corpus)
    scope = [first[0], second[0]]
    action = Action(paper_ids=scope)
    results = {}
    for template in ("comparison", "stress_test"):
        run = queue.create(Definition(template=template, paper_ids=scope, objective="Climate calibration improved"))
        queue.action(run["id"], "start", action)
        assert queue.run_one() and queue.run_one()
        done = queue.inspect(run["id"], scope)
        assert done["status"] == "completed", done
        results[template] = done["steps"][1]["result"]
    matrix = results["comparison"]["matrix"]
    assert {p["filename"] for p in matrix["papers"]} == {"Trial One.pdf", "Trial Two.pdf"}
    assert results["stress_test"]["artifacts"][0]["kind"] == "stress_test"
    comparison = compare(corpus, scope, [first[1], second[1]])
    checkpoints = queue.create(definition("contradiction", scope, input_id=str(comparison["id"])))
    queue.action(checkpoints["id"], "start", action)
    assert queue.run_one() and queue.run_one()
    saved = queue.inspect(checkpoints["id"], scope)
    assert saved["steps"][0]["result"]["artifacts"] == [{"kind": "comparison", "id": str(comparison["id"])}]

    calculated = calculate(corpus, Calculation(
        paper_ids=scope, operation="percentage_points", claim_ids=(first[1], second[1]),
        operands=[{"source_id": first[2], "original": "40%", "unit": "%"},
                  {"source_id": second[2], "original": "50%", "unit": "%"}],
    ))
    artifact = calculated["id"]
    run = queue.create(definition("numerical", scope, input_id=artifact))
    queue.action(run["id"], "start", action)
    with corpus.connect() as db:
        signal(db, "claim", first[1], "claim_revised")
    assert not queue.run_one()
    changed = queue.inspect(run["id"], scope)
    assert changed["status"] == "failed"
    assert changed["reason"] == "stale_or_missing_input"
    with pytest.raises(WorkflowConflict, match="fresh analysis"):
        queue.create(definition("numerical", scope, input_id=artifact))


def test_pause_cancel_restart_and_step_budget_preserve_checkpoints(corpus):
    queue = WorkflowQueue(corpus)
    action = Action(paper_ids=[FIRST])
    blocked = queue.create(definition(limits={"max_steps": 1}))
    assert queue.action(blocked["id"], "start", action)["status"] == "blocked_budget"
    run = queue.create(definition())
    identity = run["id"]
    queue.action(identity, "start", action)
    assert queue.run_one()
    in_flight = queue._claim()
    assert in_flight["operation"] == "assess_reporting"
    assert queue.action(identity, "pause", action)["status"] == "paused"
    reopened = WorkflowQueue(corpus)
    reopened.recover()
    interrupted = reopened.inspect(identity, [FIRST])
    assert interrupted["status"] == "paused"
    assert [step["state"] for step in interrupted["steps"]] == ["completed", "pending"]
    reopened.action(identity, "resume", action)
    assert reopened.run_one()
    recovered = reopened.inspect(identity, [FIRST])
    assert recovered["status"] == "completed"
    assert recovered["steps"][0]["result"] == interrupted["steps"][0]["result"]
    assert [step["attempts"] for step in recovered["steps"]] == [1, 2]
    cancelled = queue.create(definition())
    queue.action(cancelled["id"], "start", action)
    queue.run_one()
    view = queue.action(cancelled["id"], "cancel", action)
    assert [step["state"] for step in view["steps"]] == ["completed", "cancelled"]
    assert not queue.run_one()


def test_external_mock_approval_payload_and_durable_usage_record(corpus):
    calls = []

    def transport(_, payload):
        calls.append(payload)
        return envelope({"queries": ["carbon spectroscopy"]})

    limits = {"max_requests": 1, "max_input_tokens": 2500, "max_output_tokens": 192, "max_microusd": 4000}
    config = definition("explore", refine_with_api=True, limits=limits)
    queue = WorkflowQueue(corpus)
    action = Action(paper_ids=[FIRST])
    unavailable = queue.create(config)
    assert queue.action(unavailable["id"], "start", action)["status"] == "blocked_configuration"
    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=transport),
                    base_url="http://localhost") as client:
        request = client.post("/api/workflows", json=config.model_dump()).json()
        endpoint = f"/api/workflows/{request['id']}"
        assert client.post(endpoint + "/start", json={"paper_ids": [FIRST]}).json()["status"] == "awaiting_approval"
        assert client.post(endpoint + "/approve", json={"paper_ids": [FIRST]}).status_code == 409
        assert not calls
        assert client.post(endpoint + "/approve", json={"paper_ids": [FIRST], "confirmed": True}).status_code == 200
        done = terminal(client, request)
        assert done["status"] == "completed", done
        assert len(calls) == 1 and json.loads(calls[0]["input"]) == {"question": config.objective}
        assert calls[0]["tools"] == [] and calls[0]["store"] is False
        assert done["approvals"][0]["model"] == SETTINGS.model
        assert done["usage"][0]["output_tokens"] == envelope({})["usage"]["output_tokens"]
        assert done["usage"][0]["charged_microusd"] <= done["usage"][0]["reserved_microusd"]
        assert done["steps"][2]["result"]["sources"]
        assert SETTINGS.key not in json.dumps(done)

    queue.provider = ResearchProvider(corpus, SETTINGS, transport)
    low = queue.create(definition("explore", refine_with_api=True, limits=limits | {"max_input_tokens": 64}))
    queue.action(low["id"], "start", action)
    queue.action(low["id"], "approve", Action(paper_ids=[FIRST], confirmed=True))
    queue.run_one()
    queue.run_one()
    blocked = queue.inspect(low["id"], [FIRST])
    assert blocked["status"] == "blocked_budget" and blocked["usage"] == []
    assert len(calls) == 1


def test_concurrent_reservation_is_atomic_and_interrupted_call_is_not_replayed(corpus):
    queue = WorkflowQueue(corpus)
    queue.provider = ResearchProvider(corpus, SETTINGS)
    args = Action(paper_ids=[FIRST], confirmed=True)
    run = queue.create(definition("explore", refine_with_api=True, limits={
        "max_requests": 1, "max_input_tokens": 2500, "max_output_tokens": 192, "max_microusd": 4000,
    }))
    identity = run["id"]
    queue.action(identity, "start", args)
    queue.action(identity, "approve", args)
    assert queue.run_one()
    step = queue._claim()
    assert step["operation"] == "refine_query"
    gate = Barrier(2)

    def reserve():
        independent = ResearchProvider(corpus, SETTINGS)
        meter = ProviderMeter(identity, step["seq"], independent)
        gate.wait(timeout=2)
        try:
            independent._reserve(200, WorkflowBudget(200, 1), SETTINGS.model, 100, 100, meter)
        except ProviderBudgetExceeded:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as threads:
        assert sorted(threads.map(lambda _: reserve(), range(2))) == [False, True]
    queue.recover()
    done = queue.inspect(identity, [FIRST])
    assert done["status"] == "partially_completed" and done["reason"] == "interrupted_provider_request"
    assert done["steps"][0]["state"] == "completed"
    assert len(done["usage"]) == 1 and done["usage"][0]["charged_microusd"] is None
    assert not queue.run_one()
    with corpus.connect() as db:
        assert db.execute("SELECT count(*) FROM provider_usage").fetchone()[0] == 1


def test_provider_failure_and_deadline_preserve_prior_local_results(corpus):
    def transport(_, payload):
        raise ProviderFailure("Sensitive provider error")

    queue = WorkflowQueue(corpus)
    queue.provider = ResearchProvider(corpus, SETTINGS, transport)
    args = Action(paper_ids=[FIRST], confirmed=True)
    run = queue.create(definition("explore", refine_with_api=True, limits={
        "max_requests": 1, "max_input_tokens": 2500, "max_output_tokens": 192, "max_microusd": 4000,
    }))
    identity = run["id"]
    queue.action(identity, "start", args)
    queue.action(identity, "approve", args)
    queue.run_one()
    queue.run_one()
    view = queue.inspect(identity, [FIRST])
    assert view["status"] == "partially_completed"
    assert view["steps"][0]["result"]["sources"]
    assert "Sensitive provider error" not in json.dumps(view)
    assert len(view["usage"]) == 1

    run = queue.create(definition())
    queue.action(run["id"], "start", args)
    with corpus.connect() as db:
        db.execute("UPDATE research_workflows SET deadline=? WHERE id=?", (time() - 1, run["id"]))
    assert not queue.run_one()
    assert queue.inspect(run["id"], [FIRST])["reason"] == "deadline_exceeded"
