"""What the store returns when one shared model isn't enough."""

from typing import Any

from pydantic import AwareDatetime

from claims.models import Claim, ClaimBrief, ClaimId, Document, Email, Model, Team, TimelineEvent, User


class ClaimSummary(Model):
    claim: Claim
    handler: User | None  # None until the claim is assigned


class ClaimDetail(ClaimSummary):
    brief: ClaimBrief | None
    documents: tuple[Document, ...]  # oldest first
    emails: tuple[Email, ...]  # oldest first
    timeline: tuple[TimelineEvent, ...]  # oldest first


class ResponseTime(Model):
    """An incoming email and the handler's first answer to it."""

    claim_id: ClaimId
    handler_id: str
    email_id: str
    received_at: AwareDatetime
    answered_at: AwareDatetime | None = None  # None while the claimant is still waiting


class Simulation(Model):
    """The simulator's current time and the limits it has changed."""

    now: AwareDatetime
    limits: dict[str, Any] = {}


class Dataset(Model):
    """Everything in the database."""

    teams: tuple[Team, ...]
    users: tuple[User, ...]
    claims: tuple[Claim, ...]
    briefs: tuple[ClaimBrief, ...] = ()
    documents: tuple[Document, ...] = ()
    emails: tuple[Email, ...] = ()
    new_emails: tuple[Email, ...] = ()  # arrived, but no agent has processed them
    events: tuple[TimelineEvent, ...] = ()
    simulation: Simulation
