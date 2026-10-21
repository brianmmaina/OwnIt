"""A single note."""

import time
from dataclasses import dataclass, field


@dataclass
class Note:
    id: int
    text: str
    created: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "created": self.created}

    @classmethod
    def from_dict(cls, data: dict) -> "Note":
        return cls(id=data["id"], text=data["text"], created=data["created"])
