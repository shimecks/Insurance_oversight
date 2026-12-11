"""Fixed values shared by every part of the system. Stored and sent as their string values."""

from enum import StrEnum


class Stage(StrEnum):
    """The stages of a claim, in order."""

    SUBMITTED = "submitted"
    ACKNOWLEDGED = "acknowledged"
    COVERAGE = "coverage"
    DOCUMENTS = "documents"
    INVESTIGATION = "investigation"
    DAMAGE = "damage"
    EVALUATION = "evaluation"
    DECISION = "decision"
    APPEAL_FILING = "appeal_filing"
    APPEAL_RESOLUTION = "appeal_resolution"
    FINAL = "final"

    @property
    def number(self) -> str:
        return _STAGE_INFO[self][0]

    @property
    def label(self) -> str:
        return _STAGE_INFO[self][1]


_STAGE_INFO = {
    Stage.SUBMITTED: ("1", "Submitted"),
    Stage.ACKNOWLEDGED: ("2", "Acknowledged and assigned"),
    Stage.COVERAGE: ("3", "Coverage verification"),
    Stage.DOCUMENTS: ("4", "Document collection"),
    Stage.INVESTIGATION: ("5", "Investigation"),
    Stage.DAMAGE: ("6", "Damage assessment"),
    Stage.EVALUATION: ("7", "Evaluation and reserve"),
    Stage.DECISION: ("8", "Initial decision"),
    Stage.APPEAL_FILING: ("9a", "Appeal: filing window"),
    Stage.APPEAL_RESOLUTION: ("9b", "Appeal: resolution"),
    Stage.FINAL: ("10", "Final approval or denial"),
}


class WaitingOn(StrEnum):
    HANDLER = "handler"
    CLAIMANT = "claimant"
    THIRD_PARTY = "third_party"


class Role(StrEnum):
    HANDLER = "handler"
    MANAGER = "manager"


class Circumstance(StrEnum):
    """What happened. Decides the required documents, so it must match
    `circumstances` in `knowledge/required_documents.yaml`. A test checks this."""

    COLLISION = "collision"
    HIT_AND_RUN = "hit_and_run"
    THEFT = "theft"
    VANDALISM = "vandalism"
    WEATHER = "weather"
    TOTAL_LOSS = "total_loss"
    FINANCED = "financed"
    OTHER_DRIVER = "other_driver"
    INJURY = "injury"
    LOST_INCOME = "lost_income"
    TOWING_OR_STORAGE = "towing_or_storage"


class Decision(StrEnum):
    APPROVED = "approved"
    PARTIALLY_APPROVED = "partially_approved"
    DENIED = "denied"


class AppealOutcome(StrEnum):
    UPHELD = "upheld"
    OVERTURNED = "overturned"


class Verification(StrEnum):
    VERIFIED = "verified"
    PENDING = "pending"
    REJECTED = "rejected"


class Direction(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class EmailType(StrEnum):
    """What an outgoing email is for. The first three are the only types that can send automatically."""

    RECEIPT = "receipt"
    DOCUMENT_REMINDER = "document_reminder"
    FOLLOW_UP = "follow_up"
    APPROVAL = "approval"  # approval or payment
    DENIAL = "denial"
    PARTIAL_APPROVAL = "partial_approval"
    APPEAL = "appeal"
    OTHER = "other"


class SensitiveTopic(StrEnum):
    COVERAGE = "coverage"
    FAULT = "fault"
    AMOUNT = "amount"
    INJURY = "injury"
    COMPLAINT = "complaint"
    LAWYER = "lawyer"


class EmailRoute(StrEnum):
    """What must happen before an email goes out."""

    SEND = "send"
    HANDLER = "handler"
    HANDLER_THEN_MANAGER = "handler_then_manager"
    DO_NOT_SEND = "do_not_send"


class DraftStatus(StrEnum):
    AWAITING_HANDLER = "awaiting_handler"
    AWAITING_MANAGER = "awaiting_manager"
    APPROVED = "approved"
    SENT = "sent"
    REJECTED = "rejected"
    OUTDATED = "outdated"  # a newer email arrived, so a fresh draft replaces it


class MoveRoute(StrEnum):
    """What must happen before a proposed stage move is applied."""

    AUTOMATIC = "automatic"
    HANDLER_CONFIRMS = "handler_confirms"
    HUMAN_REVIEW = "human_review"


class ClaimStatus(StrEnum):
    ON_TRACK = "on_track"
    DUE_SOON = "due_soon"
    STALE = "stale"
    ESCALATED = "escalated"


class ActionKind(StrEnum):
    SEND_FOLLOW_UP = "send_follow_up"
    ALERT_HANDLER = "alert_handler"
    ALERT_MANAGER = "alert_manager"


class DeadlineKind(StrEnum):
    APPEAL_FILING = "appeal_filing"
    APPEAL_RESOLUTION = "appeal_resolution"
    DECISION_NOTICE = "decision_notice"  # decision, or a written reason for delay


class TimelineKind(StrEnum):
    EMAIL_RECEIVED = "email_received"
    EMAIL_SENT = "email_sent"
    DOCUMENT_RECEIVED = "document_received"
    STAGE_MOVED = "stage_moved"
    NOTE = "note"
    ALERT = "alert"
    APPROVAL = "approval"  # a person approved, edited or rejected something
    CLOSED = "closed"


class ItemKind(StrEnum):
    PROMISE = "promise"
    QUESTION = "question"


class JobReason(StrEnum):
    NEW_EMAIL = "new_email"
    STALE = "stale"
    # Work that follows from a claim's stage
    ACKNOWLEDGEMENT = "acknowledgement"
    DOCUMENT_REQUEST = "document_request"
    SUGGESTION = "suggestion"
    LETTER = "letter"
    HANDLER_EMAIL = "handler_email"  # the handler wrote it, so the agent only sends it
    REQUESTED_DRAFT = "requested_draft"  # a person asked the agent to search the policies and draft an email
