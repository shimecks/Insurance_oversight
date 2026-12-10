from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from claims.knowledge.checklist import VERIFICATIONS, load_requirements
from claims.models import Circumstance, Claim, Contact, Document, Stage, Verification, WaitingOn

NOW = datetime(2026, 12, 9, 15, tzinfo=UTC)


def make_claim(**changes):
    defaults = {
        "claim_id": "CLM-2026-00041",
        "team_id": "team-1",
        "policyholder_name": "Sam Lee",
        "stage_entered_at": NOW,
        "clock_started_at": NOW,
    }
    return Claim(**(defaults | changes))


def test_a_claim_survives_json():
    claim = make_claim(
        circumstances={"collision", "financed"},
        contacts=[Contact(name="Sam Lee", email="sam@example.com", party="claimant", verified=True)],
        recommended_amount="4820.50",
        loss_date="2026-11-01",
    )
    assert Claim.model_validate_json(claim.model_dump_json()) == claim


def test_the_document_example_in_the_plan_is_valid():
    document = Document.model_validate(
        {
            "document_id": "DOC-00192",
            "claim_id": "CLM-2026-00041",
            "type": "repair_estimate",
            "source_file": "estimate_00041.pdf",
            "received_at": "2026-11-18T14:05:00Z",
            "verification": "verified",
            "fields": {"total": {"value": 4820.50, "confidence": 0.97}},
            "text": "...",
        }
    )
    assert document.fields["total"].value == 4820.50


def test_evolve_validates_its_changes():
    claim = make_claim()
    assert claim.evolve(stage="coverage").stage is Stage.COVERAGE
    assert claim.stage is Stage.SUBMITTED
    with pytest.raises(ValidationError):
        claim.evolve(stage="nonsense")
    with pytest.raises(ValidationError):
        claim.evolve(stagee="coverage")


def test_claims_are_frozen():
    with pytest.raises(ValidationError):
        make_claim().waiting_on = WaitingOn.CLAIMANT


def test_times_need_a_time_zone():
    with pytest.raises(ValidationError):
        make_claim(clock_started_at=datetime(2026, 12, 9))


@pytest.mark.parametrize("claim_id", ["CLM-41", "clm-2026-00041", "CLM-2026-00041 "])
def test_bad_claim_ids_are_rejected(claim_id):
    with pytest.raises(ValidationError):
        make_claim(claim_id=claim_id)


def test_stage_numbers_match_the_plan():
    assert [s.number for s in Stage] == ["1", "2", "3", "4", "5", "6", "7", "8", "9a", "9b", "10"]
    assert all(s.label for s in Stage)


def test_values_match_policy_knowledge():
    assert {c.value for c in Circumstance} == set(load_requirements()["circumstances"])
    assert {v.value for v in Verification} == VERIFICATIONS
