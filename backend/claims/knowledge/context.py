"""The document facts a claim agent may use, checked against a JSON schema for each type."""

from collections.abc import Iterable
from typing import Any

from pydantic import model_validator
from pydantic_core import to_json

from claims.knowledge.checklist import load_requirements
from claims.knowledge.schemas import facts_model, facts_schema, read_facts
from claims.models import Claim, ClaimId, Document, Model, Verification


class VerifiedDocument(Model):
    """`facts` always matches the schema for `type`, or creating this fails."""

    document_id: str
    type: str
    name: str
    verified_by: str
    facts: dict[str, Any]

    @model_validator(mode="after")
    def facts_match_the_schema(self):
        facts_model(self.type).model_validate_json(to_json(self.facts), strict=True)
        return self


class UnverifiedDocument(Model):
    """Has no values on purpose, so the agent can't repeat details nobody has verified."""

    document_id: str
    type: str
    name: str
    verification: Verification
    reason: str | None  # internal, not for the claimant


class DocumentContext(Model):
    claim_id: ClaimId
    verified: tuple[VerifiedDocument, ...]
    unverified: tuple[UnverifiedDocument, ...]
    schemas: dict[str, dict[str, Any]]  # JSON schema of `facts` for each verified type present


def document_context(claim: Claim, documents: Iterable[Document]) -> DocumentContext:
    rules = load_requirements()["documents"]
    verified, unverified = [], []
    for document in sorted(documents, key=lambda d: (d.received_at, d.document_id)):
        if document.claim_id != claim.claim_id:
            raise ValueError(f"{document.document_id} belongs to {document.claim_id}, not {claim.claim_id}")
        known = document.type in rules
        shared = {
            "document_id": document.document_id,
            "type": document.type,
            "name": rules[document.type]["name"] if known else document.type.replace("_", " ").capitalize(),
        }
        if known and document.verification is Verification.VERIFIED and document.verification_set_by:
            facts, _ = read_facts(document)
            verified.append(
                VerifiedDocument(
                    **shared, verified_by=document.verification_set_by, facts=facts.model_dump(mode="json")
                )
            )
        else:
            reason = document.verification_reason
            if document.verification is Verification.VERIFIED:
                reason = "no record of who verified it" if known else "no schema for this document type"
            unverified.append(UnverifiedDocument(**shared, verification=document.verification, reason=reason))
    return DocumentContext(
        claim_id=claim.claim_id,
        verified=tuple(verified),
        unverified=tuple(unverified),
        schemas={kind: facts_schema(kind) for kind in sorted({d.type for d in verified})},
    )
