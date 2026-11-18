"""`explain test <sha>`: run the project's tests at one commit, in a scratch copy (docs/FLOW.md card 6).

The explain agent runs it before it explains a commit, so "the tests pass" in an
explanation is something that was checked, not claimed. The commit is checked
out with `git worktree add --detach` in a temporary folder, the configured test
command runs there (`test_command`, else pytest when the repository looks like it
uses it), and the folder is removed again. Nothing in A's worktree or the main
checkout is touched.

The command is `test_command` if set, else guessed from the commit: `npm test`
(or pnpm / yarn) when package.json has a test script, `go test ./...`, `cargo
test`, or pytest with the project's own .venv Python (else the one running
explain). The scratch copy gets a link to the checkout's node_modules, so the
project's installed packages are there.

The result is kept as tests/<sha>.json in the shared dir. `ran` is false when the
tests could not run at all (no command, a missing tool or package): that is not
a failure of the commit.

    {"ran": true, "passed": true, "exit_code": 0, "command": "npm test",
     "tail": "...last lines of output...", "seconds": 4.2, "t": "2026-11-05T10:00:00Z"}

`explain test --here [paths]` is the coder's way to test before it commits: it runs the same command in A's
worktree (with `paths` appended for pytest, so a step can run only its own tests) and keeps the result as
tests/tree-<tree>.json, keyed by the tree `explain commit` will record. When the explain agent then runs
`explain test <sha>` and that commit's tree already passed there, the result is reused (`reused: true`) instead
of running the suite a second time. A different tree, a failure or a run that could not start is never reused.
`scope` lists the paths a narrowed run tested; it is absent for the whole suite.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time

from explain import commits, lock, state
from explain.errors import utc_now
from explain.gitops import GitRepo, git_common_dir

TESTS_DIR = "tests"
TAIL_LINES = 40
PYTEST_MARKERS = ("pytest.ini", "conftest.py", "tests", "test")
NO_COMMAND = "no test command found: set one in Explain Settings (Test command)"
# Output that means the tests never started: a missing tool, package or test file.
COULD_NOT_RUN = re.compile(r"No module named '?pytest|command not found|is not recognized as an internal|"
                           r"Cannot find module|no tests ran", re.IGNORECASE)


def _path(repo: GitRepo, feature: str, sha: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), TESTS_DIR, f"{sha}.json")


def _checkout(repo: GitRepo) -> str:
    """The main checkout, where the project's packages are installed."""
    return os.path.dirname(git_common_dir(repo))


def _python(repo: GitRepo) -> str:
    """The project's own virtualenv Python if it has one, else the Python running explain."""
    for venv in (".venv", "venv"):
        exe = os.path.join(_checkout(repo), venv, *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
        if os.path.exists(exe):
            return exe
    return sys.executable


def command_for(repo: GitRepo, sha: str, config: dict) -> str | None:
    """The configured test command, else one guessed from the commit's files, else None."""
    if config.get("test_command"):
        return str(config["test_command"])
    names = set(repo.out("ls-tree", "--name-only", sha).split())
    if "package.json" in names:
        try:
            script = json.loads(repo.out("show", f"{sha}:package.json")).get("scripts", {}).get("test", "")
        except ValueError:
            script = ""
        if script and "no test specified" not in script:
            return "pnpm test" if "pnpm-lock.yaml" in names else "yarn test" if "yarn.lock" in names else "npm test"
    if "go.mod" in names:
        return "go test ./..."
    if "Cargo.toml" in names:
        return "cargo test"
    pyproject = repo.git("show", f"{sha}:pyproject.toml", check=False)
    if names & set(PYTEST_MARKERS) or (pyproject.returncode == 0 and "pytest" in pyproject.stdout):
        return f'"{_python(repo)}" -m pytest -q'  # double quotes: both sh and cmd.exe read them
    return None


def _tree_path(repo: GitRepo, feature: str, tree: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), TESTS_DIR, f"tree-{tree}.json")


