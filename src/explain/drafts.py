"""Planning a feature before the gate: the spec and plan grill-me writes, and
the list of features the Start flow offers to continue (docs/FLOW.md cards 1-3).

grill-me runs in a read-only session, so it hands both files to the core on
stdin (`explain spec`, `explain plan save`); the core writes them into the
feature's shared dir. Both are refused once the feature is seeded: after the
gate the plan is fixed and changes go through scoping.md entries.
"""

import os
from dataclasses import asdict

from explain import commits, lock, plan, scoping, state
from explain.errors import EXIT_USAGE, ExplainError
from explain.gitops import GitRepo, git_common_dir

SPEC_FILE = "spec.md"


def _started(shared: str) -> None:
    # checked before lock.locked, which creates the directory it locks
    if not os.path.isdir(shared):
        raise ExplainError(EXIT_USAGE, "no such feature; run explain start first")


def _unseeded(shared: str, what: str) -> None:
    if os.path.exists(scoping.path(shared)):
        raise ExplainError(EXIT_USAGE, f"this feature is already seeded; the {what} is fixed after the gate. "
                                       "Use a patch or steer instead.")


def save_plan(shared: str, text: str) -> dict:
    """Validate and store the draft plan.md. Returns {"path", "plan_rev", "steps"}."""
    steps = plan.parse(text)  # refuses an invalid plan before anything is written
    _started(shared)
    with lock.locked(shared):
        _unseeded(shared, "plan")
        target = os.path.join(shared, state.PLAN_FILE)
        lock.write_atomic(target, text if text.endswith("\n") else text + "\n")
    return {"path": target, "plan_rev": plan.revision(text), "steps": len(steps)}


def save_spec(shared: str, text: str) -> dict:
    """Store the engineer's confirmed spec summary (grill-me Gate 1)."""
    text = scoping.check_spec(text)
    if not text.strip():
        raise ExplainError(EXIT_USAGE, "the spec summary is empty")
    _started(shared)
    with lock.locked(shared):
        _unseeded(shared, "spec")
        target = os.path.join(shared, SPEC_FILE)
        lock.write_atomic(target, text + "\n")  # check_spec strips the trailing newlines
    return {"path": target}


def read_spec(shared: str) -> str:
    try:
        with open(os.path.join(shared, SPEC_FILE), encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return ""


def draft(shared: str) -> dict:
    """What the panel shows while planning: the draft plan's steps, or why it has none."""
    try:
        with open(os.path.join(shared, state.PLAN_FILE), encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        return {"plan": None, "spec": bool(read_spec(shared)), "error": None}
    try:
        steps = plan.parse(text)
    except ExplainError as exc:
        return {"plan": None, "spec": bool(read_spec(shared)), "error": str(exc)}
    title = scoping._TITLE.search(text)
    return {
        "plan": {
            "title": title[1].strip() if title else "untitled",
            "plan_rev": plan.revision(text),
            "steps": [asdict(s) for s in steps],
        },
        "spec": bool(read_spec(shared)),
        "error": None,
    }


def features(repo: GitRepo, config: dict) -> list[dict]:
    """Every feature started in this repo, newest first:
    {"name", "stage", "title"}. stage is planning (not seeded yet), coding, or done
    (every step approved)."""
    root = os.path.join(git_common_dir(repo), "explain")
    if not os.path.isdir(root):
        return []
    out = []
    for name in os.listdir(root):
        shared = os.path.join(root, name)
        if not (state.FEATURE_RE.match(name) and os.path.isfile(os.path.join(shared, state.TARGET_FILE))):
            continue
        title, stage = None, "planning"
        if os.path.exists(scoping.path(shared)):
            stage = "coding"
            try:
                title = scoping.read(shared)["title"]
                if commits.status(repo, name, config)["done"]:
                    stage = "done"
            except ExplainError:
                pass  # branches gone or files damaged: still listed, so the engineer can discard it
        else:
            title = (draft(shared).get("plan") or {}).get("title")
        out.append({"name": name, "stage": stage, "title": title,
                    "t": os.path.getmtime(os.path.join(shared, state.TARGET_FILE))})
    out.sort(key=lambda f: f["t"], reverse=True)
    for f in out:
        del f["t"]
    return out
