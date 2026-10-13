"""plan.md parser, validation and revisions (FR-1, FR-2).
"""

from dataclasses import dataclass, field


@dataclass
class Step:
    number: int
    title: str
    intent: str
    touches: list[str] = field(default_factory=list)
    acceptance: str = ""
    depends_on: list[int] = field(default_factory=list)
    risk: str | None = None


def parse(text: str) -> list[Step]:
    """Parse plan.md; raise ExplainError(EXIT_USAGE) naming the first problem."""
    raise NotImplementedError


def revision(text: str) -> str:
    """sha256 of the plan text: the plan_rev recorded on every batch."""
    raise NotImplementedError
