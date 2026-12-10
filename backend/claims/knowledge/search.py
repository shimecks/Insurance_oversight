"""Embeds the policy chunks and searches them."""

import hashlib
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_openai import OpenAIEmbeddings

from claims.knowledge.chunks import load_chunks

EMBEDDING_MODEL = "text-embedding-3-small"
INDEX_DIR = Path(__file__).parent / ".index"


def default_embeddings() -> Embeddings:
    # Searches upward from this file, so a worktree also finds the project root's .env.
    load_dotenv(find_dotenv())
    return OpenAIEmbeddings(model=EMBEDDING_MODEL)


def index_path() -> Path:
    """The name changes with the policies or the model, so an old index is never used."""
    text = EMBEDDING_MODEL + "".join(f"{c.page_content}{c.metadata}" for c in load_chunks())
    return INDEX_DIR / f"{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"


def build_index(embeddings: Embeddings | None = None) -> InMemoryVectorStore:
    store = InMemoryVectorStore.from_documents(load_chunks(), embeddings or default_embeddings())
    for old in INDEX_DIR.glob("*.json"):
        old.unlink()
    store.dump(str(index_path()))
    return store


def load_index(embeddings: Embeddings | None = None) -> InMemoryVectorStore:
    path = index_path()
    if not path.exists():
        raise FileNotFoundError("No index for the current policies. Run: python -m claims.knowledge build")
    return InMemoryVectorStore.load(str(path), embeddings or default_embeddings())


def search(store: InMemoryVectorStore, question: str, k: int = 4) -> list[dict]:
    """Return the closest passages. A higher score means a closer match."""
    return [
        {**chunk.metadata, "text": chunk.page_content, "score": round(score, 3)}
        for chunk, score in store.similarity_search_with_score(question, k=k)
    ]
