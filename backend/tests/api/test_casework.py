"""People taking claims through the stages, over the API."""

from time import monotonic, sleep

import pytest

MANAGER = "margaret"


class Claim:
    """One claim, as the dashboard uses it."""

    def __init__(self, api, claim_id):
        self.api, self.id = api, claim_id

    def read(self):
        """Once the agent has finished."""
        give_up_at = monotonic() + 20
        while (found := self.api.get(f"/claims/{self.id}").json())["agent"] == "working":
            assert monotonic() < give_up_at
            sleep(0.02)
        return found

    @property
    def stage(self):
        return self.read()["card"]["stage"]["key"]

    @property
    def step(self):
        return self.read()["step"]

    @property
    def handler(self):
        return self.read()["card"]["handler_id"]

    def act(self, action, user_id=None, **given):
        self.read()
        body = {"user_id": user_id or self.handler, "do": {"action": action} | given}
        return self.api.post(f"/claims/{self.id}/actions", json=body)

    def do(self, action, user_id=None, **given):
        response = self.act(action, user_id, **given)
        assert response.status_code == 200, response.text
        return response.json()

    def refused(self, action, user_id=None, **given):
        response = self.act(action, user_id, **given)
        assert response.status_code == 409, response.text
        return response.json()["detail"]

    def approve(self, **edits):
        """Give the one waiting email every approval it needs."""
        for _ in range(2):
            [waiting] = self.read()["pending"]
            draft = waiting["draft"]
            person = MANAGER if draft["status"] == "awaiting_manager" else self.handler
            body = {"user_id": person, "approved": True} | (edits if person != MANAGER else {})
            response = self.api.post(f"/drafts/{draft['draft_id']}/decision", json=body)
            assert response.status_code == 200, response.text
            if response.json()["status"] == "sent":
                return draft
        raise AssertionError("Still not sent")

    def write(self, body, documents=()):
        response = self.api.post(f"/mailbox/{self.id}", json={"body": body, "documents": list(documents)})
        assert response.status_code == 202, response.text
        return self.read()


@pytest.fixture
def claim(desk_api):
    return lambda number: Claim(desk_api, f"CLM-2026-{number:05}")


@pytest.fixture
def new_claim(desk_api, llm):
    email = desk_api.post("/mailbox", json={
        "from_address": "nina@example.com", "subject": "Accident", "body": "I hit a pole. My policy is PA-1. Nina Park",
    }).json()
    llm.new_claim = {
        "name": "Nina Park", "policy_number": "PA-1", "vin": "MADE-UP", "loss_date": "2026-12-08",
        "circumstances": ["collision"],
    }
    form = desk_api.post(f"/unmatched/{email['email_id']}/read").json()
    assert (form["policy_number"], form["vin"]) == ("PA-1", None)  # a value that isn't in the email is dropped
    opened = desk_api.post(f"/unmatched/{email['email_id']}/claim", json=form | {"user_id": "daniel"})
    assert opened.status_code == 201, opened.text
    assert desk_api.get("/unmatched").json() == []
    return Claim(desk_api, opened.json()["claim_id"])


def to_the_decision(claim, llm):
    """From a new claim to stage 8, checking each stage on the way."""
    assert claim.step["kind"] == "assign"
    claim.do("assign", MANAGER, handler_id=claim.step["suggested_handler_id"])
    assert claim.stage == "acknowledged"
    assert "Its number is" in claim.approve()["body"]
    assert (claim.stage, claim.step["kind"]) == ("coverage", "coverage")
    assert claim.step["suggestion"]["covered"] is True

    claim.do("coverage", policy_active=True, covered=True)
    found = claim.read()
    assert (found["card"]["stage"]["key"], found["card"]["waiting_on"]) == ("documents", "claimant")
    assert "We still need these documents" in claim.api.get(f"/mailbox/{claim.id}").json()["messages"][-1]["body"]

    missing = [d["type"] for d in found["documents"] if d["status"] == "missing"]
    llm.stage = {"to_stage": "investigation", "evidence": "All here.", "confidence": 0.99}
    claim.write("Here is everything.", missing)
    handler = claim.handler
    for document in claim.api.get("/queue", params={"user_id": handler}).json()["documents"]:
        if document["document"]["claim_id"] == claim.id:
            url = f"/claims/{claim.id}/documents/{document['document']['document_id']}"
            assert claim.api.post(url, json={"user_id": handler, "verified": True}).status_code == 200
            claim.read()
    llm.stage = {"to_stage": None, "evidence": "", "confidence": 1}
    assert (claim.stage, claim.step["suggestion"]["finding"]) == ("investigation", "Other driver at fault")
    claim.do("liability", finding="The driver hit a pole")
    assert (claim.stage, claim.step["kind"], claim.step["to_stage"]) == ("damage", "damage", "evaluation")
    claim.do("move", to_stage="evaluation")
    assert claim.step["suggestion"]["amount"] == 1500
    claim.do("amount", amount=1400)
    assert (claim.stage, claim.step["kind"]) == ("decision", "decision")


