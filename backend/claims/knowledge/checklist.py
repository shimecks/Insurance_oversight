"""Works out which documents a claim still needs. Plain code, no LLM."""

from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path

import yaml

from claims.models import Verification

REQUIREMENTS_FILE = Path(__file__).parent / "required_documents.yaml"
VERIFICATIONS = {v.value for v in Verification}


@cache
def load_requirements() -> dict:
    return yaml.safe_load(REQUIREMENTS_FILE.read_text(encoding="utf-8"))


def required_documents(circumstances: Iterable[str]) -> list[str]:
    """Return the document types needed for a claim with these circumstances."""
    requirements = load_requirements()
    found = set(circumstances)
    if unknown := found - set(requirements["circumstances"]):
        raise ValueError(f"Unknown circumstances: {sorted(unknown)}")

    def is_needed(rule: dict) -> bool:
        return (
            bool((found | {"always"}) & set(rule["needed_for"]))
            and not found & set(rule.get("not_for", []))
            and ("only_with" not in rule or rule["only_with"] in found)
        )

    return [kind for kind, rule in requirements["documents"].items() if is_needed(rule)]


def check_documents(circumstances: Iterable[str], documents: Iterable[Mapping]) -> dict[str, list[str]]:
    """Sort the required documents by what the claimant still has to do.

    Each document needs a `type` and a `verification`: verified, pending or rejected.
    The best copy counts, so a rejected scan doesn't cancel a verified one.
    """
    received: dict[str, set[str]] = {}
    for document in documents:
        if document["verification"] not in VERIFICATIONS:
            raise ValueError(f"Unknown verification: {document['verification']!r}")
        received.setdefault(document["type"], set()).add(document["verification"])

    result = {"verified": [], "pending": [], "rejected": [], "missing": []}
    for kind in required_documents(circumstances):
        copies = received.get(kind, set())
        status = next((s for s in ("verified", "pending", "rejected") if s in copies), "missing")
        result[status].append(kind)
    return result
