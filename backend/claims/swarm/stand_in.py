"""A stand-in for the LLM that costs nothing, and many copies of the demo's claims for load tests."""

import re
import time
from datetime import timedelta
from typing import Any

from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore
from pydantic import BaseModel

from claims.agent.steps import (
    AmountSuggestion,
    CoverageSuggestion,
    EmailFacts,
    Letter,
    LiabilitySuggestion,
    Reply,
    StageProposal,
)
from claims.data import TEAM_ID, Dataset
from claims.data.replay import build_dataset
from claims.knowledge.chunks import load_chunks
from claims.models import Email

EMPTY_SUGGESTIONS = {
    CoverageSuggestion: {"policy_active": None, "covered": None},
    LiabilitySuggestion: {"finding": None},
    AmountSuggestion: {"amount": None},
}
ASKS_WHAT_IS_NEEDED = re.compile(r"what (do|else|documents).*need", re.IGNORECASE)


class StandInLlm:
    """Answers by simple rules after a fixed wait. It shows how the swarm behaves, not how good the answers are."""

    def __init__(self, seconds: float = 0):
        self._seconds = seconds

    def ask[T: BaseModel](self, schema: type[T], instructions: str, facts: dict[str, Any]) -> T:
        time.sleep(self._seconds)
        if schema is StageProposal:
            return StageProposal(to_stage=None, evidence="The stand-in never proposes a move.", confidence=1)
        if schema is Reply:
            return Reply(type="other", body="This reply was written by the stand-in.", notes_for_handler=[])
        if schema is Letter:
            return Letter(body="This letter was written by the stand-in.", notes_for_handler=[])
        if schema in EMPTY_SUGGESTIONS:
            return schema(**EMPTY_SUGGESTIONS[schema], evidence=[], check_first=["The stand-in checks nothing."])
        body = facts["new_email"]["body"]
        asks = bool(ASKS_WHAT_IS_NEEDED.search(body))
        return EmailFacts(
            summary=body[:100], is_automated=False, sensitive_topics=[], asks_what_is_needed=asks,
            other_questions=[] if asks else [body], next_actor="claimant" if asks else "handler",
            appeals_decision=False, policy_number=None, unsure=False, new_items=[], settled_items=[], brief=facts["brief"],
        )


def stand_in_policies() -> InMemoryVectorStore:
    return InMemoryVectorStore.from_documents(load_chunks(), DeterministicFakeEmbedding(size=32))


def copy_claims(count: int) -> Dataset:
    """The demo's claims repeated under new IDs, each with one new email. Half ask what we still need."""
    original = build_dataset()
    open_claims = [claim for claim in original.claims if claim.closed_at is None]
    documents = {c.claim_id: [d for d in original.documents if d.claim_id == c.claim_id] for c in open_claims}
    claims, copies, emails = [], [], []
    for number in range(1, count + 1):
        claim = open_claims[number % len(open_claims)]
        claim_id = f"CLM-2026-{50_000 + number:05}"
        claims.append(claim.evolve(claim_id=claim_id))
        copies += [
            d.evolve(claim_id=claim_id, document_id=f"{d.document_id}-{number}")
            for d in documents[claim.claim_id] if d.verification_set_by
        ]
        emails.append(Email(
            email_id=f"EML-LOAD-{number}", claim_id=None, thread_id=claim_id, direction="inbound",
            from_address=claim.contacts[0].email, to_address="claims@insurer.example", subject=claim_id,
            body="What do you still need from me?" if number % 2 else "Is there any update?",
            sent_at=original.simulation.now - timedelta(minutes=1),
        ))
    return Dataset(
        teams=[t for t in original.teams if t.team_id == TEAM_ID], users=original.users, claims=claims,
        documents=copies, new_emails=emails, simulation=original.simulation,
    )
