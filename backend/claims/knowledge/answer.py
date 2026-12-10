"""Gathers the facts the claim agent needs to answer a claimant's question."""

from collections.abc import Iterable, Mapping

from langchain_core.vectorstores import InMemoryVectorStore

from claims.knowledge.checklist import check_documents, load_requirements
from claims.knowledge.chunks import load_chunks
from claims.knowledge.search import search


def gather_facts(
    store: InMemoryVectorStore, question: str, circumstances: Iterable[str], documents: Iterable[Mapping]
) -> dict:
    """Code decides what is still needed. Search only adds policy text that explains it."""
    status = check_documents(circumstances, documents)
    names = {kind: rule["name"] for kind, rule in load_requirements()["documents"].items()}
    instructions = {
        c.metadata["section"]: c.page_content
        for c in load_chunks()
        if c.metadata["source"] == "required-documents.md"
    }

    def describe(kinds: list[str]) -> list[dict]:
        return [{"type": k, "name": names[k], "instructions": instructions[names[k]]} for k in kinds]

    return {
        "send": describe(status["missing"]),
        "resend": describe(status["rejected"]),
        "being_checked": [names[k] for k in status["pending"]],
        "accepted": [names[k] for k in status["verified"]],
        "passages": search(store, question),
    }