def _save(repo: GitRepo, feature: str, path: str, record: dict) -> None:
    with lock.locked(state.shared_dir(repo, feature)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lock.write_atomic(path, json.dumps(record, indent=2))


def _record(command: str | None, exit_code: int | None, output: str, start: float) -> dict:
    ran = exit_code is not None and exit_code != 127 and not COULD_NOT_RUN.search(output)
    tail = "\n".join(output.rstrip().splitlines()[-TAIL_LINES:])
    return {"ran": ran, "passed": ran and exit_code == 0, "exit_code": exit_code, "command": command, "tail": tail,
            "seconds": round(time.monotonic() - start, 1), "t": utc_now()}


def run(repo: GitRepo, feature: str, sha: str, config: dict) -> dict:
    sha = commits.full_sha(repo, sha)
    command = command_for(repo, sha, config)
    earlier = lock.read_json(_tree_path(repo, feature, repo.out("rev-parse", f"{sha}^{{tree}}")))
    if earlier and earlier.get("ran") and earlier.get("passed") and earlier.get("base_command") == command:
        record = {**earlier, "reused": True, "t": utc_now()}  # the coder ran these tests on this exact tree
    else:
        timeout = int(config.get("test_timeout") or 300)
        start = time.monotonic()
        exit_code, output = _run_in_scratch(repo, sha, command, timeout) if command else (None, NO_COMMAND)
        record = _record(command, exit_code, output, start)
    _save(repo, feature, _path(repo, feature, sha), record)
    return {"commit": sha, **record}


def worktree_tree(work: GitRepo) -> str:
    """The tree `explain commit` would record for A's worktree right now (`add -A` into a scratch index)."""
    index = os.path.abspath(os.path.join(work.path, work.out("rev-parse", "--git-path", "index")))
    fd, scratch = tempfile.mkstemp(prefix="explain-index-")
    os.close(fd)
    try:
        if os.path.exists(index):
            with open(index, "rb") as src, open(scratch, "wb") as dst:
                dst.write(src.read())
        else:
            os.unlink(scratch)
        env = {"GIT_INDEX_FILE": scratch}
        work.git("add", "-A", env=env)
        return work.git("write-tree", env=env).stdout.strip()
    finally:
        if os.path.exists(scratch):
            os.unlink(scratch)


def run_here(repo: GitRepo, feature: str, config: dict, paths: list[str]) -> dict:
    """`explain test --here [paths]`: the coder's run in A's worktree before it commits (see the module doc)."""
    work = state.worktree(repo, feature)
    state.exclude_local_files(work)
    head = work.out("rev-parse", "HEAD")
    base = command_for(repo, head, config)
    command = base
    if base and paths and "pytest" in base:
        command = base + " " + " ".join(f'"{p}"' for p in paths)
    timeout = int(config.get("test_timeout") or 300)
    start = time.monotonic()
    exit_code, output = (None, NO_COMMAND)
    if command:
        try:
            proc = subprocess.run(command, shell=True, cwd=work.path, capture_output=True, text=True,
                                  timeout=timeout, encoding="utf-8", errors="replace", env={**os.environ, "CI": "1"})
            exit_code, output = proc.returncode, (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout if isinstance(exc.stdout, str) else "") + f"\nstopped after {timeout} s (test_timeout)"
    record = _record(command, exit_code, output, start)
    record["base_command"] = base
    if command != base:
        record["scope"] = list(paths)
    tree = worktree_tree(work)
    _save(repo, feature, _tree_path(repo, feature, tree), record)
    return {"tree": tree, **record}


def _run_in_scratch(repo: GitRepo, sha: str, command: str, timeout: int) -> tuple[int | None, str]:
    """Check the commit out in a temporary worktree (with the checkout's node_modules linked in), run the command
    there, and remove the worktree again. Exit code None: it timed out."""
    scratch = tempfile.mkdtemp(prefix="explain-test-")
    modules = os.path.join(scratch, "node_modules")
    try:
        repo.git("worktree", "add", "-q", "--detach", scratch, sha)
        if os.path.isdir(os.path.join(_checkout(repo), "node_modules")) and not os.path.exists(modules):
            try:
                os.symlink(os.path.join(_checkout(repo), "node_modules"), modules, target_is_directory=True)
            except OSError:
                pass  # e.g. Windows without symlink rights: the tests run without the installed packages
        try:
            proc = subprocess.run(command, shell=True, cwd=scratch, capture_output=True, text=True, timeout=timeout,
                                  encoding="utf-8", errors="replace", env={**os.environ, "CI": "1"})  # CI: no watch mode
            return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout if isinstance(exc.stdout, str) else ""
            return None, output + f"\nstopped after {timeout} s (test_timeout)"
    finally:
        if os.path.islink(modules):
            os.unlink(modules)  # the link only, never the checkout's packages
        repo.git("worktree", "remove", "--force", scratch, check=False)
        repo.git("worktree", "prune", check=False)


def read(repo: GitRepo, feature: str, sha: str) -> dict | None:
    return lock.read_json(_path(repo, feature, sha))
