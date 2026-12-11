"""The mailbox, approvals and swarm routes on the demo dataset, with scripted LLM answers."""

from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from claims.api.app import app, get_path, get_swarm, open_store
from claims.data import TEAM_ID
from claims.swarm.service import Swarm


@pytest.fixture
def llm(context):
    return context.llm


@pytest.fixture
def api(context, policies, tmp_path):
    path = tmp_path / "claims.db"
    swarm = Swarm(open_store(path), TEAM_ID, tmp_path / "runs.db", llm=lambda: context.llm, policies=lambda: policies)
    app.dependency_overrides |= {get_path: lambda: path, get_swarm: lambda: swarm}
    yield TestClient(app)
    app.dependency_overrides.clear()
    swarm.close()
    open_store(path).close()
    open_store.cache_clear()


def write(api, claim_id, body, subject=""):
    """Send a message as the claimant and wait for the agent."""
    response = api.post(f"/mailbox/{claim_id}", json={"subject": subject, "body": body})
    assert response.status_code == 202, response.text
    give_up_at = monotonic() + 20
    while (found := api.get(f"/mailbox/{claim_id}").json())["agent"] == "working":
        assert monotonic() < give_up_at
        sleep(0.02)
    return found


def decide(api, draft, user_id, **decision):
    return api.post(f"/drafts/{draft['draft_id']}/decision", json={"user_id": user_id, "approved": True} | decision)


def test_a_routine_question_is_answered_in_the_conversation(api, llm):
    llm.readings["What do you need?"] = {"asks_what_is_needed": True, "next_actor": "claimant"}
    found = write(api, "CLM-2026-00024", "What do you need?")
    question, answer = found["messages"][-2:]
    assert (question["body"], question["direction"], question["processed"]) == ("What do you need?", "inbound", True)
    assert question["reading"]["next_actor"] == "claimant"
    assert answer["sent_automatically"] and "We still need these documents" in answer["body"]
    assert found["pending"] == []
    assert any(e["claim_id"] == "CLM-2026-00024" and e["body"] == answer["body"] for e in api.get("/sent").json())


def test_a_second_message_at_the_same_simulated_time_stays_in_order(api, llm):
    for body in ("First?", "Second?"):
        llm.readings[body] = {"asks_what_is_needed": True}
        found = write(api, "CLM-2026-00024", body)
    assert [m["direction"] for m in found["messages"][-4:]] == ["inbound", "outbound", "inbound", "outbound"]
    assert [m["body"] for m in found["messages"][-4::2]] == ["First?", "Second?"]


def test_a_reply_waits_for_the_handler_then_arrives(api, llm):
    llm.readings["Any update?"] = {"other_questions": ["Is there any update?"]}
    found = write(api, "CLM-2026-00013", "Any update?")
    [waiting] = found["pending"]
    assert waiting["draft"]["body"] not in [m["body"] for m in found["messages"]]
    handler = found["handler"]["user_id"]
    assert [d["draft"]["draft_id"] for d in api.get("/queue", params={"user_id": handler}).json()["drafts"]] == [
        waiting["draft"]["draft_id"]
    ]

    refused = decide(api, waiting["draft"], "tom")
    assert refused.status_code == 409 and "Only the claim's handler" in refused.json()["detail"]
    assert decide(api, waiting["draft"], handler, body="My edited answer").json()["status"] == "sent"
    found = api.get("/mailbox/CLM-2026-00013").json()
    assert found["pending"] == []
    assert (found["messages"][-1]["body"], found["messages"][-1]["sent_automatically"]) == ("My edited answer", False)
    assert decide(api, waiting["draft"], handler).status_code == 409


def test_an_appeal_needs_both_approvals(api, llm):
    llm.readings["I appeal."] = {"appeals_decision": True, "sensitive_topics": ["coverage"]}
    llm.reply = {"type": "appeal", "body": "We received your appeal."}
    found = write(api, "CLM-2026-00008", "I appeal.")
    [draft] = [p["draft"] for p in found["pending"]]
    assert decide(api, draft, "margaret").status_code == 409
    assert decide(api, draft, found["handler"]["user_id"]).json()["status"] == "awaiting_manager"
    assert len(api.get("/queue", params={"user_id": "margaret"}).json()["drafts"]) == 1
    assert decide(api, draft, "margaret").json()["status"] == "sent"


