"""JSON file storage.

Format v1: {"version": 1, "notes": [<note>, ...]}.
"""

import json
import os

from notes.model import Note

FORMAT_VERSION = 1
DEFAULT_PATH = os.path.join(os.path.expanduser("~"), ".notes.json")


def load(path: str) -> list[Note]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if data.get("version") != FORMAT_VERSION:
        raise ValueError(f"{path}: unsupported format version {data.get('version')!r}")
    return [Note.from_dict(item) for item in data["notes"]]


def save(path: str, notes: list[Note]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"version": FORMAT_VERSION, "notes": [n.to_dict() for n in notes]}, fh, indent=2)
    os.replace(tmp, path)


def next_id(notes: list[Note]) -> int:
    return max((n.id for n in notes), default=0) + 1
