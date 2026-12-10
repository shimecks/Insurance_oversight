from itertools import product

import pytest
from rules_helpers import at

from claims.models import MoveProposal, MoveRoute, Stage, WaitingOn
from claims.rules import MoveNotAllowed, close_claim, move_claim, review_move

NOW = at("2026-03-04 09:00")
LETTER = {"decision": "denied", "decision_letter_sent_at": at("2026-01-05 12:00")}  # last day to appeal: March 6

# Every move in the plan, with the facts that make it valid.
VALID_MOVES = [
    ("submitted", "acknowledged", {"policy_number": "P-1", "loss_date": "2026-03-01"}),
    ("acknowledged", "coverage", {"handler_id": "handler-1", "acknowledged_at": NOW}),
    ("coverage", "documents", {"policy_active_on_loss_date": True, "coverage_confirmed": True}),
    ("coverage", "decision", {"policy_active_on_loss_date": False}),
    ("coverage", "decision", {"coverage_confirmed": False}),
    ("documents", "investigation", {}),
    ("investigation", "damage", {"liability_finding": "Other driver at fault"}),
    ("investigation", "documents", {}),
    ("damage", "evaluation", {}),
    ("damage", "documents", {}),
    ("evaluation", "decision", {"recommended_amount": 0}),
    ("evaluation", "documents", {}),
    ("decision", "final", {"decision": "approved", "decision_confirmed_by": "handler-1"}),
    ("decision", "appeal_filing", {"decision": "denied", "decision_confirmed_by": "handler-1"}),
    ("decision", "appeal_filing", {"decision": "partially_approved", "decision_confirmed_by": "handler-1"}),
    ("appeal_filing", "appeal_resolution", {**LETTER, "appeal_filed_at": at("2026-03-03 09:00")}),
    ("appeal_filing", "final", {"decision": "denied", "decision_letter_sent_at": at("2025-12-01 12:00")}),
    ("appeal_resolution", "final", {"appeal_outcome": "upheld"}),
]
CONFIRMED_STAGES = {Stage.DECISION, Stage.APPEAL_FILING, Stage.APPEAL_RESOLUTION, Stage.FINAL}


def propose(to, confidence=0.95):
    return MoveProposal(to_stage=to, evidence="Test", confidence=confidence)


@pytest.fixture
def documents(make_document):
    return [make_document(kind) for kind in ("claim_form", "drivers_license", "repair_estimate")]


@pytest.mark.parametrize(("start", "to", "facts"), VALID_MOVES)
def test_valid_moves(config, make_claim, documents, start, to, facts):
    review = review_move(make_claim(stage=start, **facts), propose(to), documents, NOW, config)
    assert review.problems == ()
    expected = MoveRoute.HANDLER_CONFIRMS if Stage(to) in CONFIRMED_STAGES else MoveRoute.AUTOMATIC
    assert review.route is expected


def test_every_other_move_is_refused(config, make_claim, documents):
    valid = {(start, to) for start, to, _ in VALID_MOVES}
    for start, to in product(Stage, Stage):
        if (start, to) not in valid:
            review = review_move(make_claim(stage=start), propose(to), documents, NOW, config)
            assert review.route is MoveRoute.HUMAN_REVIEW, (start, to)
            assert "can't move" in review.problems[0], (start, to)


@pytest.mark.parametrize(
    ("start", "to", "facts"),
    [
        (start, to, {k: v for k, v in facts.items() if k != removed})
        for start, to, facts in VALID_MOVES
        for removed in facts
        if start != "appeal_filing"
    ],
)
def test_each_exit_need_blocks_the_move(config, make_claim, documents, start, to, facts):
    claim = make_claim(stage=start, **facts)
    assert review_move(claim, propose(to), documents, NOW, config).problems
    with pytest.raises(MoveNotAllowed):
        move_claim(claim, propose(to), documents, NOW, config, confirmed_by="handler-1")


def test_a_policy_that_was_not_active_blocks_the_move(config, make_claim):
    claim = make_claim(stage="coverage", policy_active_on_loss_date=False, coverage_confirmed=True)
    assert review_move(claim, propose("documents"), [], NOW, config).problems


def test_required_documents_must_be_received_and_not_rejected(config, make_claim, make_document):
    claim = make_claim(stage="documents")
    documents = [make_document("claim_form", "rejected")]
    review = review_move(claim, propose("investigation"), documents, NOW, config)
    assert review.problems == (
        "Required document is missing: drivers_license",
        "Required document is rejected: claim_form",
    )


def test_documents_still_being_checked_keep_a_claim_in_stage_4(config, make_claim, make_document):
    documents = [make_document("claim_form"), make_document("drivers_license", "pending")]
    review = review_move(make_claim(stage="documents"), propose("investigation"), documents, NOW, config)
    assert review.problems == ("Required document is still being checked: drivers_license",)


@pytest.mark.parametrize("facts", [{}, {"policy_active_on_loss_date": True, "coverage_confirmed": True}])
def test_only_a_claim_with_no_coverage_skips_to_a_decision(config, make_claim, facts):
    claim = make_claim(stage="coverage", **facts)
    assert review_move(claim, propose("decision"), [], NOW, config).problems


