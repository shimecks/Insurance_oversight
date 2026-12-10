"""Checks whether a document can be verified without a person. Plain code, no LLM."""

from typing import Any

from claims.knowledge.checklist import load_requirements
from claims.knowledge.schemas import Facts, read_facts
from claims.models import Claim, Document, Verification

SYSTEM = "system"


def set_by_person(document: Document) -> bool:
    return document.verification_set_by not in (None, SYSTEM)


def check_document(claim: Claim, document: Document, minimum_confidence: float) -> Document:
    """Return the document marked verified, or pending with the reasons a handler should look at it.

    Never rejects a document, and never changes a decision made by a person.
    """
    if document.claim_id != claim.claim_id:
        raise ValueError(f"{document.document_id} belongs to {document.claim_id}, not {claim.claim_id}")
    if set_by_person(document):
        return document

    problems = find_problems(claim, document, minimum_confidence)
    return document.evolve(
        verification=Verification.PENDING if problems else Verification.VERIFIED,
        verification_set_by=SYSTEM,
        verification_reason="; ".join(problems) or None,
    )


def find_problems(claim: Claim, document: Document, minimum_confidence: float) -> list[str]:
    rule = load_requirements()["documents"].get(document.type)
    if rule is None:
        return [f"{document.type} has no automatic check"]

    facts, field_problems = read_facts(document)
    problems = [f"{field} {problem}" for field, problem in field_problems.items()]
    for field in rule["fields"]:
        if field in field_problems:
            continue
        if (confidence := document.fields[field].confidence) < minimum_confidence:
            problems.append(f"{field} was read with {confidence:.2f} confidence, below {minimum_confidence:.2f}")
        if problem := _compare(claim, document, facts, field, rule.get("dates", {}).get(field)):
            problems.append(problem)
    if rule.get("handler_only"):
        problems.append("a handler must look at this type of document")
    return problems


def _compare(claim: Claim, document: Document, facts: Facts, field: str, date_rule: str | None) -> str | None:
    value = getattr(facts, field)
    if field in load_requirements()["claim_facts"]:
        expected = getattr(claim, field)
        if expected is None:
            return f"the claim has no {field} to compare with"
        return None if _same(value, expected) else f"{field} does not match the claim"
    if value is False:  # signature or notarized
        return f"{field} is missing"
    if date_rule in ("between_loss_and_received", "on_or_after_loss"):
        if claim.loss_date is None:
            return f"the claim has no loss_date to compare {field} with"
        if value < claim.loss_date:
            return f"{field} is before the loss"
    received_on = document.received_at.date()
    if date_rule == "between_loss_and_received" and value > received_on:
        return f"{field} is after the document was received"
    if date_rule == "on_or_after_received" and value < received_on:
        return f"{field} is before the document was received"
    return None


def _same(value: Any, expected: Any) -> bool:
    """Ignores letter case and extra spaces. Anything less exact, such as a nickname, goes to the handler."""
    if isinstance(value, str):
        return " ".join(value.split()).casefold() == " ".join(expected.split()).casefold()
    return value == expected
