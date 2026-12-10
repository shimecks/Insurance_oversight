from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from claims.data import ClaimStore, Dataset, Simulation
from claims.models import Claim, ClaimBrief, Document, Email, EmailDraft, OpenItem, Stage, Team, TimelineEvent, User

NOW = datetime(2026, 12, 9, 15, tzinfo=UTC)
CLAIM = "CLM-2026-00041"
HOUR = timedelta(hours=1)


def claim(claim_id=CLAIM, **changes):
    defaults = {
        "team_id": "team-1", "policyholder_name": "Sam Lee", "handler_id": "ana", "stage_entered_at": NOW,
        "clock_started_at": NOW, "recommended_amount": "4820.50", "circumstances": ["collision"],
    }
    return Claim(claim_id=claim_id, **(defaults | changes))


def email(email_id, sent_at=NOW, **changes):
    defaults = {
        "claim_id": CLAIM, "thread_id": "t1", "direction": "inbound", "from_address": "sam@example.com",
        "to_address": "claims@example.com", "subject": CLAIM, "body": "Any update?",
    }
    return Email(email_id=email_id, sent_at=sent_at, **(defaults | changes))


def event(key, occurred_at=NOW, **changes):
    defaults = {"claim_id": CLAIM, "kind": "note", "actor": "ana", "summary": key}
    return TimelineEvent(key=key, occurred_at=occurred_at, **(defaults | changes))


def draft(draft_id, created_at=NOW, **changes):
    defaults = {
        "claim_id": CLAIM, "type": "other", "to_address": "sam@example.com", "subject": CLAIM, "body": "Hello",
        "route": "handler", "status": "awaiting_handler",
    }
    return EmailDraft(draft_id=draft_id, created_at=created_at, **(defaults | changes))


def document(document_id, received_at=NOW, **changes):
    defaults = {"claim_id": CLAIM, "type": "claim_form", "source_file": "form.pdf", "verification": "pending"}
    return Document(document_id=document_id, received_at=received_at, **(defaults | changes))


def dataset(**changes):
    people = [("ana", "handler"), ("ben", "handler"), ("max", "manager")]
    defaults = {
        "teams": [Team(team_id="team-1", name="Auto", manager_id="max")],
        "users": [
            User(user_id=name, team_id="team-1", name=name, email=f"{name}@example.com", role=role)
            for name, role in people
        ],
        "claims": [claim()],
        "simulation": Simulation(now=NOW),
    }
    return Dataset(**(defaults | changes))


@pytest.fixture
def store(tmp_path):
    store = ClaimStore(tmp_path / "claims.db")
    store.replace_all(dataset())
    yield store
    store.close()


def test_claims_are_listed_with_their_handler_for_one_team(store):
    unassigned = claim("CLM-2026-00042", handler_id=None)
    other_team = claim("CLM-2026-00043", team_id="team-2")
    store.replace_all(dataset(claims=[claim(), unassigned, other_team]))
    listed = store.list_claims("team-1")
    assert [row.claim for row in listed] == [claim(), unassigned]
    assert [row.handler and row.handler.user_id for row in listed] == ["ana", None]


def test_people_are_listed_by_team_and_role(store):
    assert store.get_team("team-1").manager_id == "max"
    assert store.get_team("team-2") is None
    assert [user.user_id for user in store.list_users("team-1")] == ["ana", "ben", "max"]
    assert [user.user_id for user in store.list_handlers("team-1")] == ["ana", "ben"]


