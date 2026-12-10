"""What the agent remembers about a claim between runs: the brief, the open items, and what is new since the brief.

A run never rereads the claim's history. The LLM gets only the events recorded since the last one the brief covers.
"""

import logging
from collections.abc import Iterable, Sequence
from datetime import datetime
from hashlib import sha256
from typing import Any, Literal

from pydantic import BaseModel, Field

from claims.data import ClaimDetail
from claims.models import (
    Contact,
    Direction,
    Email,
    EmailType,
    ItemKind,
    Model,
    OpenItem,
    TimelineEvent,
    TimelineKind,
    WaitingOn,
)

log = logging.getLogger(__name__)
MAX_NEW_EVENTS = 20
MAX_EVENT_CHARACTERS = 600
MAX_OPEN_ITEMS = 20
TOLD = frozenset({
    TimelineKind.EMAIL_SENT, TimelineKind.DOCUMENT_RECEIVED, TimelineKind.STAGE_MOVED, TimelineKind.NOTE,
    TimelineKind.APPROVAL, TimelineKind.CLOSED,
})


class NewItem(BaseModel):
    kind: ItemKind = Field(
        description="promise: someone said they will do something. question: someone asked something that is not answered yet."
    )
    owed_by: WaitingOn = Field(description="Who must do it or answer it. handler means our team.")
    text: str = Field(description="One short sentence, with any date they gave.")
    source_id: str = Field(description="The `id` of the new email or new event it comes from, copied exactly.")


class SettledItem(BaseModel):
    item_id: str = Field(description="The `item_id` from `open_items`, copied exactly.")
    source_id: str = Field(description="The `id` of the new email or new event that settles it, copied exactly.")


class NewEvent(Model):
    """One event since the brief, as the LLM sees it."""

    id: str
    at: datetime
    kind: TimelineKind
    by: Literal["our team", "the agent", "someone outside"]
    text: str


def events_to_tell(detail: ClaimDetail, events: Sequence[TimelineEvent]) -> list[NewEvent]:
    """The events worth reading, oldest first. Emails received are left out, because a run already read each one."""
    people = {contact.email.casefold() for contact in detail.claim.contacts}
    bodies = {email.email_id: email.body for email in detail.emails if email.direction is Direction.OUTBOUND}
    told = [
        event for event in events
        if event.kind in TOLD
        and not (event.kind is TimelineKind.NOTE and event.actor == "agent")
        and event.data.get("email_type") != EmailType.RECEIPT
    ]
    if len(told) > MAX_NEW_EVENTS:
        log.warning("%s: left out the oldest %d new events", detail.claim.claim_id, len(told) - MAX_NEW_EVENTS)
        told = told[-MAX_NEW_EVENTS:]

    def tell(event: TimelineEvent) -> NewEvent:
        text = bodies.get(event.data.get("email_id"), "") if event.kind is TimelineKind.EMAIL_SENT else ""
        text = f"{event.summary}\n{text}".strip()
        if len(text) > MAX_EVENT_CHARACTERS:
            log.warning("%s: shortened the event %s", detail.claim.claim_id, event.key)
            text = text[:MAX_EVENT_CHARACTERS] + "…"
        outside = event.actor.casefold() in people
        by = "someone outside" if outside else "the agent" if event.actor in {"agent", "system"} else "our team"
        return NewEvent(id=event.key, at=event.occurred_at, kind=event.kind, by=by, text=text)

    return [tell(event) for event in told]


def item_facts(items: Iterable[OpenItem]) -> list[dict[str, Any]]:
    """Open items only, oldest first."""
    still_open = [item for item in items if item.settled_at is None]
    if len(still_open) > MAX_OPEN_ITEMS:
        log.warning("%s: left out %d open items", still_open[0].claim_id, len(still_open) - MAX_OPEN_ITEMS)
    return [
        item.model_dump(mode="json", include={"item_id", "kind", "owed_by", "text", "opened_at"})
        for item in still_open[:MAX_OPEN_ITEMS]
    ]


def update_items(
    items: Sequence[OpenItem],
    new: Iterable[NewItem],
    settled: Iterable[SettledItem],
    *,
    email: Email,
    sender: Contact | None,
    events: Iterable[NewEvent],
    claim_id: str,
) -> list[OpenItem]:
    """Apply what the LLM proposes, where the source allows it. Anything else is ignored.

    Only our own records can create or settle something we owe. Otherwise an email could invent a promise by us,
    or make a real one disappear.
    """
    ours = {event.id: event.at for event in events if event.by != "someone outside"}
    changed = {item.item_id: item for item in items}

    for proposal in settled:
        item = changed.get(proposal.item_id)
        if item is None or item.settled_at:
            continue
        if proposal.source_id in ours:
            at = ours[proposal.source_id]
        elif proposal.source_id == email.email_id and sender and item.owed_by is sender.party:
            at = email.sent_at
        else:
            log.info("%s: ignored settling %s", claim_id, proposal.item_id)
            continue
        changed[item.item_id] = item.evolve(settled_at=at, settled_by=proposal.source_id)

    known = {(item.owed_by, _plain(item.text)) for item in changed.values() if item.settled_at is None}
    for proposal in new:
        if proposal.source_id in ours:
            at = ours[proposal.source_id]
        elif proposal.source_id == email.email_id and sender and _sender_may_open(proposal, sender):
            at = email.sent_at
        else:
            log.info("%s: ignored a %s from %s", claim_id, proposal.kind, proposal.source_id)
            continue
        text = proposal.text.strip()[:MAX_EVENT_CHARACTERS]
        if not text or (proposal.owed_by, _plain(text)) in known:
            continue
        known.add((proposal.owed_by, _plain(text)))
        # From its content, so a run that starts over saves the same item.
        digest = sha256(f"{proposal.source_id}|{proposal.owed_by}|{_plain(text)}".encode()).hexdigest()[:10]
        item = OpenItem(
            item_id=f"{claim_id}:{digest}", claim_id=claim_id, kind=proposal.kind, owed_by=proposal.owed_by, text=text,
            source_id=proposal.source_id, opened_at=at,
        )
        changed.setdefault(item.item_id, item)
    return list(changed.values())


def _sender_may_open(item: NewItem, sender: Contact) -> bool:
    """They can promise something themselves, or ask us something."""
    return item.owed_by is (sender.party if item.kind is ItemKind.PROMISE else WaitingOn.HANDLER)


def _plain(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".!?")
