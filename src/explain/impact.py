"""`explain show <sha>`: one commit and what it touches, for the Review view.

Everything here is worked out from git and the plan, without a model:

- files     what the commit changed, with line counts
- symbols   the Python functions and classes whose lines changed (ast on the
            file at the commit), marked new or edited against the parent
- used_by   lines elsewhere in the commit's tree naming those symbols
            (`git grep -w`; a text match, so it can over- or under-report)
- tests     test files the commit changed, and other test files that name a
            changed symbol
- plan      the step's dependencies, the steps that depend on it, and changed
            files outside its `touches`

The explanation and its `## Notes` lines (`- path:line: text`) come from the
explain agent through `explain explanation`.
"""

import ast
import fnmatch
import re

from explain import commits, plan, quiz, scoping, state, testing
from explain.errors import ExplainError
from explain.gitops import GitRepo

MAX_SYMBOLS = 12
MAX_USES = 15
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_ACCEPTANCE = re.compile(r"^\W*(met|not met|unclear)\b[\s:.,-]*(.*)", re.IGNORECASE | re.DOTALL)
_NOTE = re.compile(r"^\s*[-*]\s+`?(?P<file>[^\s:`]+):(?P<line>\d+)`?\s*(?::|-|—)\s*(?P<text>.+)$")


def notes(explanation: str | None) -> list[dict]:
    """The `- path:line: text` lines under the explanation's `## Notes` heading."""
    if not explanation:
        return []
    _, found, rest = explanation.partition("## Notes")
    if not found:
        return []
    out = []
    for line in rest.splitlines():
        if line.startswith("## "):
            break
        match = _NOTE.match(line)
        if match:
            out.append({"file": match["file"], "line": int(match["line"]), "text": match["text"].strip()})
    return out


def acceptance(explanation: str | None) -> dict | None:
    """The `## Acceptance` section: {"verdict": "met" | "not met" | "unclear", "text"}."""
    if not explanation:
        return None
    _, found, rest = explanation.partition("## Acceptance")
    if not found:
        return None
    body = rest.split("\n## ", 1)[0].strip()
    match = _ACCEPTANCE.match(body)
    if not match:
        return {"verdict": "unclear", "text": body}
    return {"verdict": match[1].lower(), "text": body}


def is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith("tests/") or "/tests/" in path or name.startswith("test_") or name.endswith("_test.py")


def _files(repo: GitRepo, parent: str, sha: str) -> list[dict]:
    status = {}
    for line in repo.out("diff", "--name-status", "--no-renames", parent, sha).splitlines():
        kind, path = line.split("\t", 1)
        status[path] = {"A": "added", "D": "deleted"}.get(kind[0], "modified")
    out = []
    for line in repo.out("diff", "--numstat", "--no-renames", parent, sha).splitlines():
        added, removed, path = line.split("\t", 2)
        out.append({"path": path, "status": status.get(path, "modified"),
                    "added": int(added) if added.isdigit() else 0, "removed": int(removed) if removed.isdigit() else 0})
    return out


def _changed_lines(repo: GitRepo, parent: str, sha: str, path: str) -> list[tuple[int, int]]:
    """New-side line ranges the diff touches; a pure deletion counts as the line it was removed at."""
    ranges = []
    for line in repo.out("diff", "-U0", "--no-renames", parent, sha, "--", path).splitlines():
        match = _HUNK.match(line)
        if match:
            start, count = int(match[1]), int(match[2] if match[2] is not None else 1)
            ranges.append((start, start + max(count, 1) - 1))
    return ranges


