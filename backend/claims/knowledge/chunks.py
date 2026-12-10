"""Splits the policy documents into searchable chunks."""

from pathlib import Path

import yaml
from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

POLICIES_DIR = Path(__file__).parent / "policies"
CHUNK_SIZE = 1200  # characters; most sections fit in one chunk


def load_chunks() -> list[Document]:
    """One chunk per section. Each starts with its titles so it makes sense alone."""
    by_header = MarkdownHeaderTextSplitter([("##", "section")])
    by_size = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=150)

    chunks = []
    for path in sorted(POLICIES_DIR.glob("*.md")):
        _, front_matter, body = path.read_text(encoding="utf-8").split("---\n", 2)
        info = yaml.safe_load(front_matter)
        for part in by_size.split_documents(by_header.split_text(body)):
            section = part.metadata["section"]
            chunks.append(
                Document(
                    page_content=f"{info['title']}: {section}\n{part.page_content}",
                    metadata={
                        "source": path.name,
                        "section": section,
                        "approval": info["approval"],  # automatic, or handler for sensitive topics
                    },
                )
            )
    return chunks
