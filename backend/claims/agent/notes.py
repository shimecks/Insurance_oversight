"""Keeps the agent's notes to the handler out of the email. Plain code, because an instruction to an LLM can fail."""

import re

# Anything in square brackets is a note or a blank to fill in, apart from the claim ID. The last bracket may be missing.
NOTE = re.compile(r"\[(?!CLM-)([^\]]*)(?:\]|$)")


def split_notes(body: str) -> tuple[str, list[str]]:
    """The email without its bracketed notes, and the notes."""
    notes = [re.sub(r"^handler:\s*", "", " ".join(note.split()), flags=re.IGNORECASE) for note in NOTE.findall(body)]
    if not notes:
        return body, []
    clean = re.sub(r"[ \t]+([.,;:?!])", r"\1", NOTE.sub("", body))
    clean = "\n".join(re.sub(r"[ \t]{2,}", " ", line).rstrip() for line in clean.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", clean).strip(), notes


def find_notes(text: str) -> list[str]:
    """Bracketed notes still in a text, with their brackets."""
    return [match.group(0) for match in NOTE.finditer(text)]
