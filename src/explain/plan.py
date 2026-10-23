"""plan.md parser, validation and revisions (FR-1, FR-2).

The format is fixed in docs/CONTRACT.md section 1. Every problem is an
ExplainError(EXIT_USAGE) whose message names the line, the step and what is
wrong, so grill-me can fix its own output from `explain plan check`.

Where this fits: S1 (Brian). `explain plan check` and `plan rev` call parse and
revision. In S2, `next` uses the parsed steps to pick the next step whose
dependencies are done, and commit passes the steps' declared risks to
signals.grade. revision() is the plan_rev inside every batch fingerprint.
"""

import hashlib
import re
from dataclasses import dataclass, field

from explain.errors import EXIT_USAGE, ExplainError

KEYS = ("intent", "touches", "acceptance", "depends-on", "risk")
RISKS = ("auth", "schema", "public-api", "science", "blast-radius")

# The whole grammar; see fixtures/plan.md for a full example.
_HEADING = re.compile(r"^## #([0-9]+)[ \t]+(\S.*?)\s*$")
_FIELD = re.compile(r"^- ([^:\s]+):[ \t]*(.*?)\s*$")
_STEP_REF = re.compile(r"^#([0-9]+)$")


@dataclass
class Step:
    number: int
    title: str
    intent: str
    touches: list[str] = field(default_factory=list)
    acceptance: str = ""
    depends_on: list[int] = field(default_factory=list)
    risk: str | None = None


def _fail(message: str) -> ExplainError:
    return ExplainError(EXIT_USAGE, f"plan.md: {message}")


def _split_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _finish(number: int, title: str, line: int, fields: dict[str, tuple[int, str]]) -> Step:
    """Build one Step from its `- key: value` fields, checking each value."""
    where = f"step #{number} (line {line})"
    intent = fields.get("intent", (line, ""))[1]
    if not intent:
        raise _fail(f"{where}: missing intent")
    risk = None
    if "risk" in fields:
        at, risk = fields["risk"]
        if risk not in RISKS:
            raise _fail(f"step #{number} (line {at}): unknown risk {risk!r}; use one of {', '.join(RISKS)}")
    depends_on = []
    if "depends-on" in fields:
        at, value = fields["depends-on"]
        for ref in _split_list(value):
            match = _STEP_REF.match(ref)
            if not match:
                raise _fail(f"step #{number} (line {at}): depends-on entries look like #<n>, e.g. #2; got {ref!r}")
            depends_on.append(int(match.group(1)))
    return Step(
        number=number,
        title=title,
        intent=intent,
        touches=_split_list(fields["touches"][1]) if "touches" in fields else [],
        acceptance=fields.get("acceptance", (line, ""))[1],
        depends_on=depends_on,
        risk=risk,
    )


def _check_dependencies(steps: list[Step]) -> None:
    """Every depends-on names another existing step, and there is no cycle."""
    numbers = {step.number for step in steps}
    for step in steps:
        for dep in step.depends_on:
            if dep == step.number:
                raise _fail(f"step #{step.number}: depends on itself")
            if dep not in numbers:
                raise _fail(f"step #{step.number}: depends on #{dep}, which does not exist")

    graph = {step.number: step.depends_on for step in steps}
    done: set[int] = set()
    for start in graph:
        if start in done:
            continue
        # iterative depth-first search; `path` is the chain currently being explored
        path, on_path, stack = [], set(), [(start, iter(graph[start]))]
        path.append(start)
        on_path.add(start)
        while stack:
            node, deps = stack[-1]
            dep = next(deps, None)
            if dep is None:
                stack.pop()
                path.pop()
                on_path.discard(node)
                done.add(node)
            elif dep in on_path:
                cycle = path[path.index(dep):] + [dep]
                raise _fail("dependency cycle " + " -> ".join(f"#{n}" for n in cycle))
            elif dep not in done:
                stack.append((dep, iter(graph[dep])))
                path.append(dep)
                on_path.add(dep)


def parse(text: str) -> list[Step]:
    """Parse plan.md; raise ExplainError(EXIT_USAGE) naming the first problem."""
    steps: list[Step] = []
    current: tuple[int, str, int] | None = None  # (number, title, heading line)
    fields: dict[str, tuple[int, str]] = {}

    # split on newlines only: str.splitlines() also breaks on characters like
    # U+2028, which can appear inside a value
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for lineno, raw in enumerate(lines, start=1):
        line = raw.rstrip()
        if line.startswith("## "):
            if current is not None:
                steps.append(_finish(*current, fields))
            match = _HEADING.match(line)
            if not match:
                raise _fail(f"line {lineno}: step headings look like '## #<n> <title>', got {line!r}")
            number, title = int(match.group(1)), match.group(2)
            expected = len(steps)
            if number != expected:
                raise _fail(f"line {lineno}: expected step #{expected}, got #{number} (steps run #0, #1, ... in order)")
            current, fields = (number, title, lineno), {}
            continue
        if current is None or not line:
            continue  # free text before the first step, and blank lines, are ignored
        match = _FIELD.match(line)
        if not match:
            raise _fail(f"step #{current[0]} (line {lineno}): expected '- <key>: <value>', got {line!r}")
        key, value = match.group(1), match.group(2)
        if key not in KEYS:
            raise _fail(f"step #{current[0]} (line {lineno}): unknown key {key!r}; use one of {', '.join(KEYS)}")
        if key in fields:
            raise _fail(f"step #{current[0]} (line {lineno}): {key!r} appears twice")
        fields[key] = (lineno, value)

    if current is not None:
        steps.append(_finish(*current, fields))
    if not steps:
        raise _fail("no steps; a step starts with a heading like '## #0 <title>'")
    _check_dependencies(steps)
    return steps


def revision(text: str) -> str:
    """sha256 of the plan text: the plan_rev recorded on every batch.

    Line endings are normalized to LF first, so a checkout with CRLF endings
    (Windows, core.autocrlf) has the same revision as one with LF.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()
