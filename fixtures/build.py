"""Build the fixture repository: the notes app on `main`, then the scripted
coder's steps on `explain/work/tags`.

    python fixtures/build.py DEST            # base + all six steps
    python fixtures/build.py DEST --steps 0  # base only (for grill-me runs)
    python fixtures/build.py DEST --steps 4  # base + steps #0..#3

Step N copies fixtures/steps/N/ over the tree and commits it with the plan's
step title and an `Explain-Step: #N` trailer, as the explain-code skill will
(FR-3). Author, committer and dates are fixed, so the same arguments always
give the same commit SHAs.

Where this fits: S0. Every Friday demo runs against this repo (seeds and
batches in fixtures/README.md). The S2 demo test drives these same steps
through `explain next` / `commit` / `verdict`, one step at a time.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "notes-app")
STEPS = os.path.join(HERE, "steps")
PLAN = os.path.join(HERE, "plan.md")
SESSION = "tags"
WORK_BRANCH = f"explain/work/{SESSION}"
STEP_HEADING = re.compile(r"^## #(\d+) (.+)$", re.MULTILINE)
IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc")


def step_titles() -> dict[int, str]:
    with open(PLAN, encoding="utf-8") as fh:
        return {int(n): title.strip() for n, title in STEP_HEADING.findall(fh.read())}


def _git(dest: str, *args: str, when: int = 0) -> str:
    stamp = f"2026-10-19T12:{when:02d}:00Z"
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_AUTHOR_NAME": "Fixture Coder",
        "GIT_AUTHOR_EMAIL": "coder@fixture.invalid",
        "GIT_COMMITTER_NAME": "Fixture Coder",
        "GIT_COMMITTER_EMAIL": "coder@fixture.invalid",
        "GIT_AUTHOR_DATE": stamp,
        "GIT_COMMITTER_DATE": stamp,
    }
    proc = subprocess.run(["git", *args], cwd=dest, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _commit(dest: str, message: str, when: int) -> str:
    _git(dest, "add", "-A")
    _git(dest, "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "commit", "-q", "-m", message, when=when)
    return _git(dest, "rev-parse", "HEAD")


def build(dest: str, steps: int | None = None) -> list[str]:
    """Create the repo at `dest`; return [base, step #0, step #1, ...] commit SHAs."""
    titles = step_titles()
    count = len(titles) if steps is None else steps
    if not 0 <= count <= len(titles):
        raise ValueError(f"steps must be between 0 and {len(titles)}, got {count}")
    if os.path.exists(dest) and os.listdir(dest):
        raise ValueError(f"{dest} exists and is not empty")
    shutil.copytree(APP, dest, ignore=IGNORE, dirs_exist_ok=True)
    shutil.copy(PLAN, os.path.join(dest, "plan.md"))
    _git(dest, "init", "-q", "-b", "main")
    commits = [_commit(dest, "base: notes app and the tags plan", when=0)]
    _git(dest, "checkout", "-q", "-b", WORK_BRANCH)
    for n in range(count):
        shutil.copytree(os.path.join(STEPS, str(n)), dest, ignore=IGNORE, dirs_exist_ok=True)
        commits.append(_commit(dest, f"{titles[n]}\n\nExplain-Step: #{n}", when=n + 1))
    return commits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dest")
    parser.add_argument("--steps", type=int, default=None, help="how many steps to commit (default: all)")
    args = parser.parse_args(argv)
    try:
        commits = build(args.dest, args.steps)
    except (ValueError, RuntimeError) as exc:
        print(f"build.py: {exc}", file=sys.stderr)
        return 2
    print(f"{args.dest}: base {commits[0][:7]} on main, {len(commits) - 1} step(s) on {WORK_BRANCH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
