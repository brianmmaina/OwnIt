import json

import pytest
from notes import store
from notes.model import Note


def test_missing_file_is_empty(tmp_path):
    assert store.load(str(tmp_path / "none.json")) == []


def test_save_then_load(tmp_path):
    path = str(tmp_path / "notes.json")
    notes = [Note(id=1, text="a", created=1.0)]
    store.save(path, notes)
    assert store.load(path) == notes


def test_unknown_version_is_refused(tmp_path):
    path = tmp_path / "notes.json"
    path.write_text(json.dumps({"version": 99, "notes": []}))
    with pytest.raises(ValueError):
        store.load(str(path))