@pytest.mark.parametrize("facts", [{"policy_active_on_loss_date": False}, {"coverage_confirmed": False}])
def test_a_claim_with_no_coverage_can_only_be_denied(config, make_claim, facts):
    claim = make_claim(stage="coverage", **facts)
    with pytest.raises(MoveNotAllowed, match="must confirm"):
        move_claim(claim, propose("decision", 1.0), [], NOW, config)
    claim = move_claim(claim, propose("decision"), [], NOW, config, confirmed_by="handler-1")

    for decision, to in [("approved", "final"), ("partially_approved", "appeal_filing")]:
        decided = claim.evolve(decision=decision, decision_confirmed_by="handler-1")
        assert review_move(decided, propose(to), [], NOW, config).problems == (
            "A claim with no coverage can only be denied",
        )
    denied = claim.evolve(decision="denied", decision_confirmed_by="handler-1")
    assert not review_move(denied, propose("appeal_filing"), [], NOW, config).problems


@pytest.mark.parametrize(("kind", "verification", "ok"), [
    ("appraisal", "verified", True),
    ("repair_estimate", "pending", True),
    ("repair_estimate", "rejected", False),
    ("claim_form", "verified", False),
])
def test_damage_assessment_needs_an_estimate_or_appraisal(config, make_claim, make_document, kind, verification, ok):
    documents = [make_document(kind, verification)]
    review = review_move(make_claim(stage="damage"), propose("evaluation"), documents, NOW, config)
    assert (not review.problems) is ok


def test_documents_from_another_claim_are_an_error(config, make_claim, make_document):
    documents = [make_document("appraisal", claim_id="CLM-2026-00099")]
    with pytest.raises(ValueError, match="don't belong"):
        review_move(make_claim(stage="damage"), propose("evaluation"), documents, NOW, config)


@pytest.mark.parametrize(("decision", "wrong"), [
    ("approved", "appeal_filing"),
    ("denied", "final"),
    ("partially_approved", "final"),
])
def test_the_decision_sets_the_next_stage(config, make_claim, decision, wrong):
    claim = make_claim(stage="decision", decision=decision, decision_confirmed_by="handler-1")
    assert review_move(claim, propose(wrong), [], NOW, config).problems


# Appeals on day 59, 60 and 61


@pytest.mark.parametrize(("filed", "on_time"), [
    ("2026-03-05 09:00", True),
    ("2026-03-06 23:59", True),
    ("2026-03-07 00:00", False),
])
def test_only_an_appeal_within_60_days_moves_to_9b(config, make_claim, filed, on_time):
    claim = make_claim(stage="appeal_filing", appeal_filed_at=at(filed), **LETTER)
    now = at("2026-03-10 09:00")  # processed after the window closed either way
    assert (not review_move(claim, propose("appeal_resolution"), [], now, config).problems) is on_time
    assert (not review_move(claim, propose("final"), [], now, config).problems) is not on_time


def test_an_open_window_cannot_be_closed_early(config, make_claim):
    claim = make_claim(stage="appeal_filing", **LETTER)
    assert review_move(claim, propose("final"), [], at("2026-03-06 23:59"), config).problems
    assert not review_move(claim, propose("final"), [], at("2026-03-07 00:00"), config).problems


def test_a_window_that_never_started_cannot_expire(config, make_claim):
    claim = make_claim(stage="appeal_filing", decision="denied")
    assert review_move(claim, propose("final"), [], at("2026-12-01 09:00"), config).problems


# Confidence and confirmation


@pytest.mark.parametrize(("confidence", "route"), [(0.85, MoveRoute.AUTOMATIC), (0.84, MoveRoute.HUMAN_REVIEW)])
def test_automatic_moves_need_high_confidence(config, make_claim, confidence, route):
    claim = make_claim(stage="investigation", liability_finding="Shared")
    assert review_move(claim, propose("damage", confidence), [], NOW, config).route is route


def test_a_move_into_a_decision_needs_a_person(config, make_claim):
    claim = make_claim(stage="evaluation", recommended_amount=100)
    with pytest.raises(MoveNotAllowed, match="must confirm"):
        move_claim(claim, propose("decision", 1.0), [], NOW, config)
    assert move_claim(claim, propose("decision"), [], NOW, config, confirmed_by="handler-1").stage is Stage.DECISION


def test_moving_restarts_the_clock(config, make_claim):
    claim = make_claim(stage="investigation", waiting_on="third_party", unanswered_follow_ups=2)
    moved = move_claim(claim, propose("documents"), [], NOW, config, waiting_on=WaitingOn.CLAIMANT)
    assert moved.stage_entered_at == moved.clock_started_at == NOW
    assert moved.waiting_on is WaitingOn.CLAIMANT
    assert moved.unanswered_follow_ups == 0


def test_a_claim_closes_only_after_the_final_letter(config, make_claim):
    with pytest.raises(MoveNotAllowed):
        close_claim(make_claim(stage="final"), NOW)
    with pytest.raises(MoveNotAllowed):
        close_claim(make_claim(stage="evaluation", final_letter_sent_at=NOW), NOW)
    closed = close_claim(make_claim(stage="final", final_letter_sent_at=NOW), NOW)
    assert closed.closed_at == NOW
    with pytest.raises(MoveNotAllowed):
        close_claim(closed, NOW)
