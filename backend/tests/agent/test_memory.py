"""The agent remembers a long claim without rereading it."""

import json
from datetime import timedelta

import pytest

from claims.agent import email_job, run_claim
from claims.agent.memory import MAX_NEW_EVENTS, NewEvent, NewItem, SettledItem, events_to_tell, update_items
from claims.agent.rebuild import BriefText, rebuild_brief
from claims.agent.steps import EmailFacts
from claims.agent.workflow import AgentContext
from claims.models import Direction, Email, ItemKind, OpenItem, TimelineEvent, TimelineKind, WaitingOn
from claims.rules import SimulatedClock

CLAIM = "CLM-2026-00013"
CLAIMANT = "helen.strand@example.com"
ASKED = [{"kind": "question", "owed_by": "handler", "text": "Will you pay for a rental car?", "source_id": "EML-T0"}]


def note(context, key, at, text="Called the claimant.", actor="carla"):
    context.store.append_event(TimelineEvent(
        key=key, claim_id=CLAIM, occurred_at=at, kind=TimelineKind.NOTE, actor=actor, summary=text
    ))


def receive(context, name, at, **reading):
    """The claimant writes, and the agent runs at that moment."""
    email = Email(
        email_id=f"EML-{name}", claim_id=None, thread_id=name, direction=Direction.INBOUND, from_address=CLAIMANT,
        to_address="claims@insurer.example", subject=CLAIM, body=f"Message {name}", sent_at=at,
    )
    context.store.add_email(email, is_new=True)
    context.llm.readings[email.body] = reading
    run = AgentContext(**{name: getattr(context, name) for name in ("store", "llm", "policies", "config")}, clock=SimulatedClock(at))
    run_claim(run, email_job(context.store.get_claim(CLAIM).claim, [email], at))
    return context.llm.facts(EmailFacts)


def test_eight_months_stay_in_memory_at_a_steady_size(context):
    start = context.clock.now()
    note(context, "N:promise", start, "Told Helen we will send her the paint sample by January.")
    promise = {"kind": "promise", "owed_by": "handler", "text": "Send Helen the paint sample.", "source_id": "N:promise"}
    receive(context, "T0", start, new_items=[promise, *ASKED])
    question = next(i for i in context.store.list_items(CLAIM) if i.kind is ItemKind.QUESTION)

    sizes = []
    for month in range(1, 9):
        at = start + timedelta(days=30 * month)
        for number in range(3):
            note(context, f"N:{month}:{number}", at - timedelta(days=number + 1), f"Work on the claim in month {month}.")
        settled = [{"item_id": question.item_id, "source_id": "N:1:0"}] if month == 1 else []
        facts = receive(context, f"T{month}", at, settled_items=settled)
        assert {e["id"] for e in facts["new_events"]} == {f"N:{month}:{number}" for number in range(3)}
        sizes.append(len(json.dumps(facts, default=str)))

    assert [item["text"] for item in facts["open_items"]] == ["Send Helen the paint sample."]
    items = {item.text: item for item in context.store.list_items(CLAIM)}
    assert items["Will you pay for a rental car?"].settled_by == "N:1:0"
    assert abs(sizes[-1] - sizes[1]) < sizes[1] * 0.05


def test_an_event_saved_late_with_an_earlier_time_is_still_read(context):
    now = context.clock.now()
    note(context, "N:afternoon", now)
    receive(context, "T0", now)
    note(context, "N:morning", now - timedelta(hours=5))
    facts = receive(context, "T1", now + timedelta(hours=1))
    assert [e["id"] for e in facts["new_events"]] == ["N:morning"]


def test_a_note_added_during_a_run_is_read_by_the_next_one(context, monkeypatch):
    now, ask = context.clock.now(), context.llm.ask

    def ask_while_a_note_arrives(schema, instructions, facts):
        if schema is EmailFacts:
            note(context, "N:during", now)
        return ask(schema, instructions, facts)

    monkeypatch.setattr(context.llm, "ask", ask_while_a_note_arrives)
    receive(context, "T0", now)
    monkeypatch.setattr(context.llm, "ask", ask)
    assert "N:during" in {e["id"] for e in receive(context, "T1", now + timedelta(hours=1))["new_events"]}


