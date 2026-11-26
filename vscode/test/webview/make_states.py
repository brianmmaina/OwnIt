"""Writes states.json for the webview harness (harness.html): the states the extension posts to each view, built
from the real CLI's output on the notes-app fixture (the same repo tests/test_flow.py drives).

Run from the repo root: python vscode/test/webview/make_states.py
"""

import contextlib
import html
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from explain import scoping, state  # noqa: E402
from explain.cli import main  # noqa: E402
from explain.gitops import GitRepo  # noqa: E402
from helpers import git, init_repo  # noqa: E402

FIXTURES = ROOT / "fixtures"
OUT = Path(__file__).with_name("states.json")

EXPLANATION = """Adds a `tags` field to `Note`, normalized to lowercase with duplicates dropped.

- `Note.tags` defaults to an empty list, so notes saved before this change still load.
- Tags are stripped and lowercased in `__post_init__`.

## What could break
- Code that builds `Note` positionally: `tags` is the last field, so it is safe.

## Notes
- notes/model.py:12: normalization happens once, at construction.
"""

CHAT = """Here is how a note gets its tags:

```mermaid
flowchart LR
  A[notes add --tag] --> B[split on commas]
  B --> C[Note.__post_init__]
  C --> D[(store)]
```

The split happens in `notes/cli.py`, before the model sees it."""


def run(*argv, stdin=None):
    out = io.StringIO()
    old = sys.stdin
    if stdin is not None:
        sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out):
            main([*argv, "--json"])
    finally:
        sys.stdin = old
    return json.loads(out.getvalue())


def md(text: str) -> str:
    """Enough Markdown for the harness: paragraphs, bullets and headings (the extension renders it properly)."""
    parts = []
    for block in text.strip().split("\n\n"):
        if block.startswith("## "):
            parts.append(f"<h2>{html.escape(block[3:])}</h2>")
        elif block.startswith("- "):
            items = "".join(f"<li>{html.escape(line[2:])}</li>" for line in block.splitlines())
            parts.append(f"<ul>{items}</ul>")
        else:
            parts.append(f"<p>{html.escape(block)}</p>")
    return "".join(parts)


def timeline(status: dict) -> list:
    events = []
    for row in status["history"]:
        label = f"#{row['step']} {row['subject']}"
        if row["verdict"] == "patch":
            events.append({"kind": "patch", "sha": row["commit"], "text": f"{label}: patched"})
        elif row["verdict"] == "approve" or row.get("on_b"):
            events.append({"kind": "approve", "sha": row["commit"], "text": f"{label}: approved"})
        else:
            events.append({"kind": "pending", "sha": row["commit"], "text": f"{label}: awaiting review"})
    return events


def requirements(ok=True):
    return [{"name": "Python 3.10+", "ok": True, "detail": "3.11", "fix": ""},
            {"name": "Git", "ok": True, "detail": "2.47", "fix": ""},
            {"name": "Claude Code", "ok": ok, "detail": "" if not ok else "2.1", "fix": "Install Claude Code",
             "install": "npm install -g @anthropic-ai/claude-code"}]