def _defs(source: str) -> list[dict]:
    """Every function and class with its qualified name and line span."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    out = []

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                kind = "class" if isinstance(child, ast.ClassDef) else "function"
                out.append({"name": name, "short": child.name, "kind": kind,
                            "start": child.lineno, "end": child.end_lineno or child.lineno})
                walk(child, name + ".")

    walk(tree, "")
    return out


def _show(repo: GitRepo, sha: str, path: str) -> str | None:
    proc = repo.git("show", f"{sha}:{path}", check=False)
    return proc.stdout if proc.returncode == 0 else None


def _symbols(repo: GitRepo, parent: str, sha: str, files: list[dict]) -> list[dict]:
    out = []
    for f in files:
        if not f["path"].endswith(".py") or f["status"] == "deleted":
            continue
        defs = _defs(_show(repo, sha, f["path"]) or "")
        before = {d["name"] for d in _defs(_show(repo, parent, f["path"]) or "")}
        ranges = _changed_lines(repo, parent, sha, f["path"])
        hit = [d for d in defs if any(a <= d["end"] and d["start"] <= b for a, b in ranges)]
        # Keep the innermost: drop a class when one of its methods is what changed.
        hit = [d for d in hit if not any(o is not d and o["name"].startswith(d["name"] + ".") for o in hit)]
        for d in hit:
            out.append({"name": d["name"], "short": d["short"], "kind": d["kind"], "file": f["path"],
                        "line": d["start"], "end": d["end"], "change": "edited" if d["name"] in before else "new"})
    return out[:MAX_SYMBOLS]


def _uses(repo: GitRepo, sha: str, symbol: dict) -> list[dict]:
    if symbol["short"].startswith("__"):
        return []
    proc = repo.git("grep", "-n", "-w", "-I", symbol["short"], sha, "--", ".", check=False)
    out = []
    definition = re.compile(rf"^\s*(?:async\s+)?(?:def|class)\s+{re.escape(symbol['short'])}\b")
    for line in proc.stdout.splitlines():
        try:
            _rev, path, number, text = line.split(":", 3)
        except ValueError:
            continue
        number = int(number)
        own = path == symbol["file"] and symbol["line"] <= number <= symbol["end"]
        if own or definition.match(text):
            continue
        out.append({"symbol": symbol["name"], "file": path, "line": number, "text": text.strip()[:160]})
        if len(out) >= MAX_USES:
            break
    return out


def _touched(path: str, touches: list[str]) -> bool:
    return any(path == t or fnmatch.fnmatch(path, t) or (t.endswith("/") and path.startswith(t)) for t in touches)


def _plan(repo: GitRepo, feature: str, step_number: int | None, files: list[dict]) -> tuple[str | None, dict]:
    try:
        steps = plan.parse(scoping.read(state.shared_dir(repo, feature))["plan"])
    except ExplainError:
        return None, {}
    step = next((s for s in steps if s.number == step_number), None)
    if step is None:
        return None, {}
    return step.title, {
        "depends_on": step.depends_on,
        "needed_by": [s.number for s in steps if step.number in s.depends_on],
        "touches": step.touches,
        "outside_touches": [f["path"] for f in files if step.touches and not _touched(f["path"], step.touches)],
    }


def show_tests(repo: GitRepo, sha: str) -> dict:
    """The files `sha` changed (not deleted) and the tests among them or calling a function it changed."""
    sha = commits.full_sha(repo, sha)
    parent = repo.out("rev-parse", f"{sha}^")
    files = _files(repo, parent, sha)
    used_by = [use for s in _symbols(repo, parent, sha, files) for use in _uses(repo, sha, s)]
    kept = [f["path"] for f in files if f["status"] != "deleted"]
    return {"files": kept, "tests": [p for p in kept if is_test(p)] + [u["file"] for u in used_by if is_test(u["file"])]}


def show(repo: GitRepo, feature: str, sha: str) -> dict:
    sha = commits.full_sha(repo, sha)
    parent = repo.out("rev-parse", f"{sha}^")
    marks = commits.trailers(repo, sha)
    record = commits.read(repo, feature, sha)
    files = _files(repo, parent, sha)
    symbols = _symbols(repo, parent, sha, files)
    used_by = [use for s in symbols for use in _uses(repo, sha, s)]
    changed_tests = [f["path"] for f in files if is_test(f["path"])]
    covering = sorted({u["file"] for u in used_by if is_test(u["file"]) and u["file"] not in changed_tests})
    title, plan_facts = _plan(repo, feature, marks["step"], files)
    replaces = None
    if marks["resolves"]:
        try:
            doc = scoping.read(state.shared_dir(repo, feature))
            entry = next((e for e in doc["open"] + doc["resolved"] if e["id"] == marks["resolves"]), None)
        except ExplainError:
            entry = None
        if entry and entry["kind"] == "reject" and entry["sha"]:
            full = repo.git("rev-parse", "--verify", "-q", f"{entry['sha']}^{{commit}}", check=False).stdout.strip()
            replaces = {"commit": full or entry["sha"], "reason": entry.get("reason"), "note": entry["note"]}
    return {
        "commit": sha,
        "parent": parent,
        "subject": repo.out("log", "-1", "--format=%s", sha),
        **marks,
        "title": title,
        "explanation": record["explanation"],
        "notes": notes(record["explanation"]),
        "verdict": record["verdict"],
        "quiz": quiz.read(repo, feature, sha),
        "quiz_rounds": quiz.rounds(repo, feature, sha),  # the latest attempt's answers, also while it runs
        "tests_run": testing.read(repo, feature, sha),
        "acceptance": acceptance(record["explanation"]),
        "files": files,
        "symbols": [{k: v for k, v in s.items() if k != "short"} for s in symbols],
        "used_by": used_by,
        "tests": {"changed": changed_tests, "covering": covering},
        "plan": plan_facts,
        "replaces": replaces,
    }
