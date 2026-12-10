"""The demo mailbox: a claimant's side of a claim's email, and what the agent made of each message."""

from collections.abc import Iterable

from claims.agent.matching import find_claim_id
from claims.agent.workflow import PENDING_DRAFTS
from claims.api.schemas import Conversation, MailboxEntry, MailboxMessage, Person, Reading
from claims.api.views import stage_info
from claims.approvals.queues import draft_to_approve
from claims.data import ClaimDetail, ClaimStore
from claims.models import Contact, Direction, Email, EmailDraft, TimelineKind, WaitingOn
from claims.swarm.service import ClaimWork

PREVIEW_CHARACTERS = 140


def conversation(store: ClaimStore, claim_id: str, work: ClaimWork) -> Conversation | None:
    """None if the claim has no claimant."""
    detail = store.get_claim(claim_id)
    if (contact := _claimant(detail)) is None:
        return None
    return Conversation(
        claim_id=claim_id,
        contact=contact,
        stage=stage_info(detail.claim.stage),
        handler=Person(user_id=detail.handler.user_id, name=detail.handler.name) if detail.handler else None,
        agent=work.state,
        agent_error=work.error,
        messages=_messages(detail, contact, store.list_new_emails()),
        pending=[draft_to_approve(detail, draft) for draft in _pending(store, contact, claim_id)],
    )


def mailbox_entry(store: ClaimStore, claim_id: str, new: list[Email], work: ClaimWork) -> MailboxEntry | None:
    detail = store.get_claim(claim_id)
    if (contact := _claimant(detail)) is None:
        return None
    messages = _messages(detail, contact, new)
    last = messages[-1] if messages else None
    return MailboxEntry(
        claim_id=claim_id, name=contact.name, address=contact.email, stage=stage_info(detail.claim.stage),
        last_subject=last.subject if last else None,
        last_text=" ".join(last.body.split())[:PREVIEW_CHARACTERS] if last else None,
        last_at=last.sent_at if last else None,
        unread_by_agent=sum(not message.processed for message in messages),
        drafts_waiting=len(_pending(store, contact, claim_id)),
        agent=work.state,
    )


def next_subject(claim_id: str, subject: str, found: Conversation) -> str:
    """A claimant's reply keeps the claim ID in its subject, which is how the agent finds the claim."""
    subject = subject.strip()
    if not subject and found.messages:
        last = found.messages[-1].subject
        subject = last if last.lower().startswith("re:") else f"Re: {last}"
    return subject if claim_id.casefold() in subject.casefold() else f"[{claim_id}] {subject}".strip()


def _claimant(detail: ClaimDetail) -> Contact | None:
    return next((c for c in detail.claim.contacts if c.party is WaitingOn.CLAIMANT), None)


def _pending(store: ClaimStore, contact: Contact, claim_id: str) -> list[EmailDraft]:
    return [
        d for d in store.list_drafts(claim_id) if d.status in PENDING_DRAFTS and _same(d.to_address, contact.email)
    ]


def _messages(detail: ClaimDetail, contact: Contact, new: Iterable[Email]) -> list[MailboxMessage]:
    """Oldest first. The simulated clock can stand still, so the timeline's order settles ties."""
    claim_id = detail.claim.claim_id
    waiting = [e for e in new if (e.claim_id or find_claim_id(e)) == claim_id]
    recorded: dict[str, int] = {}
    readings: dict[str, Reading] = {}
    for position, event in enumerate(detail.timeline):
        if event.kind not in (TimelineKind.EMAIL_RECEIVED, TimelineKind.EMAIL_SENT):
            continue
        recorded.setdefault(event.data["email_id"], position)
        if "next_actor" in event.data:
            readings[event.data["email_id"]] = Reading(
                summary=event.summary, **{name: event.data[name] for name in Reading.model_fields if name != "summary"}
            )

    emails = {email.email_id: email for email in [*detail.emails, *waiting]}
    waiting_ids = {email.email_id for email in waiting}
    mine = [e for e in emails.values() if _same(contact.email, e.from_address) or _same(contact.email, e.to_address)]
    mine.sort(key=lambda e: (e.sent_at, recorded.get(e.email_id, len(detail.timeline)), e.email_id))
    handler = detail.handler.name if detail.handler else "Claims team"
    return [
        MailboxMessage(
            email_id=email.email_id,
            direction=email.direction,
            from_name=_sender(email, contact, handler),
            subject=email.subject,
            body=email.body,
            sent_at=email.sent_at,
            sent_automatically=email.direction is Direction.OUTBOUND and email.is_automated,
            processed=email.email_id not in waiting_ids,
            reading=readings.get(email.email_id),
        )
        for email in mine
    ]


def _sender(email: Email, contact: Contact, handler: str) -> str:
    if email.direction is Direction.INBOUND:
        return contact.name
    return "Claims team" if email.is_automated else handler


def _same(one: str, other: str) -> bool:
    return one.strip().casefold() == other.strip().casefold()