def test_an_approved_claim_goes_from_a_strangers_email_to_closed(new_claim, llm):
    to_the_decision(new_claim, llm)
    new_claim.do("decision", decision="approved", amount=1350)
    letter = new_claim.approve(body="We approved $1,350.")
    assert (letter["type"], letter["is_letter"]) == ("approval", True)
    assert "The letter doesn't give the approved amount, $1,350." in letter["handler_notes"]
    assert new_claim.stage == "final"
    assert new_claim.approve()["subject"].endswith("Final letter for your claim")
    found = new_claim.read()
    assert found["closed_at"] and found["step"] is None and found["pending"] == []


def test_a_denied_claim_can_win_its_appeal(new_claim, llm):
    to_the_decision(new_claim, llm)
    assert "Give the reason" in new_claim.refused("decision", decision="denied")
    new_claim.do("decision", decision="denied", reason="The pole damage is older than the policy.")
    assert new_claim.approve()["type"] == "denial"
    assert (new_claim.stage, new_claim.step["kind"]) == ("appeal_filing", "appeal_wait")

    llm.readings["I appeal."] = {"appeals_decision": True, "sensitive_topics": ["coverage"]}
    new_claim.write("I appeal.")
    assert (new_claim.step["kind"], new_claim.step["to_stage"]) == ("move", "appeal_resolution")
    new_claim.do("move", to_stage="appeal_resolution")
    new_claim.approve()  # the reply to the appeal

    assert "new amount" in new_claim.refused("appeal", outcome="overturned", reason="New photos.")
    new_claim.do("appeal", outcome="overturned", reason="New photos.", amount=1200)
    assert "already looking" in new_claim.refused("appeal", outcome="upheld", reason="No.")
    key = new_claim.step["recommendation"]["key"]
    assert "Only the manager" in new_claim.refused("appeal_decision", recommendation_key=key, approved=True)
    new_claim.do("appeal_decision", MANAGER, recommendation_key=key, approved=False, note="Check the photos again")
    assert (new_claim.step["kind"], new_claim.step["manager_note"]) == ("appeal", "Check the photos again")
    new_claim.do("appeal", outcome="overturned", reason="The photos are dated.", amount=1200)
    new_claim.do("appeal_decision", MANAGER, recommendation_key=new_claim.step["recommendation"]["key"], approved=True)

    assert new_claim.stage == "final"
    asked = next(facts for schema, facts in reversed(llm.asked) if schema.__name__ == "Letter")
    assert (asked["outcome"], asked["amount"], asked["reason"]) == ("approval", "$1,200", "The photos are dated.")
    assert new_claim.approve(body="You won. $1,200.")["route"] == "handler_then_manager"
    assert new_claim.read()["closed_at"]


def test_a_claim_with_no_coverage_can_only_be_denied(claim):
    found = claim(33)  # in coverage verification
    assert "why there is no coverage" in found.refused("coverage", policy_active=False, covered=True)
    found.do("coverage", policy_active=False, covered=True, reason="The policy ended in June.")
    assert found.stage == "decision"
    assert "can only be denied" in found.refused("decision", decision="approved", amount=100)
    found.do("decision", decision="denied", reason="The policy ended in June.")
    assert found.approve()["type"] == "denial"