def test_a_claim_opens_with_everything_oldest_first(store):
    # 11:00 at UTC-5 is later than 15:00 UTC, although its clock time looks earlier.
    later = datetime(2026, 12, 9, 11, tzinfo=timezone(timedelta(hours=-5)))
    brief = ClaimBrief(claim_id=CLAIM, text="Waiting for photos.", updated_at=NOW)
    store.replace_all(dataset(
        briefs=[brief],
        documents=[document("D2", later), document("D1")],
        emails=[email("E2", later), email("E1")],
        events=[event("late", later), event("first"), event("second")],
    ))
    detail = store.get_claim(CLAIM)
    assert detail.claim == claim()
    assert detail.handler.user_id == "ana"
    assert detail.brief == brief
    assert [d.document_id for d in detail.documents] == ["D1", "D2"]
    assert [e.email_id for e in detail.emails] == ["E1", "E2"]
    assert [e.key for e in detail.timeline] == ["first", "second", "late"]


def test_an_unknown_claim_is_none(store):
    assert store.get_claim("CLM-2026-99999") is None


def test_a_repeated_event_changes_nothing(store):
    assert store.append_event(event("move-1"), claim(stage=Stage.ACKNOWLEDGED)) is True
    assert store.append_event(event("move-1"), claim(stage=Stage.COVERAGE)) is False
    detail = store.get_claim(CLAIM)
    assert detail.claim.stage == Stage.ACKNOWLEDGED
    assert len(detail.timeline) == 1


def test_drafts_are_saved_updated_and_listed_oldest_first(store):
    other = "CLM-2026-00043"
    store.replace_all(dataset(claims=[claim(), claim(other, team_id="team-2")]))
    for item in (draft("R2", NOW + HOUR), draft("R1"), draft("R3", claim_id=other)):
        store.save_draft(item)
    store.save_draft(draft("R1", status="sent"))
    assert store.get_draft("R1").status == "sent"
    assert store.get_draft("R9") is None
    assert [d.draft_id for d in store.list_drafts(claim_id=CLAIM)] == ["R1", "R2"]
    assert [d.draft_id for d in store.list_drafts(team_id="team-2")] == ["R3"]
    assert len(store.list_drafts()) == 3


def test_a_retry_cannot_create_a_second_draft(store):
    assert store.append_event(event("draft-1"), draft=draft("R1")) is True
    assert store.append_event(event("draft-1"), draft=draft("R2")) is False
    assert [d.draft_id for d in store.list_drafts()] == ["R1"]


def test_an_event_cannot_update_another_claim(store):
    with pytest.raises(ValueError, match="can't update"):
        store.append_event(event("move-1"), claim("CLM-2026-00042"))


def test_parallel_writers_record_an_event_once(store):
    with ThreadPoolExecutor(25) as pool:
        results = list(pool.map(lambda n: store.append_event(event(f"alert-{n % 5}")), range(100)))
    assert results.count(True) == 5


def test_new_emails_wait_until_processed(store):
    store.replace_all(dataset(emails=[email("E1")], new_emails=[email("E3", NOW + HOUR), email("E2", claim_id=None)]))
    assert [e.email_id for e in store.list_new_emails()] == ["E2", "E3"]
    store.mark_email_processed("E2", CLAIM)
    assert [e.email_id for e in store.get_claim(CLAIM).emails] == ["E1", "E2", "E3"]
    with pytest.raises(KeyError, match="Unknown"):
        store.mark_email_processed("E9")
    assert store.add_email(email("E4", NOW + 2 * HOUR), is_new=True) is True
    assert store.add_email(email("E4"), is_new=True) is False
    assert [e.email_id for e in store.list_new_emails()] == ["E3", "E4"]


def test_only_the_requested_new_emails_are_returned(store):
    store.replace_all(dataset(emails=[email("old")], new_emails=[email("E2", NOW + HOUR), email("E1"), email("E3")]))
    assert [e.email_id for e in store.get_new_emails(["E2", "E1", "old", "unknown"])] == ["E1", "E2"]
    assert store.get_new_emails([]) == []


def test_a_person_files_an_unmatched_email(store):
    unmatched = [email("E2", NOW + HOUR, claim_id=None), email("E1", claim_id=None)]
    store.replace_all(dataset(emails=[email("matched"), *unmatched], new_emails=[email("new", claim_id=None)]))
    assert [e.email_id for e in store.list_unmatched_emails()] == ["E1", "E2"]

    store.return_to_inbox("E1", CLAIM)
    assert [e.email_id for e in store.list_unmatched_emails()] == ["E2"]
    assert [e.claim_id for e in store.get_new_emails(["E1"])] == [CLAIM]


