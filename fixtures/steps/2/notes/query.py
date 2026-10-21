"""Queries over a list of notes."""

from notes.model import Note, normalize_tag


def with_tag(notes: list[Note], tag: str) -> list[Note]:
    """Notes carrying `tag`, compared after the model's normalization."""
    wanted = normalize_tag(tag)
    return [note for note in notes if wanted in note.tags]