def build(repo: Path) -> dict:
    states = {}
    states["noRepo"] = {"commits": [{"type": "noRepo", "folder": "/tmp/not-a-repo"}, {"type": "empty", "pane": "review"}]}

    features = run("features")["features"]
    states["start"] = {"commits": [{"type": "start", "features": features, "profile": run("profile"),
                                    "config": run("config"), "current": None, "missing": [],
                                    "requirements": requirements()}, {"type": "empty", "pane": "review"}]}

    # A second feature still being planned: a draft plan, not seeded.
    run("start", "search")
    run("plan", "save", "--feature", "search", stdin=(FIXTURES / "plan.md").read_text(encoding="utf-8"))
    draft = run("plan", "show", "--feature", "search")
    states["planning"] = {"commits": [{"type": "planning", "feature": "search", "draft": draft, "running": True,
                                       "busy": False, "activity": "", "missing": []}, {"type": "empty", "pane": "review"}]}

    work = Path(state.shared_dir(GitRepo(str(repo)), "tags")) / state.WORKTREE_DIR

    def code(n):
        shutil.copytree(FIXTURES / "steps" / str(n), work, dirs_exist_ok=True)
        return run("commit", str(n), "-m", f"step {n}", "--feature", "tags")["commit"]

    c0 = code(0)
    run("explanation", c0, "--feature", "tags", stdin=EXPLANATION)
    run("verdict", c0, "approve", "--feature", "tags")
    c1 = code(1)
    run("explanation", c1, "--feature", "tags", stdin=EXPLANATION.replace("Adds a `tags` field", "Accepts --tag"))
    c2 = code(2)
    status = run("status", "--feature", "tags")
    commits = {"type": "state", "status": status, "selected": c1, "doomed": [], "allowRule": None}

    def review(sha):
        show = run("show", sha, "--feature", "tags")
        row = next(r for r in status["history"] if r["commit"] == sha)
        waiting = [r for r in status["pending"] if r["verdict"] is None]
        return {"pane": "review", "timeline": timeline(status), "drops": [], "type": "commit", "show": show,
                "html": md(show["explanation"]) if show["explanation"] else "",
                "brief": md(show["explanation"].split("\n\n")[0]) if show["explanation"] else "",
                "row": row, "isNext": sha == c1, "position": next((i + 1 for i, r in enumerate(waiting)
                                                                    if r["commit"] == sha), 0),
                "total": len(waiting), "read": [], "quizzing": False, "quizQuestions": show.get("quiz_questions"),
                "writer": None if row["explained"] else {"problem": None, "busy": True, "running": True},
                "testing": False}

    states["review"] = {"commits": [commits, review(c1)]}
    states["unexplained"] = {"commits": [commits, review(c2)]}
    states["approved"] = {"commits": [{**commits, "selected": c0}, review(c0)]}
    states["idle"] = {"commits": [{**commits, "selected": None},
                                  {"pane": "review", "type": "idle", "timeline": timeline(status),
                                   "progress": status["progress"], "coder": None, "interview": None,
                                   "steps": {r["commit"]: {"step": r["step"], "subject": r["subject"]}
                                             for r in status["history"]}, "busy": False, "running": True}]}

    messages = [{"role": "you", "text": "How do tags get from the command line into a note?"},
                {"role": "explainer", "text": CHAT, "html": md(CHAT.split("```")[0]) +
                 '<pre><code class="language-mermaid">' + html.escape(CHAT.split("```mermaid\n")[1].split("```")[0]) +
                 "</code></pre>" + md(CHAT.split("```")[-1])}]
    nav = {"general": [], "current": "tags", "features": [
        {"name": "tags", "current": True, "state": "review", "toReview": 2,
         "chats": [{"chat": "explainer", "title": "Explainer", "count": 1}]},
        {"name": "search", "current": False, "state": "planning", "toReview": 0, "chats": []}]}
    states["chat"] = {"chat": [{"type": "chat", "nav": nav, "viewing": {"kind": "feature", "feature": "tags"},
                                "title": "tags · Explainer", "liveChat": "explainer", "filters": True,
                                "steps": {r["commit"]: r["step"] for r in status["history"]}, "messages": messages,
                                "busy": False, "activity": "", "since": 0, "running": True, "draft": ""}]}

    states["settings"] = {"settings": [{"type": "settings", "config": run("config"), "profile": run("profile"),
                                        "core": "bundled, run by python3", "version": "0.1.1",
                                        "requirements": requirements(ok=False),
                                        "agent": {"command": "", "coderModel": "default", "explainerModel": "default",
                                                  "quizModel": "default"},
                                        "you": {"profile": "custom", "about": "", "detail": "standard",
                                                "familiarity": "familiar", "walkthrough": True, "fullInChat": True,
                                                "summaryStyle": "bullets"},
                                        "profiles": {"custom": {"detail": "standard", "familiarity": "familiar",
                                                                "label": "Custom"}}}]}
    return states


def main_() -> None:
    import os

    with tempfile.TemporaryDirectory() as tmp:
        repo = init_repo(Path(tmp) / "repo")
        shutil.copytree(FIXTURES / "notes-app", repo, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "notes app")
        (repo / ".explain").mkdir()
        (repo / ".explain" / "config.json").write_text(
            json.dumps({"integration_branch": "main", "max_unverified": 3, "require_quiz": False}))
        old = os.getcwd()
        os.chdir(repo)
        try:
            run("start", "tags")
            scoping.seed(state.shared_dir(GitRepo(str(repo)), "tags"), (FIXTURES / "plan.md").read_text(encoding="utf-8"))
            states = build(repo)
        finally:
            os.chdir(old)
    OUT.write_text(json.dumps(states, indent=1), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {', '.join(states)}")


if __name__ == "__main__":
    main_()
