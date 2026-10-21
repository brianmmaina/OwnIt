from notes.model import Note


def test_round_trip():
    note = Note(id=1, text="hello", created=1.0, tags=["a"])
    assert Note.from_dict(note.to_dict()) == note


def test_tags_are_normalized():
    assert Note(id=1, text="x", tags=[" Work", "work", "", "Home"]).tags == ["work", "home"]


def test_notes_from_before_tags_have_none():
    assert Note.from_dict({"id": 1, "text": "x", "created": 1.0}).tags == []
