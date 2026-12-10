"""Gathers the facts the claim agent needs to answer a claimant's question."""

from collections.abc import Iterable

from langchain_core.vectorstores import InMemoryVectorStore

from claims.knowledge.checklist import check_documents, load_requirements
from claims.knowledge.chunks import load_chunks
from claims.knowledge.context import document_context
from claims.knowledge.search import search
from claims.models import Claim, Document


def gather_facts(store: InMemoryVectorStore | None, question: str, claim: Claim, documents: Iterable[Document]) -> dict:
    """Code decides what is still needed. Search only adds policy text that explains it, and needs a store."""
    documents = list(documents)
    status = check_documents(
        claim.circumstances, [{"type": d.type, "verification": d.verification} for d in documents]
    )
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
        "documents": document_context(claim, documents).model_dump(mode="json"),
        "passages": search(store, question) if store is not None else [],
    }
