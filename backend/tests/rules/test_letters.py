import pytest
from rules_helpers import at

from claims.rules import final_outcome, letter_due, letter_needs

NOW = at("2026-03-04 09:00")
DENIED = {"decision": "denied", "decision_confirmed_by": "carla", "decision_reason": "Older damage."}
PARTLY = DENIED | {"decision": "partially_approved", "approved_amount": 900}


@pytest.mark.parametrize("stage, facts, expected", [
    ("decision", {}, None),
    ("decision", DENIED, "denial"),
    ("decision", PARTLY, "partial_approval"),
    ("decision", DENIED | {"decision_letter_sent_at": NOW}, None),
    ("appeal_filing", DENIED, None),
    ("final", DENIED, "denial"),
    ("final", DENIED | {"appeal_outcome": "upheld"}, "denial"),
    ("final", PARTLY | {"appeal_outcome": "upheld"}, "partial_approval"),
    ("final", DENIED | {"appeal_outcome": "overturned"}, "approval"),
    ("final", DENIED | {"final_letter_sent_at": NOW}, None),
])
def test_the_letter_a_claim_needs(make_claim, stage, facts, expected):
    assert letter_due(make_claim(stage=stage, **facts)) == expected


@pytest.mark.parametrize("facts, needs", [
    ({"decision": "approved"}, ("approved_amount",)),
    ({"decision": "approved", "recommended_amount": 900}, ("approved_amount",)),  # never used in its place
    ({"decision": "approved", "approved_amount": 900}, ()),
    ({"decision": "partially_approved"}, ("approved_amount", "decision_reason")),
    ({"decision": "denied"}, ("decision_reason",)),
    ({"decision": "denied", "appeal_outcome": "overturned"}, ("approved_amount",)),
])
def test_a_letter_waits_for_its_facts(make_claim, facts, needs):
    assert letter_needs(make_claim(stage="final", decision_confirmed_by="carla", **facts)) == needs


def test_a_successful_appeal_keeps_the_first_decision(make_claim):
    claim = make_claim(stage="final", **DENIED, appeal_outcome="overturned")
    assert (claim.decision, final_outcome(claim)) == ("denied", "approved")
