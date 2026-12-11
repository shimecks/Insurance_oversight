"""Runs the API on the real demo dataset. Covers step 3's goal: advance time, see claims go stale and escalate."""

import pytest
from fastapi.testclient import TestClient

from claims.agent.activity import ActivityUnavailable, ClaimActivity
from claims.api.app import app, get_path, open_store
from claims.data import load_dataset


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "claims.db"
    app.dependency_overrides[get_path] = lambda: path
    yield path
    app.dependency_overrides.clear()
    open_store(path).close()
    open_store.cache_clear()


@pytest.fixture
def api(path):
    load_dataset(path)
    return TestClient(app)


def statuses(api) -> dict[str, str]:
    return {claim["claim_id"]: claim["status"] for claim in api.get("/claims").json()["claims"]}


def test_claims_go_stale_and_escalate_as_time_advances(api):
    before = statuses(api)
    update = api.post("/simulator/advance", json={"days": 14}).json()
    after = statuses(api)

    path = {}
    for change in update["changes"]:
        path.setdefault(change["claim_id"], []).append(change["status"])
    full_journeys = [claim_id for claim_id, steps in path.items() if steps == ["due_soon", "stale", "escalated"]]
    assert len(full_journeys) >= 3
    for claim_id in full_journeys:
        assert (before[claim_id], after[claim_id]) == ("on_track", "escalated")
        timeline = api.get(f"/claims/{claim_id}").json()["timeline"]
        alerts = [event["summary"] for event in timeline if event["kind"] == "alert"]
        assert any(alert.startswith("Manager alerted") for alert in alerts)  # the handler may have heard first


def test_reset_restores_claims_time_and_limits(api):
    claims, state = api.get("/claims").json(), api.get("/simulator").json()
    limits = state["limits"]
    changed = {**limits, "stage_limits_business_days": {**limits["stage_limits_business_days"], "damage": 1}}
    assert api.put("/simulator/limits", json=changed).json()["limits"] == changed
    api.post("/simulator/advance", json={"days": 7})

    assert api.post("/simulator/reset").json() == state
    assert api.get("/claims").json() == claims


def test_handler_counts_add_up_to_the_pipeline(api):
    claims = [claim for claim in api.get("/claims").json()["claims"] if claim["handler_id"]]
    handlers = api.get("/handlers").json()
    assert len(handlers) == 5
    assert sum(handler["open_claims"] for handler in handlers) == len(claims)
    for handler in handlers:
        assert sum(handler["by_status"].values()) == handler["open_claims"]


def test_every_claim_page_loads(api):
    for claim_id in statuses(api):
        assert api.get(f"/claims/{claim_id}").status_code == 200


def test_unknown_claim_is_not_found(api):
    assert api.get("/claims/CLM-2026-99999").status_code == 404


@pytest.mark.parametrize("days", [0, -1, 91])
def test_clock_moves_forward_at_most_90_days(api, days):
    assert api.post("/simulator/advance", json={"days": days}).status_code == 422


def test_limits_must_cover_every_stage_and_be_positive(api):
    assert api.put(
        "/simulator/limits", json={"stage_limits_business_days": {"damage": 1}, "manager_alert_business_days": 2}
    ).status_code == 422
    limits = api.get("/simulator").json()["limits"]
    assert api.put("/simulator/limits", json={**limits, "manager_alert_business_days": 0}).status_code == 422


def test_injected_email_waits_in_the_inbox_at_the_simulated_time(api):
    api.post("/simulator/advance", json={"days": 1})
    before = api.get("/inbox").json()
    email = {"from_address": "sam@example.com", "subject": "CLM-2026-00012", "body": "Any news?"}
    added = api.post("/inbox", json=email)
    assert added.status_code == 201
    assert added.json() == added.json() | email
    assert added.json()["sent_at"] == api.get("/simulator").json()["now"]
    assert api.get("/inbox").json() == [added.json(), *before]


@pytest.mark.parametrize("change", [{"from_address": "nobody"}, {"body": ""}])
def test_bad_email_is_refused(api, change):
    email = {"from_address": "sam@example.com", "subject": "Hello", "body": "Any news?"} | change
    assert api.post("/inbox", json=email).status_code == 422


def test_activity_is_returned_or_reported_unavailable(api, monkeypatch):
    path = "/claims/CLM-2026-00012/activity"
    empty = ClaimActivity(claim_id="CLM-2026-00012", runs=(), cost_usd=0)
    monkeypatch.setattr("claims.api.app.get_activity", lambda _claim_id: empty)
    assert api.get(path).json() == {"claim_id": "CLM-2026-00012", "runs": [], "cost_usd": 0}
    assert api.get("/claims/CLM-2026-99999/activity").status_code == 404

    def unavailable(_claim_id):
        raise ActivityUnavailable("Langfuse could not be read")

    monkeypatch.setattr("claims.api.app.get_activity", unavailable)
    assert api.get(path).status_code == 503


def test_empty_database_says_to_load_the_data(path):
    response = TestClient(app).get("/claims")
    assert response.status_code == 503
    assert "Load the demo dataset" in response.json()["detail"]
