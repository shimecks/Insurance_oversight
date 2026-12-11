import shutil

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore

from claims.agent import AgentContext, tracing
from claims.agent.steps import (
    AmountSuggestion,
    CoverageSuggestion,
    EmailFacts,
    Letter,
    LiabilitySuggestion,
    NewClaimFacts,
    Reply,
    StageProposal,
)
from claims.data import ClaimStore, load_dataset
from claims.knowledge.chunks import load_chunks
from claims.rules import SimulatedClock, load_config

READING = {
    "summary": "The sender wrote to us.", "is_automated": False, "sensitive_topics": [], "asks_what_is_needed": False,
    "other_questions": [], "next_actor": "handler", "appeals_decision": False, "policy_number": None, "unsure": False,
    "new_items": [], "settled_items": [],
    "brief": "Updated brief.",
}


DEMO_TEAM = "team-1"
NO_NOTES = {"notes_for_handler": []}
SUGGESTIONS = {
    CoverageSuggestion: {"policy_active": None, "covered": True},
    LiabilitySuggestion: {"finding": "Other driver at fault"},
    AmountSuggestion: {"amount": 1500},
}


class FakeLlm:
    """Gives scripted answers and remembers what it was asked."""

    def __init__(self):
        self.readings: dict[str, dict] = {}  # by the email's text
        self.stage: dict = {"to_stage": None, "evidence": "Nothing new.", "confidence": 0.9}
        self.reply: dict = {"type": "other", "body": "Dear claimant, a written reply."}
        self.letter: dict = {"body": "Dear claimant, our decision."}
        self.new_claim: dict = {
            "name": None, "policy_number": None, "vin": None, "loss_date": None, "circumstances": [],
        }
        self.asked: list[tuple[type, dict]] = []
        self.failures = 0

    def ask(self, schema, instructions, facts):
        self.asked.append((schema, facts))
        if self.failures:
            self.failures -= 1
            raise TimeoutError("The provider timed out")
        if schema is EmailFacts:
            return EmailFacts(**READING | self.readings.get(facts["new_email"]["body"], {}))
        if schema in SUGGESTIONS:
            return schema(**{"evidence": ["The claim form."], "check_first": []} | SUGGESTIONS[schema])
        if schema is NewClaimFacts:
            return NewClaimFacts(**self.new_claim)
        answer = {StageProposal: self.stage, Reply: NO_NOTES | self.reply, Letter: NO_NOTES | self.letter}
        return schema(**answer[schema])

    def times(self, schema) -> int:
        return sum(asked is schema for asked, _ in self.asked)

    def facts(self, schema) -> dict:
        return next(facts for asked, facts in reversed(self.asked) if asked is schema)


def switch_auto_send_on(path) -> None:
    """The demo team starts with automatic sending off. Most tests cover the rules for when a team turns it on."""
    store = ClaimStore(path)
    store.save_team(store.get_team(DEMO_TEAM).evolve(auto_send_enabled=True))
    store.close()


@pytest.fixture(scope="session")
def loaded(tmp_path_factory):
    path = tmp_path_factory.mktemp("data") / "claims.db"
    load_dataset(path)
    switch_auto_send_on(path)
    return path


@pytest.fixture(scope="session")
def policies():
    return InMemoryVectorStore.from_documents(load_chunks(), DeterministicFakeEmbedding(size=32))


@pytest.fixture
def context(loaded, policies, tmp_path, monkeypatch):
    monkeypatch.setattr(tracing, "tracing_is_on", lambda: False)
    path = shutil.copy(loaded, tmp_path / "claims.db")
    store = ClaimStore(path)
    yield AgentContext(
        store=store, llm=FakeLlm(), policies=policies, clock=SimulatedClock(store.get_simulation().now),
        config=load_config(),
    )
    store.close()
