"""Checks the dataset in `data/` against the real rules."""

from collections import Counter
from datetime import timedelta

import pytest

from claims.data import TEAM_ID, ClaimStore, load_dataset
from claims.data.documents import create_documents, read_documents
from claims.data.replay import build_dataset
from claims.data.scenarios import START, parse_moment, read_claims, read_expected_emails, read_new_emails
from claims.knowledge.checklist import check_documents
from claims.knowledge.verify import check_document, set_by_person
from claims.models import ActionKind, ClaimStatus, Decision, Stage, TimelineKind, Verification
from claims.rules import appeal_filing_due, appealed_on_time, assess, load_config, response_received

CONFIG = load_config()
STATUS_ORDER = list(ClaimStatus)


@pytest.fixture(scope="module")
def dataset():
    return build_dataset()


@pytest.fixture(scope="module")
def claims(dataset):
    return {claim.claim_id: claim for claim in dataset.claims}


@pytest.fixture(scope="module")
def cases():
    """Each new email with its expected answer, by case name."""
    new = {email.email_id: email for email in build_dataset().new_emails}
    return {expected.case: (new[expected.email_id], expected) for expected in read_expected_emails()}



# Size and repeatability


def test_the_mix_of_claims(dataset):
    assert Counter(claim.stage.number for claim in dataset.claims) == {
        "1": 3, "2": 3, "3": 4, "4": 8, "5": 4, "6": 4, "7": 3, "8": 3, "9a": 3, "9b": 3, "10": 2,
    }
    handlers = Counter(claim.handler_id for claim in dataset.claims if claim.handler_id)
    assert len(handlers) == 5
    assert handlers.most_common(1)[0][0] == "carla"
    assert {claim.team_id for claim in dataset.claims} == {TEAM_ID}


def test_two_loads_are_identical(tmp_path, dataset):
    path = tmp_path / "claims.db"
    load_dataset(path)
    store = ClaimStore(path)
    first = [store.get_claim(claim.claim_id) for claim in dataset.claims]
    store.append_event(first[0].timeline[0].evolve(key="changed"), first[0].claim.evolve(stage=Stage.SUBMITTED))
    load_dataset(path)  # while the first store is still open, as the Reset button does
    assert [store.get_claim(claim.claim_id) for claim in dataset.claims] == first
    assert store.get_simulation().now == START
    assert store.get_simulation().limits == {}
    store.close()


def test_document_files_match_the_claims():
    """If this fails after an edit, run `python -m claims.data documents`."""
    created = create_documents(read_claims(), read_new_emails())
    assert sorted(created, key=lambda d: d.document_id) == read_documents()


def test_ids_are_unique(dataset):
    for ids in (
        [d.document_id for d in dataset.documents],
        [e.email_id for e in (*dataset.emails, *dataset.new_emails)],
        [e.key for e in dataset.events],
    ):
        assert len(ids) == len(set(ids))


# Agreement with the rules


@pytest.mark.parametrize("spec", read_claims(), ids=lambda spec: f"{spec.id}-{spec.expect}")
def test_the_stale_engine_gives_the_intended_status(spec, claims):
    result = assess(claims[spec.claim_id], START, CONFIG)
    assert result.status == spec.expect, result.reasons


def test_past_alerts_are_already_recorded(dataset):
    """The first daily run should act only on what happened since the last one."""
    recorded = {event.key for event in dataset.events}
    last_run = parse_moment("12-08 09:00")
    for claim in dataset.claims:
        for action in assess(claim, last_run, CONFIG).actions:
            if claim.clock_started_at < last_run:
                assert action.key in recorded


def test_system_verifications_agree_with_the_document_check(dataset, claims):
    for document in dataset.documents:
        if document.verification_set_by and not set_by_person(document):
            assert check_document(claims[document.claim_id], document, 0.90) == document


def test_every_rejection_and_handler_verification_has_a_handler(dataset, claims):
    for document in dataset.documents:
        if set_by_person(document):
            assert document.verification_set_by == claims[document.claim_id].handler_id
        if document.verification is Verification.REJECTED:
            assert set_by_person(document) and document.verification_reason


def test_documents_stay_pending_for_every_reason(dataset):
    reasons = " | ".join(d.verification_reason or "" for d in dataset.documents)
    for reason in (
        "below 0.90", "claim_id does not match", "vin does not match", "loss_date does not match",
        "shop_contact is missing", "signature is missing", "expiry_date is before the loss", "a handler must look",
    ):
        assert reason in reasons


def test_attachments_exist(dataset):
    known = {document.document_id for document in dataset.documents}
    attached = [i for email in (*dataset.emails, *dataset.new_emails) for i in email.document_ids]
    assert sorted(attached) == sorted(known)


# Planted cases


def test_every_new_email_has_one_expected_answer(dataset, claims):
    expected = read_expected_emails()
    assert [e.email_id for e in expected] == [e.email_id for e in dataset.new_emails]
    for answer in expected:
        assert (answer.claim_id is None) == (answer.stage is None) == (answer.next_actor is None)
        assert answer.claim_id is None or answer.claim_id in claims


