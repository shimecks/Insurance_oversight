"""Things attached to a claim: documents, emails, drafts and the timeline."""

from typing import Any

from pydantic import AwareDatetime, Field

from claims.models.base import ClaimId, Model
from claims.models.enums import (
    Direction,
    DraftStatus,
    EmailRoute,
    EmailType,
    SensitiveTopic,
    TimelineKind,
    Verification,
)


class ExtractedField(Model):
    value: Any
    confidence: float = Field(ge=0, le=1)


class Document(Model):
    """One document, in the shape the client's extraction system produces."""

    document_id: str
    claim_id: ClaimId
    type: str  # a key in `knowledge/required_documents.yaml`, or another type such as "appraisal"
    source_file: str
    received_at: AwareDatetime
    verification: Verification
    verification_set_by: str | None = None  # "system" or a user ID. Only a person may reject.
    verification_reason: str | None = None  # why it is pending or rejected
    fields: dict[str, ExtractedField] = {}
    text: str = ""


class Email(Model):
    """An email that was received or sent."""

    email_id: str
    claim_id: ClaimId | None  # None when an incoming email could not be matched
    thread_id: str
    direction: Direction
    from_address: str
    to_address: str
    subject: str
    body: str
    sent_at: AwareDatetime
    document_ids: tuple[str, ...] = ()  # attachments
    # Outbound: sent with no approval. Inbound: an out-of-office or other machine-sent email.
    is_automated: bool = False


class EmailReading(Model):
    """What the approval rules need to know about an incoming email. No defaults, so nothing is assumed safe."""

    sensitive_topics: frozenset[SensitiveTopic]
    is_automated: bool  # out-of-office or other machine-sent email
    unsure: bool  # the reader was not confident in this reading


class EmailDraft(Model):
    draft_id: str
    claim_id: ClaimId
    type: EmailType
    to_address: str
    subject: str
    body: str
    handler_notes: tuple[str, ...] = ()  # the agent's notes to the handler. Never part of the email.
    is_letter: bool = False  # the official decision or final letter, which sets the claim's letter dates
    template_id: str | None = None  # None when the text was written freely
    reply_to_email_id: str | None = None
    route: EmailRoute
    route_reasons: tuple[str, ...] = ()
    status: DraftStatus
    created_at: AwareDatetime
    handler_approved_by: str | None = None
    manager_approved_by: str | None = None


class TimelineEvent(Model):
    """One line of the append-only audit trail."""

    key: str  # unique, so a retry can't record the same event twice
    claim_id: ClaimId
    occurred_at: AwareDatetime
    kind: TimelineKind
    actor: str  # user ID, contact email, "agent" or "system"
    summary: str
    data: dict[str, Any] = {}