def test_an_email_is_filed_only_once_and_under_a_real_claim(store):
    store.replace_all(dataset(emails=[email("E1", claim_id=None)]))
    with pytest.raises(KeyError, match="Unknown email"):
        store.return_to_inbox("E9", CLAIM)
    with pytest.raises(KeyError, match="Unknown claim"):
        store.return_to_inbox("E1", "CLM-2026-99999")
    store.return_to_inbox("E1", CLAIM)
    with pytest.raises(ValueError, match="already has a claim"):
        store.return_to_inbox("E1", CLAIM)


def test_response_times_pair_each_email_with_the_first_human_answer(store):
    def answer(key, email_id, hours, actor="ana"):
        return event(key, NOW + hours * HOUR, actor=actor, kind="email_sent", data={"answers_email_id": email_id})

    store.replace_all(dataset(
        emails=[
            email("answered"), email("waiting"), email("agent-only"), email("receipt-then-person"),
            email("out-of-office", is_automated=True), email("sent", direction="outbound"),
        ],
        events=[
            answer("a1", "answered", 5), answer("a2", "answered", 3), answer("a3", "agent-only", 1, "agent"),
            answer("a4", "receipt-then-person", 1, "agent"), answer("a5", "receipt-then-person", 8),
            event("unrelated"),
        ],
    ))
    times = {r.email_id: r.answered_at for r in store.list_response_times("team-1")}
    assert times == {"answered": NOW + 3 * HOUR, "waiting": None, "receipt-then-person": NOW + 8 * HOUR}


def test_simulation_survives_a_restart(store, tmp_path):
    changed = Simulation(now=NOW + HOUR, limits={"documents": 4})
    store.save_simulation(changed)
    reopened = ClaimStore(tmp_path / "claims.db")
    assert reopened.get_simulation() == changed
    reopened.close()


def test_documents_and_briefs_are_updated_in_place(store):
    store.save_document(document("D1"))
    store.save_document(document("D1", verification="verified", verification_set_by="ana"))
    for text in ("old", "new"):
        store.save_brief(ClaimBrief(claim_id=CLAIM, text=text, updated_at=NOW))
    detail = store.get_claim(CLAIM)
    assert [d.verification for d in detail.documents] == ["verified"]
    assert detail.brief.text == "new"


def test_replacing_everything_clears_the_old_data(store):
    store.append_event(event("old"))
    store.save_simulation(Simulation(now=NOW + HOUR))
    store.replace_all(dataset())
    assert store.get_claim(CLAIM).timeline == ()
    assert store.get_simulation().now == NOW


def test_a_failed_replace_keeps_the_old_data(store):
    with pytest.raises(IntegrityError):
        store.replace_all(dataset(claims=[], events=[event("same"), event("same")]))
    assert store.get_claim(CLAIM).claim == claim()


def test_events_since_follow_the_order_they_were_saved(store):
    store.replace_all(dataset(events=[event("first", NOW), event("second", NOW - timedelta(days=1))]))
    assert [e.key for e in store.list_events_since(CLAIM, "first")] == ["second"]
    assert [e.key for e in store.list_events_since(CLAIM, None)] == ["first", "second"]
    with pytest.raises(KeyError):
        store.list_events_since(CLAIM, "unknown")


def test_items_of_another_claim_are_not_saved(store):
    item = OpenItem(
        item_id="I1", claim_id="CLM-2026-99999", kind="question", owed_by="handler", text="Any news?", source_id="E1",
        opened_at=NOW,
    )
    with pytest.raises(ValueError):
        store.save_brief(ClaimBrief(claim_id=CLAIM, text="Text", updated_at=NOW), [item])
    assert store.list_items(CLAIM) == []