def test_a_corrected_decision_replaces_the_letter(claim):
    found = claim(10)
    found.do("decision", decision="denied", reason="Older damage.")
    [old] = found.read()["pending"]
    found.do("decision", decision="partially_approved", reason="Only the door is covered.", amount=700)
    [new] = found.read()["pending"]
    assert (old["draft"]["type"], new["draft"]["type"]) == ("denial", "partial_approval")


def test_a_letter_can_be_written_again_after_it_was_rejected(desk_api, claim):
    found = claim(10)
    found.do("decision", decision="approved", amount=700)
    [waiting] = found.read()["pending"]
    url = f"/drafts/{waiting['draft']['draft_id']}/decision"
    assert desk_api.post(url, json={"user_id": found.handler, "approved": False}).json()["status"] == "rejected"
    assert (found.step["kind"], found.step["ready"], found.read()["pending"]) == ("letter", True, [])
    assert desk_api.post(f"/claims/{found.id}/agent").status_code == 202
    assert len(found.read()["pending"]) == 1


def test_an_older_claim_must_confirm_its_amount_before_the_final_letter(claim):
    found = claim(2)  # approved before the app kept the approved amount
    assert (found.step["kind"], found.step["needs"]) == ("letter_facts", ["approved_amount"])
    assert "everything the letter needs" in found.refused("letter_facts")
    found.do("letter_facts", amount=6240)
    found.approve(body="We will pay $6,240.")
    assert found.read()["closed_at"]


def test_only_the_right_person_may_act(claim):
    found = claim(33)
    assert "Only the claim's handler" in found.refused("coverage", "tom", policy_active=True, covered=True)
    assert "Only the claim's handler" in found.refused("note", MANAGER, text="Hello")
    assert "Only the manager" in found.refused("assign", handler_id="tom")
    assert "This claim is now in" in found.refused("liability", finding="Theirs")
    assert found.stage == "coverage"


def test_going_back_for_documents_asks_for_a_reason_and_sends_nothing_alone(desk_api, claim):
    found = claim(20)  # in investigation, with every document verified
    before = len(desk_api.get("/sent").json())
    assert "which documents" in found.refused("move", to_stage="documents")
    found.do("move", to_stage="documents", reason="We need photos of the other car.")
    assert found.stage == "documents"
    assert len(desk_api.get("/sent").json()) == before


def test_a_note_restarts_the_clock_and_reaches_the_agent(claim, llm):
    found = claim(21)  # escalated
    assert found.read()["card"]["status"] == "escalated"
    found.do("note", text="She will send the video", is_call=True, waiting_on="claimant")
    card = found.read()["card"]
    assert (card["business_days_used"], card["waiting_on"]) == (0, "claimant")
    found.write("Any update?")
    told = [facts for schema, facts in llm.asked if schema.__name__ == "EmailFacts"][-1]["new_events"]
    assert "Call: She will send the video" in [event["text"] for event in told]


def test_findings_are_not_told_to_the_agent_that_writes_replies(claim, llm):
    found = claim(20)
    found.do("liability", finding="SECRET FINDING")
    found.write("Any update?")
    asked = [facts for schema, facts in llm.asked if schema.__name__ in ("EmailFacts", "Reply")]
    assert asked and "SECRET FINDING" not in str(asked)


def test_the_handlers_own_email_follows_the_approval_rules(claim):
    early, late = claim(20), claim(8)
    address = early.read()["contacts"][0]["email"]
    assert "on the claim" in early.refused("email", to_address="x@example.com", body="Hi")
    assert "square brackets" in early.refused("email", to_address=address, body="Hi [Handler: add the date")
    assert early.do("email", to_address=address, body="Hello from me")["email"] == "sent"
    assert early.api.get(f"/mailbox/{early.id}").json()["messages"][-1]["body"] == "Hello from me"

    address = late.read()["contacts"][0]["email"]
    assert late.do("email", to_address=address, body="About your appeal")["email"] == "awaiting_manager"
    [waiting] = late.read()["pending"]
    url = f"/drafts/{waiting['draft']['draft_id']}/decision"
    back = late.api.post(url, json={"user_id": MANAGER, "approved": False, "note": "Softer, please"}).json()
    assert back["status"] == "awaiting_handler"
    late.approve(body="About your appeal, kindly")


