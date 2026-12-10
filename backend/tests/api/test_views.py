from datetime import UTC, date, datetime, timedelta

from claims.api.views import claim_card, claim_detail, document_lines
from claims.models import (
    Assessment,
    Circumstance,
    Claim,
    ClaimStatus,
    Contact,
    Deadline,
    DeadlineKind,
    Document,
    Role,
    Stage,
    TimelineEvent,
    TimelineKind,
    User,
    Verification,
    WaitingOn,
)

NOW = datetime(2026, 12, 9, 15, tzinfo=UTC)
CLAIM_ID = "CLM-2026-00001"
USERS = {"u1": User(user_id="u1", team_id="t1", name="Priya Shah", email="p@example.com", role=Role.HANDLER)}


def make_claim(**changes) -> Claim:
    defaults = {
        "claim_id": CLAIM_ID,
        "team_id": "t1",
        "policyholder_name": "Sam Lee",
        "handler_id": "u1",
        "stage": Stage.DOCUMENTS,
        "stage_entered_at": NOW,
        "clock_started_at": NOW,
        "circumstances": {Circumstance.WEATHER},
    }
    return Claim(**{**defaults, **changes})


def make_assessment(**changes) -> Assessment:
    defaults = {
        "claim_id": CLAIM_ID,
        "checked_at": NOW,
        "status": ClaimStatus.STALE,
        "reasons": ("No contact for 6 business days.",),
    }
    return Assessment(**{**defaults, **changes})


def make_document(kind: str, verification: Verification, days: int = 0, reason: str | None = None) -> Document:
    return Document(
        document_id=f"{kind}-{days}",
        claim_id=CLAIM_ID,
        type=kind,
        source_file="x.pdf",
        received_at=NOW + timedelta(days=days),
        verification=verification,
        verification_reason=reason,
    )


def test_card_takes_status_from_the_assessment():
    card = claim_card(make_claim(), make_assessment(limit_business_days=5, business_days_used=6), USERS)
    assert (card.status, card.handler_name, card.stage.number) == ("stale", "Priya Shah", "4")
    assert (card.business_days_used, card.limit_business_days) == (6, 5)


def test_appeal_filing_card_has_a_deadline_and_no_clock():
    deadline = Deadline(kind=DeadlineKind.APPEAL_FILING, due_on=date(2027, 1, 5), days_left=27)
    card = claim_card(make_claim(stage=Stage.APPEAL_FILING), make_assessment(deadlines=(deadline,)), USERS)
    assert card.stage.number == "9a"
    assert card.limit_business_days is None
    assert card.deadlines == [deadline]


def test_unassigned_claim_has_no_handler_name():
    assert claim_card(make_claim(handler_id=None), make_assessment(), USERS).handler_name is None


def test_documents_list_required_first_then_extras():
    received = [
        make_document("appraisal", Verification.PENDING),
        make_document("claim_form", Verification.VERIFIED),
        make_document("damage_photos", Verification.REJECTED, reason="Too dark to read"),
    ]
    lines = document_lines(make_claim(), received)
    assert [(d.type, d.status, d.required) for d in lines] == [
        ("claim_form", "verified", True),
        ("drivers_license", "missing", True),
        ("damage_photos", "rejected", True),
        ("repair_estimate", "missing", True),
        ("appraisal", "pending", False),
    ]
    assert lines[2].reason == "Too dark to read"


def test_rejected_copy_does_not_hide_a_verified_one():
    received = [
        make_document("claim_form", Verification.VERIFIED),
        make_document("claim_form", Verification.REJECTED, days=1, reason="Blurry"),
    ]
    line = document_lines(make_claim(), received)[0]
    assert (line.status, line.reason) == ("verified", None)


def test_detail_shows_newest_event_first_and_names_people():
    contact = Contact(name="Sam Lee", email="sam@example.com", party=WaitingOn.CLAIMANT)
    events = [
        TimelineEvent(
            key=key,
            claim_id=CLAIM_ID,
            occurred_at=NOW + timedelta(hours=hours),
            kind=TimelineKind.NOTE,
            actor=actor,
            summary="",
        )
        for key, hours, actor in [("a", 0, "sam@example.com"), ("b", 1, "u1"), ("c", 2, "agent")]
    ]
    detail = claim_detail(make_claim(contacts=(contact,)), make_assessment(), USERS, [], events, None)
    assert [(e.key, e.actor) for e in detail.timeline] == [("c", "agent"), ("b", "Priya Shah"), ("a", "Sam Lee")]