def test_a_failed_message_is_retried_without_a_second_copy(api, llm):
    llm.failures = 3  # the step's three attempts
    found = write(api, "CLM-2026-00013", "Any news?")
    assert (found["agent"], found["agent_error"]) == ("failed", "TimeoutError")
    assert api.post("/mailbox/CLM-2026-00013/retry").status_code == 202
    while (found := api.get("/mailbox/CLM-2026-00013").json())["agent"] == "working":
        sleep(0.02)
    assert found["agent"] == "idle"
    assert [m["processed"] for m in found["messages"] if m["body"] == "Any news?"] == [True]


def test_a_message_always_reaches_its_own_claim(api):
    found = write(api, "CLM-2026-00013", "It's like CLM-2026-00014", subject="Hello")
    assert found["messages"][-1]["subject"].startswith("[CLM-2026-00013]") or found["pending"]
    assert found["messages"][-1]["processed"]


def test_mailbox_lists_open_claims_and_refuses_unknown_ones(api):
    entries = api.get("/mailbox").json()
    assert len(entries) == 39
    assert next(e for e in entries if e["claim_id"] == "CLM-2026-00012")["unread_by_agent"] == 2
    assert api.get("/mailbox/CLM-2026-99999").status_code == 404
    assert api.post("/mailbox/CLM-2026-00013", json={"body": ""}).status_code == 422


def test_a_person_files_an_unmatched_email(api):
    api.post("/swarm/run", json={"max_concurrency": 5})
    while api.get("/swarm").json()["current"]["running"]:
        sleep(0.02)
    [email] = api.get("/unmatched").json()
    assert api.post(f"/unmatched/{email['email_id']}/file", json={"claim_id": "CLM-2026-99999"}).status_code == 404
    assert api.post(f"/unmatched/{email['email_id']}/file", json={"claim_id": "CLM-2026-00020"}).status_code == 204
    while api.get("/mailbox/CLM-2026-00020").json()["agent"] == "working":
        sleep(0.02)
    assert api.get("/unmatched").json() == []
    assert email["body"] in [m["body"] for m in api.get("/mailbox/CLM-2026-00020").json()["messages"]]


def test_swarm_progress_and_history(api):
    assert api.post("/swarm/run", json={"max_concurrency": 26}).status_code == 422
    assert api.post("/swarm/run", json={"max_concurrency": 25}).status_code == 202
    while (view := api.get("/swarm").json())["current"]["running"]:
        sleep(0.02)
    assert view["waiting_emails"] == 0
    assert all(job["started_after"] is not None and job["seconds"] is not None for job in view["current"]["jobs"])
    assert [(run["max_concurrency"], run["claims"]) for run in view["history"]] == [(25, 14)]
    assert api.post("/swarm/run", json={"max_concurrency": 5}).status_code == 409


def test_a_run_on_a_few_claims(api):
    assert api.get("/swarm").json()["waiting_claims"] == 14
    assert api.post("/swarm/run", json={"max_concurrency": 5, "max_claims": 0}).status_code == 422
    assert api.post("/swarm/run", json={"max_concurrency": 5, "max_claims": 3}).status_code == 202
    while (view := api.get("/swarm").json())["current"]["running"]:
        sleep(0.02)
    assert (len(view["current"]["jobs"]), view["waiting_claims"]) == (3, 11)


def test_advancing_the_clock_sends_follow_ups_unless_the_team_turned_them_off(api):
    assert api.post("/simulator/advance", json={"days": 1}).json()["follow_ups_sent"] > 0
    assert api.post("/simulator/reset").status_code == 200
    assert api.put("/team/auto-send", json={"enabled": False}).json()["auto_send_enabled"] is False
    assert api.post("/simulator/advance", json={"days": 1}).json()["follow_ups_sent"] == 0


def test_moves_and_documents_are_decided_by_the_handler(api):
    document = api.get("/queue", params={"user_id": "luke"}).json()["documents"][0]["document"]
    url = f"/claims/{document['claim_id']}/documents/{document['document_id']}"
    assert api.post(url, json={"user_id": "luke", "verified": False}).status_code == 409  # no reason
    assert api.post(url, json={"user_id": "luke", "verified": True}).json()["verification"] == "verified"
    move = {"user_id": "luke", "proposal_key": "none", "approved": True}
    assert api.post(f"/claims/{document['claim_id']}/move", json=move).status_code == 409
    assert api.get("/queue", params={"user_id": "nobody"}).status_code == 404