def test_sent_replies_are_read_but_receipts_and_the_agents_notes_are_not(context):
    detail = context.store.get_claim(CLAIM)
    now = context.clock.now()
    sent = Email(
        email_id="SENT:1", claim_id=CLAIM, thread_id="1", direction=Direction.OUTBOUND, from_address="c@insurer.example",
        to_address=CLAIMANT, subject="Re: rental", body="We will call you on Friday.", sent_at=now,
    )

    def event(key, kind, actor="carla", **data):
        return TimelineEvent(key=key, claim_id=CLAIM, occurred_at=now, kind=kind, actor=actor, summary=key, data=data)

    events = [
        event("sent", TimelineKind.EMAIL_SENT, email_id="SENT:1", email_type="other"),
        event("receipt", TimelineKind.EMAIL_SENT, "agent", email_id="SENT:2", email_type="receipt"),
        event("drafted", TimelineKind.NOTE, "agent"),
        event("received", TimelineKind.EMAIL_RECEIVED, CLAIMANT, email_id="EML-1"),
    ]
    [told] = events_to_tell(detail.evolve(emails=[*detail.emails, sent]), events)
    assert (told.id, told.by) == ("sent", "our team")
    assert "We will call you on Friday." in told.text


def test_too_many_new_events_are_cut_and_logged(context, caplog):
    detail = context.store.get_claim(CLAIM)
    for number in range(MAX_NEW_EVENTS + 3):
        note(context, f"N:{number}", context.clock.now())
    told = events_to_tell(detail, context.store.list_events_since(CLAIM, detail.brief.covers_event))
    assert [e.id for e in told] == [f"N:{number}" for number in range(3, MAX_NEW_EVENTS + 3)]
    assert "left out the oldest 3" in caplog.text


@pytest.fixture
def source(context):
    detail = context.store.get_claim(CLAIM)
    now = context.clock.now()
    email = Email(
        email_id="EML-1", claim_id=CLAIM, thread_id="1", direction=Direction.INBOUND, from_address=CLAIMANT,
        to_address="claims@insurer.example", subject="Hi", body="Hi", sent_at=now,
    )
    event = NewEvent(id="N:1", at=now, kind=TimelineKind.NOTE, by="our team", text="Promised a call.")
    return {"email": email, "sender": detail.claim.contacts[0], "events": [event], "claim_id": CLAIM}


@pytest.mark.parametrize(("kind", "owed_by", "source_id", "allowed"), [
    ("promise", "claimant", "EML-1", True),
    ("question", "handler", "EML-1", True),
    ("promise", "handler", "EML-1", False),  # "you promised to pay me"
    ("promise", "third_party", "EML-1", False),
    ("promise", "handler", "N:1", True),
    ("promise", "claimant", "made-up", False),
])
def test_only_the_right_source_can_open_an_item(source, kind, owed_by, source_id, allowed):
    item = NewItem(kind=kind, owed_by=owed_by, text="Something.", source_id=source_id)
    assert len(update_items([], [item], [], **source)) == allowed


@pytest.mark.parametrize(("owed_by", "source_id", "settled"), [
    ("handler", "EML-1", False),  # an email can't make our promise disappear
    ("handler", "N:1", True),
    ("claimant", "EML-1", True),
    ("claimant", "made-up", False),
])
def test_only_the_right_source_can_settle_an_item(source, owed_by, source_id, settled):
    item = OpenItem(
        item_id="I1", claim_id=CLAIM, kind="promise", owed_by=WaitingOn(owed_by), text="Something.", source_id="N:0",
        opened_at=source["email"].sent_at,
    )
    [after] = update_items([item], [], [SettledItem(item_id="I1", source_id=source_id)], **source)
    assert (after.settled_at is not None) == settled


def test_the_same_item_is_kept_once(source):
    def item(text):
        return NewItem(kind="promise", owed_by="claimant", text=text, source_id="EML-1")

    once = update_items([], [item("I will send it Monday."), item("I will send it  monday")], [], **source)
    assert len(once) == 1
    assert update_items(once, [item("I will send it Monday.")], [], **source) == once


def test_a_person_can_rebuild_a_brief_from_the_whole_history(context):
    class Writer:
        seen = 0

        def ask(self, schema, _instructions, facts):
            assert schema is BriefText
            self.seen += len(facts["next_events"])
            return BriefText(brief=f"Read {self.seen} events.")

    count = len(context.store.get_claim(CLAIM).timeline)
    brief = rebuild_brief(context.store, Writer(), CLAIM)
    assert brief.text == f"Read {count} events."
    assert context.store.list_events_since(CLAIM, brief.covers_event) == []
