"""scoping.md: the coder's only input (docs/FLOW.md "scoping.md").

The core is the only writer, under lock.locked(): `explain seed` writes the
plan, and `explain verdict` / `explain steer` add entries. Agents only read it.

Entries have ids S1, S2, ... A commit that addresses one names it in a trailer:

    Explain-Step: #3
    Explain-Resolves: S3

When that commit is approved the entry moves from Open to Resolved. The coder
handles every open patch and reject before its next plan step; a steer applies
from then on and needs no commit of its own.

One render() writes the file and one parse() reads it back, so the format
below is the whole format:

    # Scoping: <plan title>

    ## Spec

    <the engineer's confirmed spec summary (grill-me Gate 1), verbatim; optional>

    ## Plan

    <plan.md, verbatim>

    ## Open

    ### S3 patch #3 abc1234 (bmmaina@bu.edu)
    <note>

    ## Resolved

    ### S1 reject #2 def5678 [approach] (bmmaina@bu.edu) -> 9ab0cde
    <note>
"""

import hashlib
import os
import re

from explain import lock
from explain.errors import EXIT_USAGE, ExplainError

KINDS = ("patch", "reject", "steer")
FILE = "scoping.md"
SPEC = "## Spec"
PLAN = "## Plan"
OPEN = "## Open"
RESOLVED = "## Resolved"

_TITLE = re.compile(r"^# Plan: (.+)$", re.MULTILINE)
_ENTRY = re.compile(
    r"^### (?P<id>S\d+) (?P<kind>patch|reject|steer)"
    r"(?: #(?P<step>\d+) (?P<sha>[0-9a-f]+))?(?: \[(?P<reason>[a-z-]+)\])? \((?P<by>[^)]+)\)"
    r"(?: -> (?P<resolved_by>[0-9a-f]+))?$"
)


def path(shared: str) -> str:
    return os.path.join(shared, FILE)


# --- the format ----------------------------------------------------------------


def _entries(block: str) -> list[dict]:
    entries, current = [], None
    for line in block.splitlines():
        match = _ENTRY.match(line)
        if match:
            current = {
                "id": match["id"],
                "kind": match["kind"],
                "step": int(match["step"]) if match["step"] else None,
                "sha": match["sha"],
                "reason": match["reason"],
                "by": match["by"],
                "resolved_by": match["resolved_by"],
                "note": [],
            }
            entries.append(current)
        elif current is not None:
            current["note"].append(line)
        elif line.strip():
            raise ExplainError(EXIT_USAGE, f"scoping.md: unexpected line {line!r}")
    for entry in entries:
        entry["note"] = "\n".join(entry["note"]).strip()
    return entries


def parse(text: str) -> dict:
    """{"title", "spec", "plan", "open": [entry], "resolved": [entry]}. "spec" is
    "" when the file has no Spec section (seeded from a plan alone)."""
    head, sep, rest = text.rpartition(f"\n{OPEN}\n")
    opened, sep2, resolved = rest.partition(f"\n{RESOLVED}\n")
    if not sep or not sep2:
        raise ExplainError(EXIT_USAGE, "scoping.md is missing its Open or Resolved section")
    title_line, _, body = head.partition("\n")
    body = body.strip("\n")
    spec = ""
    if body.startswith(SPEC + "\n") or body == SPEC:
        spec_part, sep3, body = body.partition(f"\n{PLAN}\n")
        if not sep3:
            raise ExplainError(EXIT_USAGE, "scoping.md has a Spec section but no Plan section after it")
        spec = spec_part.removeprefix(SPEC).strip("\n")
        body = PLAN + "\n" + body
    plan = body.strip().removeprefix(PLAN).strip("\n")
    return {
        "title": title_line.removeprefix("# Scoping: ").strip(),
        "spec": spec + "\n" if spec else "",
        "plan": plan + "\n",
        "open": _entries(opened),
        "resolved": _entries(resolved),
    }


def _heading(entry: dict) -> str:
    line = f"### {entry['id']} {entry['kind']}"
    if entry.get("step") is not None:
        line += f" #{entry['step']} {entry['sha']}"
    if entry.get("reason"):
        line += f" [{entry['reason']}]"
    line += f" ({entry['by']})"
    if entry.get("resolved_by"):
        line += f" -> {entry['resolved_by']}"
    return line


