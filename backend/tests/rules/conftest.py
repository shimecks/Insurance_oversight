import pytest
from rules_helpers import at

from claims.models import Claim, Contact, Document, Team
from claims.rules import load_config


@pytest.fixture
def config():
    return load_config()


@pytest.fixture
def team():
    return Team(team_id="team-1", name="Auto 1", manager_id="manager-1")


@pytest.fixture
def make_claim():
    def make(**changes) -> Claim:
        # 2026-03-02 is a Monday, and the next holiday is 12 weeks later.
        start = changes.pop("start", at("2026-03-02 09:00"))
        defaults = {
            "claim_id": "CLM-2026-00041",
            "team_id": "team-1",
            "policyholder_name": "Sam Lee",
            "contacts": [
                Contact(name="Sam Lee", email="sam@example.com", party="claimant", verified=True),
                Contact(name="New Address", email="new@example.com", party="claimant"),
            ],
            "stage_entered_at": start,
            "clock_started_at": start,
        }
        return Claim(**(defaults | changes))

    return make


@pytest.fixture
def make_document():
    def make(kind: str, verification: str = "verified", claim_id: str = "CLM-2026-00041") -> Document:
        return Document(
            document_id=f"DOC-{kind}",
            claim_id=claim_id,
            type=kind,
            source_file=f"{kind}.pdf",
            received_at=at("2026-03-02 09:00"),
            verification=verification,
        )

    return make
