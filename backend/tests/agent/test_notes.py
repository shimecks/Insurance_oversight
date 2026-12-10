import pytest

from claims.agent.notes import find_notes, split_notes


@pytest.mark.parametrize("body, email, notes", [
    ("Dear Sam,\n\nAll is well.", "Dear Sam,\n\nAll is well.", []),
    ("Dear Sam,\n\n[Handler: confirm the date.]\n\nCarla", "Dear Sam,\n\nCarla", ["confirm the date."]),
    ("We will pay on [insert date].", "We will pay on.", ["insert date"]),
    ("Thanks.\n[Handler: one\ntwo]\nCarla [note", "Thanks.\n\nCarla", ["one two", "note"]),
    ("About [CLM-2026-00012].", "About [CLM-2026-00012].", []),
])
def test_notes_are_taken_out_of_the_email(body, email, notes):
    assert split_notes(body) == (email, notes)


def test_a_note_with_no_closing_bracket_is_found():
    assert find_notes("Dear Sam, [Handler: check this") == ["[Handler: check this"]