def render(doc: dict) -> str:
    parts = [f"# Scoping: {doc['title']}", ""]
    if doc.get("spec", "").strip():
        parts += [SPEC, "", doc["spec"].strip("\n"), ""]
    parts += [PLAN, "", doc["plan"].strip("\n"), "", OPEN, ""]
    for entry in doc["open"]:
        parts += [_heading(entry), entry["note"], ""]
    parts += [RESOLVED, ""]
    for entry in doc["resolved"]:
        parts += [_heading(entry), entry["note"], ""]
    return "\n".join(parts).rstrip("\n") + "\n"


# --- reading and writing -------------------------------------------------------


def read(shared: str) -> dict:
    try:
        with open(path(shared), encoding="utf-8") as fh:
            return parse(fh.read())
    except FileNotFoundError:
        raise ExplainError(EXIT_USAGE, "this feature has no scoping.md yet; run explain seed") from None


def _write(shared: str, doc: dict) -> None:
    lock.write_atomic(path(shared), render(doc))


def check_spec(spec_text: str) -> str:
    """The spec summary, stripped. Refuses a line that would read as one of
    scoping.md's own sections (## Plan / ## Open / ## Resolved)."""
    spec_text = spec_text.strip("\n")
    for line in spec_text.splitlines():
        if line.rstrip() in (SPEC, PLAN, OPEN, RESOLVED):
            raise ExplainError(EXIT_USAGE, f"the spec may not contain the line {line.rstrip()!r}; it is a scoping.md section")
    return spec_text


def seed(shared: str, plan_text: str, spec_text: str = "") -> str:
    """Write a fresh scoping.md: the engineer's confirmed spec summary (if any)
    and the approved plan, both verbatim. Refuses (EXIT_USAGE) when one exists.
    Returns its path."""
    match = _TITLE.search(plan_text)
    title = match[1].strip() if match else "untitled"
    spec_text = check_spec(spec_text)
    with lock.locked(shared):
        if os.path.exists(path(shared)):
            raise ExplainError(EXIT_USAGE, "scoping.md already exists; this feature is already seeded")
        _write(shared, {"title": title, "spec": spec_text, "plan": plan_text, "open": [], "resolved": []})
    return path(shared)


def _check_note(note: str) -> str:
    note = note.strip()
    if any(line.startswith("#") for line in note.splitlines()):
        raise ExplainError(EXIT_USAGE, "a note line may not start with '#' (it would read as a heading)")
    return note


def add_entry(shared: str, kind: str, note: str, by: str, step: int | None = None, sha: str | None = None,
              reason: str | None = None) -> str:
    """Append an entry to Open and return its id. patch and reject name the
    step and commit; steer names neither. reason: why (a reject's type)."""
    if kind not in KINDS:
        raise ExplainError(EXIT_USAGE, f"unknown entry kind {kind!r}")
    if (kind == "steer") != (step is None):
        raise ExplainError(EXIT_USAGE, "patch and reject name a step and commit; steer names neither")
    note = _check_note(note)
    with lock.locked(shared):
        doc = read(shared)
        numbers = [int(e["id"][1:]) for e in doc["open"] + doc["resolved"]]
        entry_id = f"S{max(numbers, default=0) + 1}"
        doc["open"].append({"id": entry_id, "kind": kind, "step": step, "sha": sha[:7] if sha else None,
                            "reason": reason, "by": by, "resolved_by": None, "note": note})
        _write(shared, doc)
    return entry_id


def resolve(shared: str, entry_id: str, sha: str) -> None:
    """Move an entry from Open to Resolved, naming the approved commit that resolved it."""
    with lock.locked(shared):
        doc = read(shared)
        entry = next((e for e in doc["open"] if e["id"] == entry_id), None)
        if entry is None:
            raise ExplainError(EXIT_USAGE, f"no open scoping entry {entry_id}")
        doc["open"].remove(entry)
        doc["resolved"].append({**entry, "resolved_by": sha[:7]})
        _write(shared, doc)


def open_entries(shared: str) -> list[dict]:
    """The Open entries in order: {"id", "kind", "step", "sha", "by", "note"}."""
    return read(shared)["open"]


def content_hash(shared: str) -> str:
    """sha256 of scoping.md, compared with `seen` by the PreToolUse hook."""
    with open(path(shared), "rb") as fh:
        return "sha256:" + hashlib.sha256(fh.read()).hexdigest()
