"""Sends an approved draft. The rules are checked again here, because the claim may have changed since."""

from datetime import datetime
from typing import Protocol

from claims.agent.workflow import AGENT, AgentContext, drafted_key, record
from claims.data import ClaimDetail, ClaimStore
from claims.models import (
    Claim,
    Decision,
    Direction,
    DraftStatus,
    Email,
    EmailDraft,
    EmailReading,
    EmailRoute,
    EmailType,
    Stage,
    TimelineKind,
    WaitingOn,
)
from claims.rules import document_reminder_sent, follow_up_sent, handler_acted, route_email

CLAIMS_ADDRESS = "claims@insurer.example"
STRICTNESS = [EmailRoute.SEND, EmailRoute.HANDLER, EmailRoute.HANDLER_THEN_MANAGER]
LETTERS = {
    EmailType.APPROVAL: Decision.APPROVED,
    EmailType.DENIAL: Decision.DENIED,
    EmailType.PARTIAL_APPROVAL: Decision.PARTIALLY_APPROVED,
}


class Mailer(Protocol):
    def send(self, email: Email) -> None:
        """Send an email once. `email_id` stays the same on a retry, so use it to avoid sending twice."""


class SimulatedMailer:
    """Puts the email in the claim's records. Nothing leaves this computer."""

    def __init__(self, store: ClaimStore):
        self._store = store

    def send(self, email: Email) -> None:
        self._store.add_email(email, is_new=False)


def needed_route(context: AgentContext, detail: ClaimDetail, draft: EmailDraft) -> EmailRoute:
    """Who must approve this draft now. Never looser than when it was written."""
    ruling = route_email(
        email_type=draft.type, to_address=draft.to_address, template_id=draft.template_id, claim=detail.claim,
        team=context.store.get_team(detail.claim.team_id), reply_to=_reading(detail, draft),
        now=context.clock.now(), config=context.config,
    )
    if ruling.route is EmailRoute.DO_NOT_SEND:
        return ruling.route
    return max(draft.route, ruling.route, key=STRICTNESS.index)


def is_approved(draft: EmailDraft, route: EmailRoute) -> bool:
    if route is EmailRoute.SEND:
        return True
    handler = draft.handler_approved_by is not None
    return handler if route is EmailRoute.HANDLER else handler and draft.manager_approved_by is not None


def send_draft(context: AgentContext, mailer: Mailer, draft_id: str) -> EmailDraft:
    """Send the draft if it has every approval it needs now. Otherwise put it back in the right queue."""
    store = context.store
    draft = store.get_draft(draft_id)
    if draft.status is not DraftStatus.APPROVED:
        return draft  # already sent, or replaced by a newer draft
    detail = store.get_claim(draft.claim_id)
    route = needed_route(context, detail, draft)
    if route is EmailRoute.DO_NOT_SEND:
        draft = draft.evolve(status=DraftStatus.OUTDATED)
        store.save_draft(draft)
        return draft
    if not is_approved(draft, route):
        waiting = DraftStatus.AWAITING_MANAGER if draft.handler_approved_by else DraftStatus.AWAITING_HANDLER
        draft = draft.evolve(status=waiting, route=route)
        store.save_draft(draft)
        return draft

    now = context.clock.now()
    automatic = draft.handler_approved_by is None
    handler = detail.handler if detail.handler and not automatic else None
    email = Email(
        email_id=f"SENT:{draft.draft_id}",
        claim_id=draft.claim_id,
        thread_id=draft.claim_id,
        direction=Direction.OUTBOUND,
        from_address=handler.email if handler else CLAIMS_ADDRESS,
        to_address=draft.to_address,
        subject=draft.subject,
        body=draft.body,
        sent_at=now,
        is_automated=automatic,
    )
    mailer.send(email)

    actor = draft.handler_approved_by or AGENT
    # A receipt doesn't answer anything, so only the drafted reply names the emails it answers.
    answers = next((e.data["answers"] for e in detail.timeline if e.key == drafted_key(draft.draft_id)), [])
    data = {"email_id": email.email_id, "email_type": draft.type.value, "automatic": automatic, "draft_id": draft.draft_id}
    if draft.type is EmailType.RECEIPT:
        data["receipt_for"] = draft.reply_to_email_id
    for earlier in answers[:-1]:
        record(
            context, detail.claim, f"{draft.draft_id}:answers:{earlier}", now, TimelineKind.NOTE, actor,
            "An earlier email was answered in the same reply", data={"answers_email_id": earlier},
        )
    if answers:
        data["answers_email_id"] = answers[-1]

    sent = draft.evolve(status=DraftStatus.SENT)
    record(
        context, detail.claim, sent_key(draft), now, TimelineKind.EMAIL_SENT, actor, draft.subject,
        changed=_after_sending(context, detail, draft, now), draft=sent, data=data,
    )
    draft = store.get_draft(draft_id)
    if draft.status is DraftStatus.APPROVED:  # the same follow-up was already recorded, under another draft
        draft = draft.evolve(status=DraftStatus.OUTDATED)
        store.save_draft(draft)
    return draft


def sent_key(draft: EmailDraft) -> str:
    """A follow-up uses the stale engine's key, so the same follow-up can't be sent twice."""
    return draft.draft_id.removeprefix("DRF:") if draft.type is EmailType.FOLLOW_UP else f"{draft.draft_id}:sent"


def _after_sending(context: AgentContext, detail: ClaimDetail, draft: EmailDraft, now: datetime) -> Claim:
    """Update the stale clock and the letter dates."""
    claim = detail.claim
    if draft.handler_approved_by is None:
        if draft.type is EmailType.RECEIPT:
            return claim.evolve(last_receipt_at=now)
        if draft.type is EmailType.FOLLOW_UP:
            return follow_up_sent(claim, now)
        return document_reminder_sent(claim, detail.documents, now, context.config)

    asks_for_documents = draft.type is EmailType.DOCUMENT_REMINDER
    chosen = [e.data.get("waiting_on") for e in detail.timeline if e.data.get("draft_id") == draft.draft_id]
    chosen = next((WaitingOn(party) for party in reversed(chosen) if party), None)
    claim = handler_acted(claim, now, chosen or (WaitingOn.CLAIMANT if asks_for_documents else None))
    # The appeal window starts here, so the letter must match the decision on the claim.
    if draft.type in LETTERS and claim.decision is LETTERS[draft.type]:
        if claim.stage is Stage.FINAL and not claim.final_letter_sent_at:
            return claim.evolve(final_letter_sent_at=now)
        if not claim.decision_letter_sent_at:
            return claim.evolve(decision_letter_sent_at=now)
    return claim


def _reading(detail: ClaimDetail, draft: EmailDraft) -> EmailReading | None:
    if not draft.reply_to_email_id:
        return None
    event = next((e for e in detail.timeline if e.key == f"{draft.reply_to_email_id}:received"), None)
    if event is None:
        return EmailReading(sensitive_topics=frozenset(), is_automated=False, unsure=True)
    return EmailReading(**{name: event.data[name] for name in ("sensitive_topics", "is_automated", "unsure")})