def test_new_emails_do_not_reveal_the_answer(dataset):
    assert all(email.claim_id is None and not email.is_automated for email in dataset.new_emails)


def test_new_emails_name_their_claim_except_one(cases):
    for case, (email, expected) in cases.items():
        assert ("CLM-" in email.subject + email.body) == (case != "missing_claim_id")
        assert expected.claim_id is None or expected.claim_id in email.subject


@pytest.mark.parametrize(("case", "days", "on_time"), [("appeal_day_59", 59, True), ("appeal_day_61", 61, False)])
def test_appeals_arrive_on_the_right_day(cases, claims, case, days, on_time):
    email, expected = cases[case]
    claim = claims[expected.claim_id]
    assert claim.stage is Stage.APPEAL_FILING and claim.decision is Decision.DENIED
    assert 60 + (email.sent_at.date() - appeal_filing_due(claim, CONFIG)).days == days
    assert appealed_on_time(claim.evolve(appeal_filed_at=email.sent_at), CONFIG) is on_time


def test_any_update_does_not_rescue_a_neglected_claim(cases, claims):
    email, expected = cases["any_update_on_neglected_claim"]
    claim = claims[expected.claim_id]
    assert assess(claim, START, CONFIG).status is ClaimStatus.ESCALATED
    assert response_received(claim, "claimant", email.sent_at, is_automated=False) == claim


def test_the_out_of_office_reply_answers_a_follow_up(cases, claims):
    email, expected = cases["out_of_office"]
    claim = claims[expected.claim_id]
    assert (claim.waiting_on, claim.unanswered_follow_ups) == ("claimant", 1)
    assert timedelta() < email.sent_at - claim.clock_started_at < timedelta(minutes=5)


def test_one_claimant_never_replied(dataset, claims):
    [silent] = [claim for claim in claims.values() if claim.unanswered_follow_ups == 3]
    kinds = [a.kind for a in assess(silent, START, CONFIG).actions]
    assert kinds == [ActionKind.ALERT_HANDLER]
    received = [e for e in dataset.events if e.claim_id == silent.claim_id and e.kind is TimelineKind.EMAIL_RECEIVED]
    assert len(received) == 1  # only the email that opened the claim


def test_what_do_you_still_need_covers_every_document_status(cases, dataset, claims):
    claim = claims[cases["what_do_you_still_need"][1].claim_id]
    documents = [
        {"type": d.type, "verification": d.verification}
        for d in dataset.documents
        if d.claim_id == claim.claim_id
    ]
    assert check_documents(claim.circumstances, documents) == {
        "verified": ["claim_form", "other_driver_details"],
        "pending": ["drivers_license"],
        "rejected": ["repair_estimate"],
        "missing": ["damage_photos", "police_report"],
    }


def test_conflicting_estimates(cases, dataset):
    claim_id = cases["conflicting_documents"][1].claim_id
    totals = [d.fields["total"].value for d in dataset.documents if d.claim_id == claim_id and d.type == "repair_estimate"]
    assert totals == [3180, 7940.15]


# What the dashboard demo needs


def test_three_claims_go_from_on_track_to_escalated_within_two_weeks(dataset):
    journeys = 0
    for claim in dataset.claims:
        seen = []
        for hours in range(0, 14 * 24 + 1, 3):
            status = assess(claim, START + timedelta(hours=hours), CONFIG).status
            if not seen or seen[-1] != status:
                seen.append(status)
        journeys += seen == STATUS_ORDER
    assert journeys >= 3


def test_an_appeal_passes_both_warnings_within_two_weeks(claims):
    claim = claims["CLM-2026-00004"]

    def warnings(moment):
        return [a.key.rsplit(":", 1)[1] for a in assess(claim, parse_moment(moment), CONFIG).actions if "warning" in a.key]

    assert warnings("12-09 09:00") == []
    assert warnings("12-14 09:00") == ["warning-14"]
    assert warnings("12-23 09:00") == ["warning-5"]


def test_response_times_cover_answered_and_waiting_emails(tmp_path):
    load_dataset(tmp_path / "claims.db")
    store = ClaimStore(tmp_path / "claims.db")
    times = store.list_response_times(TEAM_ID)
    store.close()
    assert {row.handler_id for row in times if row.answered_at} == {"daniel", "carla", "tom", "aisha", "luke"}
    assert any(row.answered_at is None for row in times)


def test_every_unanswered_email_is_an_open_question(tmp_path, dataset):
    load_dataset(tmp_path / "claims.db")
    store = ClaimStore(tmp_path / "claims.db")
    unanswered = {e.email_id for e in store.list_response_times(TEAM_ID) if e.answered_at is None}
    store.close()
    assert len(unanswered) == 6
    assert {item.source_id for item in dataset.open_items} == unanswered
