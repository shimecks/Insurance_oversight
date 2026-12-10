"""Finds which claim an email belongs to. Plain code, using the claim ID only."""

import re

from claims.models import Email

CLAIM_ID = re.compile(r"\bCLM-\d{4}-\d{5,}\b", re.IGNORECASE)


def find_claim_id(email: Email) -> str | None:
    """The claim ID in the subject, or else in the body. None if there isn't exactly one, so a person decides."""
    for text in (email.subject, email.body):
        if found := {match.upper() for match in CLAIM_ID.findall(text)}:
            return found.pop() if len(found) == 1 else None
    return None
