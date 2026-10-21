"""JSON file storage.

Format v2: {"version": 2, "notes": [<note with tags>, ...]}. Version 1 files
are migrated when loaded and written back as version 2 on the next save.
"""

import json
import os

from notes.migrations import v1_to_v2
from notes.model import Note

FORMAT_VERSION = 2
DEFAULT_PATH = os.path.join(os.path.expanduser("~"), ".notes", "notes.json")


def load(path: str) -> list[Note]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if data.get("version") == 1:
        data = v1_to_v2.migrate(data)
    if data.get("version") != FORMAT_VERSION:
        raise ValueError(f"{path}: unsupported format version {data.get('version')!r}")
    return [Note.from_dict(item) for item in data["notes"]]


def save(path: str, notes: list[Note]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"version": FORMAT_VERSION, "notes": [n.to_dict() for n in notes]}, fh, indent=2)
    os.replace(tmp, path)


def next_id(notes: list[Note]) -> int:
    return max((n.id for n in notes), default=0) + 1
