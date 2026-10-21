from notes.model import Note
from notes.query import with_tag


def test_with_tag_uses_normalized_tags():
    notes = [Note(id=1, text="a", tags=["work"]), Note(id=2, text="b", tags=["home"])]
    assert [n.id for n in with_tag(notes, " WORK ")] == [1]


def test_with_tag_ignores_note_text():
    notes = [Note(id=1, text="homework", tags=[])]
    assert with_tag(notes, "work") == []
