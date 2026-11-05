"""engineer.md: what the explain agent has learned about the engineer, kept across features.

After each approval quiz and the signoff interview the agent notes what the
engineer showed: an area they hold solidly, one that is shaky, or a
misconception it caught. Later quizzes skip what is solid and aim at the rest.
One file per repository, at <git-common-dir>/explain/engineer.md, newest last:

    - shaky (tags, 2026-11-05): how load() treats a v1 file without "tags"

It holds what the engineer understands, never a rating of them; the oldest lines
drop off past MAX_LINES.
"""

import os
import re

from explain import lock
from explain.errors import EXIT_USAGE, ExplainError, utc_now
from explain.gitops import GitRepo, git_common_dir

KINDS = ("solid", "shaky", "misconception")
FILE = "engineer.md"
MAX_LINES = 60
_LINE = re.compile(r"^- (solid|shaky|misconception) \(([^,]+), ([0-9-]+)\): (.+)$")


def _dir(repo: GitRepo) -> str:
    return os.path.join(git_common_dir(repo), "explain")


def read(repo: GitRepo) -> list[dict]:
    try:
        with open(os.path.join(_dir(repo), FILE), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return []
    return [{"kind": m[1], "feature": m[2], "date": m[3], "text": m[4]} for m in map(_LINE.match, lines) if m]


def add(repo: GitRepo, feature: str, kind: str, text: str) -> dict:
    if kind not in KINDS:
        raise ExplainError(EXIT_USAGE, f"kind must be one of {', '.join(KINDS)}")
    text = " ".join(text.split())
    if not text:
        raise ExplainError(EXIT_USAGE, "the note is empty")
    entry = {"kind": kind, "feature": feature, "date": utc_now()[:10], "text": text}
    with lock.locked(_dir(repo)):
        entries = (read(repo) + [entry])[-MAX_LINES:]
        lock.write_atomic(os.path.join(_dir(repo), FILE), "# What the explainer knows about the engineer\n\n"
                          + "".join(f"- {e['kind']} ({e['feature']}, {e['date']}): {e['text']}\n" for e in entries))
    return entry
