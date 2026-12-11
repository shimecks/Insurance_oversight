"""A handler asks the agent for an email on the claim page, then edits and sends it there."""

import pytest

from claims.agent.steps import Reply
from claims.data import ClaimStore, load_dataset
from tests.api.test_casework import Claim


@pytest.fixture
def claim(desk_api):
    """An open claim with a handler and a claimant, and no email waiting for anyone."""
    for card in desk_api.get("/claims").json()["claims"]:
        found = Claim(desk_api, card["claim_id"])
        detail = found.read()
        claimants = [c for c in detail["contacts"] if c["party"] == "claimant"]
        if card["handler_id"] and claimants and not detail["pending"]:
            found.to = claimants[0]["email"]
            return found
    raise AssertionError("The demo has no claim to write about")


def ask(claim, user_id=None, **request):
    body = {"user_id": user_id or claim.handler, "to_address": claim.to} | request
    return claim.api.post(f"/claims/{claim.id}/draft", json=body)


def requested(claim):
    """The drafts that people asked the agent for and nobody has sent."""
    return [w for w in claim.read()["pending"] if ":requested_draft:" in w["draft"]["draft_id"]]


def test_the_agent_searches_the_policies_and_drafts_the_email_on_the_claim(claim, llm):
    llm.reply = {"type": "other", "body": "Dear claimant, here is how towing is paid."}
    response = ask(claim, instruction="Explain how towing and storage are paid")
    assert response.status_code == 202, response.text

    [waiting] = requested(claim)
    draft = waiting["draft"]
    assert draft["status"] == "awaiting_handler" and draft["to_address"] == claim.to
    assert draft["body"] == "Dear claimant, here is how towing is paid."
    assert claim.id in draft["subject"]
    assert waiting["passages"] and all(p["source"] and p["section"] and p["text"] for p in waiting["passages"])

    asked = llm.facts(Reply)
    assert asked["request"] == "Explain how towing and storage are paid"
    assert asked["facts"]["passages"]  # it searched the policies first
    summaries = [event["summary"] for event in claim.read()["timeline"]]
    assert "Asked the agent to draft an email to" in " ".join(summaries)


def test_the_handler_edits_the_draft_and_sends_it_from_the_claim(claim):
    ask(claim)
    [waiting] = requested(claim)
    edits = {"subject": f"Your claim {claim.id}", "body": "Dear claimant, my own words."}
    response = claim.api.post(
        f"/drafts/{waiting['draft']['draft_id']}/decision", json={"user_id": claim.handler, "approved": True} | edits
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "sent"
    assert requested(claim) == []
    sent = [e for e in claim.read()["timeline"] if e["kind"] == "email_sent"]
    assert sent, "The email was not recorded as sent"


def test_with_no_instruction_it_explains_where_the_claim_stands(claim, llm):
    ask(claim)
    assert requested(claim)
    assert llm.facts(Reply)["request"] == ""


def test_asking_again_replaces_the_draft_nobody_sent(claim):
    ask(claim, instruction="First try")
    [first] = requested(claim)
    ask(claim, instruction="Second try")
    [second] = requested(claim)
    assert second["draft"]["draft_id"] != first["draft"]["draft_id"]


def test_only_the_claims_handler_can_ask_and_only_for_someone_on_the_claim(claim):
    other = next(
        h["user_id"] for h in claim.api.get("/team").json()["handlers"] if h["user_id"] != claim.handler
    )
    assert ask(claim, user_id=other).status_code == 409
    assert ask(claim, to_address="stranger@example.com").status_code == 409
    assert ask(claim, instruction="Say [something]").status_code == 409
    assert requested(claim) == []


def test_the_demo_team_starts_with_every_email_waiting_for_a_person(tmp_path):
    load_dataset(tmp_path / "claims.db")
    store = ClaimStore(tmp_path / "claims.db")
    try:
        assert store.get_team("team-1").auto_send_enabled is False
    finally:
        store.close()



def test_a_reply_to_a_claimants_question_shows_the_policy_passages_it_used(claim, llm):
    question = "Will you pay for my rental car?"
    llm.readings[question] = {"other_questions": [question]}
    claim.write(question)
    [waiting] = [w for w in claim.read()["pending"] if w["draft"]["reply_to_email_id"]]
    assert waiting["passages"] == [
        {key: p[key] for key in ("source", "section", "text", "score")} for p in llm.facts(Reply)["facts"]["passages"]
    ]
