from notes.model import Note


def test_round_trip():
    note = Note(id=1, text="hello", created=1.0)
    assert Note.from_dict(note.to_dict()) == note