def test_notes_reach_the_manager_but_never_the_email(claim, llm):
    found = claim(8)
    llm.readings["I appeal."] = {"appeals_decision": True, "sensitive_topics": ["coverage"]}
    llm.reply = {"type": "appeal", "body": "We have it. [Handler: check the photos]", "notes_for_handler": ["Call them"]}
    found.write("I appeal.")
    [waiting] = found.read()["pending"]
    draft = waiting["draft"]
    assert (draft["body"], draft["handler_notes"]) == ("We have it.", ["Call them", "check the photos"])
    url = f"/drafts/{draft['draft_id']}/decision"
    refused = found.api.post(url, json={"user_id": found.handler, "approved": True, "body": "We have it. [Handler: x"})
    assert refused.status_code == 409 and "square brackets" in refused.json()["detail"]
    assert found.api.post(url, json={"user_id": found.handler, "approved": True}).json()["status"] == "awaiting_manager"
    [waiting] = found.api.get("/queue", params={"user_id": MANAGER}).json()["drafts"]
    assert waiting["draft"]["handler_notes"] == ["Call them", "check the photos"]
    approved = found.api.post(url, json={"user_id": MANAGER, "approved": True})
    assert approved.json()["status"] == "sent"
    messages = found.api.get(f"/mailbox/{draft['claim_id']}").json()["messages"]
    [email] = [m for m in messages if m["body"].startswith("We have it.")]
    assert "Call them" not in str(email) and "check the photos" not in str(email)


def test_the_queue_lists_each_persons_steps(desk_api):
    steps = desk_api.get("/queue", params={"user_id": MANAGER}).json()["steps"]
    assert [(s["claim_id"][-2:], s["kind"]) for s in steps] == [("38", "assign"), ("39", "assign"), ("40", "assign")]
    mine = desk_api.get("/queue", params={"user_id": "carla"}).json()["steps"]
    assert mine and all(s["ready"] and s["owner_id"] == "carla" for s in mine)


def test_the_run_review_lists_every_claim_with_its_email(desk_api, llm):
    assert desk_api.get("/swarm/review").json() == []
    body = next(e["body"] for e in desk_api.get("/inbox").json() if e["email_id"] == "EML-90004")
    llm.readings[body] = {"asks_what_is_needed": True}
    desk_api.post("/swarm/run", json={"max_concurrency": 5})
    while desk_api.get("/swarm").json()["current"]["running"]:
        sleep(0.02)
    found = desk_api.get("/swarm/review").json()
    assert len(found) == 14 and all(item["received"] for item in found)
    item = next(i for i in found if any(e["email_id"] == "EML-90004" for e in i["received"]))
    assert "We still need these documents" in item["sent"][0]["body"] and item["pending"] == []


def test_a_draft_says_when_the_claim_has_moved_on(claim, llm):
    found = claim(20)
    llm.readings["Is there any update?"] = {"other_questions": ["Is there any update?"]}
    found.write("Is there any update?")
    [waiting] = found.read()["pending"]
    assert waiting["moved_since"] is False
    found.do("liability", finding="The other driver")
    [waiting] = found.read()["pending"]
    assert waiting["moved_since"] is True


def test_unknown_documents_and_known_claims_are_refused(desk_api):
    assert desk_api.post("/mailbox/CLM-2026-00024", json={"body": "Hi", "documents": ["passport"]}).status_code == 422
    new = {"from_address": "a@example.com", "subject": "CLM-2026-00024", "body": "Hi"}
    assert desk_api.post("/mailbox", json=new).status_code == 409


def test_the_agent_stops_when_there_is_nothing_to_ask_for(claim):
    found = claim(33)
    found.write("Here they are.", [d["type"] for d in found.read()["documents"] if d["status"] == "missing"])
    found.do("coverage", policy_active=True, covered=True)
    result = found.read()
    assert (result["card"]["stage"]["key"], result["agent"]) == ("documents", "idle")
