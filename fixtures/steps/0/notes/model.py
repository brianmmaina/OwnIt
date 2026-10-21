"""A single note."""

import time
from dataclasses import dataclass, field


def normalize_tag(tag: str) -> str:
    return tag.strip().lower()


def normalize_tags(tags: list[str]) -> list[str]:
    """Lowercase and strip; drop empties and duplicates; keep first-seen order."""
    result: list[str] = []
    for raw in tags:
        tag = normalize_tag(raw)
        if tag and tag not in result:
            result.append(tag)
    return result


@dataclass
class Note:
    id: int
    text: str
    created: float = field(default_factory=time.time)
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.tags = normalize_tags(self.tags)

    def to_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "created": self.created, "tags": self.tags}

    @classmethod
    def from_dict(cls, data: dict) -> "Note":
        return cls(id=data["id"], text=data["text"], created=data["created"], tags=data.get("tags", []))
