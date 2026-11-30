"""`ownit test <sha>`: run the project's tests at one commit, in a scratch copy (docs/FLOW.md card 6).

The explain agent runs it before it explains a commit, so "the tests pass" in an
explanation is something that was checked, not claimed. The commit is checked
out with `git worktree add --detach` in a temporary folder, the configured test
command runs there (`test_command`, else pytest when the repository looks like it
uses it), and the folder is removed again. Nothing in A's worktree or the main
checkout is touched.

The command is `test_command` if set, else guessed from the commit: `npm test`
(or pnpm / yarn) when package.json has a test script, `go test ./...`, `cargo
test`, or pytest with the project's own .venv Python (else the one running
ownit). The scratch copy gets a link to the checkout's node_modules, so the
project's installed packages are there.

The result is kept as tests/<sha>.json in the shared dir. `ran` is false when the
tests could not run at all (no command, a missing tool or package): that is not
a failure of the commit.

    {"ran": true, "passed": true, "exit_code": 0, "command": "npm test",
     "tail": "...last lines of output...", "seconds": 4.2, "t": "2026-11-05T10:00:00Z"}

`ownit test --here [paths]` is the coder's way to test before it commits: it runs the same command in A's
worktree (with `paths` appended for pytest, so a step can run only its own tests) and keeps the result as
tests/tree-<tree>.json, keyed by the tree `ownit commit` will record. When the explain agent then runs
`ownit test <sha>` and that commit's tree already passed there, the result is reused (`reused: true`) instead
of running the suite a second time. A different tree, a failure or a run that could not start is never reused.
`scope` lists the paths a narrowed run tested; it is absent for the whole suite. Only a whole-suite run is reused
for `ownit test <sha>`: after a narrowed one the suite runs again at the commit.

`ownit test <sha> --touched` is the review's run: the explain agent only reads the commit (a brief check), and
the panel runs this while the engineer reviews it. Only the test files for the files the commit touched run (see
touched_tests); with none, nothing runs and the record has `skipped: true`.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time

from ownit import commits, lock, state
from ownit.errors import utc_now
from ownit.gitops import GitRepo, git_common_dir

TESTS_DIR = "tests"
TAIL_LINES = 40
PYTEST_MARKERS = ("pytest.ini", "conftest.py", "tests", "test")
NO_COMMAND = "no test command found: set one in OwnIt Settings (Test command)"
# Output that means the tests never started: the runner itself is missing, or it found no test to run. Only what
# cannot also be a failure of the commit: "Cannot find module" or "command not found" somewhere in the output is
# what a commit that breaks an import prints too, and that must read as failed, not as "could not run". A missing
# command is exit code 127 (sh) or cmd.exe's one-line message.
COULD_NOT_RUN = re.compile(r"No module named '?pytest|no tests ran", re.IGNORECASE)
NO_SUCH_COMMAND = re.compile(r"is not recognized as an internal or external command", re.IGNORECASE)


def _path(repo: GitRepo, feature: str, sha: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), TESTS_DIR, f"{sha}.json")


def _checkout(repo: GitRepo) -> str:
    """The main checkout, where the project's packages are installed."""
    return os.path.dirname(git_common_dir(repo))


def _python(repo: GitRepo) -> str:
    """The project's own virtualenv Python if it has one, else the Python running ownit."""
    for venv in (".venv", "venv"):
        exe = os.path.join(_checkout(repo), venv, *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
        if os.path.exists(exe):
            return exe
    return sys.executable


def _has_xdist(python: str) -> bool:
    """Whether pytest-xdist is installed for `python`, so the suite can run on all cores (`-n auto`)."""
    if os.path.realpath(python) == os.path.realpath(sys.executable):
        try:  # "xdist.plugin", not just "xdist": a leftover empty xdist folder doesn't count
            return importlib.util.find_spec("xdist.plugin") is not None
        except ModuleNotFoundError:  # find_spec raises when the parent package "xdist" is missing
            return False
    try:
        return subprocess.run([python, "-c", "import xdist.plugin"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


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
        python = _python(repo)
        parallel = " -n auto" if _has_xdist(python) else ""  # the whole suite on every core: minutes become seconds
        return f'"{python}" -m pytest -q{parallel}'  # double quotes: both sh and cmd.exe read them
    return None


def _env(folder: str) -> dict:
    """The environment tests run in. CI=1: no watch mode. PYTHONPATH starts with `folder` (and its src/): the tests
    run with the main checkout's virtualenv, and a package installed there in editable mode (`pip install -e .`)
    points at the main checkout's files. Without this, `import pkg` in the scratch copy would load that code, not
    the commit under test."""
    roots = [folder] + ([os.path.join(folder, "src")] if os.path.isdir(os.path.join(folder, "src")) else [])
    inherited = [os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else []
    return {**os.environ, "CI": "1", "PYTHONPATH": os.pathsep.join(roots + inherited)}


def _tree_path(repo: GitRepo, feature: str, tree: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), TESTS_DIR, f"tree-{tree}.json")


def _save(repo: GitRepo, feature: str, path: str, record: dict) -> None:
    with lock.locked(state.shared_dir(repo, feature)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lock.write_atomic(path, json.dumps(record, indent=2))


def _record(command: str | None, exit_code: int | None, output: str, start: float) -> dict:
    lines = [line for line in output.splitlines() if line.strip()]
    missing = exit_code == 127 or (len(lines) <= 3 and NO_SUCH_COMMAND.search(output))  # nothing else was printed
    ran = exit_code is not None and not missing and not COULD_NOT_RUN.search(output)
    tail = "\n".join(output.rstrip().splitlines()[-TAIL_LINES:])
    return {"ran": ran, "passed": ran and exit_code == 0, "exit_code": exit_code, "command": command, "tail": tail,
            "seconds": round(time.monotonic() - start, 1), "t": utc_now()}


def run(repo: GitRepo, feature: str, sha: str, config: dict) -> dict:
    sha = commits.full_sha(repo, sha)
    command = command_for(repo, sha, config)
    earlier = lock.read_json(_tree_path(repo, feature, repo.out("rev-parse", f"{sha}^{{tree}}")))
    # Only a run of the whole suite: a narrowed one (`scope`) says nothing about the tests it left out, and the
    # coder chose which those were. run_touched reuses a narrowed run when it covered the files it needs.
    if (earlier and earlier.get("ran") and earlier.get("passed") and earlier.get("base_command") == command
            and "scope" not in earlier):
        record = {**earlier, "reused": True, "t": utc_now()}  # the coder ran these tests on this exact tree
    else:
        timeout = int(config.get("test_timeout") or 300)
        start = time.monotonic()
        exit_code, output = _run_in_scratch(repo, sha, command, timeout) if command else (None, NO_COMMAND)
        record = _record(command, exit_code, output, start)
    _save(repo, feature, _path(repo, feature, sha), record)
    return {"commit": sha, **record}


def touched_tests(repo: GitRepo, sha: str) -> list[str]:
    """The test files for what `sha` changed, as they are at `sha`: the tests it changed, the test file named after
    each changed module (`src/x/state.py` -> `test_state.py` / `state_test.py`, or `state.test.ts` / `.spec.js`),
    and the tests that call a function it changed. Empty when nothing it touched has a test."""
    from ownit import impact  # impact imports this module

    present = set(repo.out("ls-tree", "-r", "--name-only", sha).splitlines())
    found = impact.show_tests(repo, sha)
    names = {}
    for path in filter(_test_module, present):
        names.setdefault(path.rsplit("/", 1)[-1], []).append(path)
    for path in found["files"]:
        name = path.rsplit("/", 1)[-1]
        stem, _, ext = name.rpartition(".")
        if not stem or impact.is_test(path):
            continue
        for candidate in (f"test_{stem}.py", f"{stem}_test.py") if ext == "py" else (
                f"{stem}.test.{ext}", f"{stem}.spec.{ext}"):
            found["tests"].extend(names.get(candidate, []))
    return sorted(p for p in set(found["tests"]) if p in present and _test_module(p))


def _test_module(path: str) -> bool:
    """A file a test runner collects (not a helper or conftest.py next to the tests)."""
    return bool(re.search(r"(^|/)(test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(test|spec)\.[cm]?[jt]sx?)$", path))


def run_touched(repo: GitRepo, feature: str, sha: str, config: dict) -> dict:
    """`ownit test <sha> --touched`: the review's run, only the test files for what the commit touched (see
    touched_tests). A passing `--here` run on the same tree that covered them is reused; with no such tests the
    record says so (`skipped`) instead of running anything. Other test runners cannot be narrowed: they run whole,
    and only when a test file exists for the touched files."""
    sha = commits.full_sha(repo, sha)
    base = command_for(repo, sha, config)
    paths = touched_tests(repo, sha)
    if base and paths and "pytest" not in base:
        command = base
    elif base and paths:
        command = base + " " + " ".join(f'"{p}"' for p in paths)
    else:
        command = None
    earlier = lock.read_json(_tree_path(repo, feature, repo.out("rev-parse", f"{sha}^{{tree}}")))
    covered = earlier and earlier.get("ran") and earlier.get("passed") and earlier.get("base_command") == base and (
        "scope" not in earlier or set(paths) <= set(earlier["scope"]))
    if not base or not paths:
        record = {"ran": False, "passed": False, "skipped": bool(base), "exit_code": None, "command": None,
                  "tail": "No test covers the files this commit touched." if base else NO_COMMAND,
                  "seconds": 0, "t": utc_now()}
    elif covered:
        record = {**earlier, "reused": True, "t": utc_now()}  # the coder ran them on this exact tree
    else:
        timeout = int(config.get("test_timeout") or 300)
        start = time.monotonic()
        exit_code, output = _run_in_scratch(repo, sha, command, timeout)
        record = _record(command, exit_code, output, start)
    if "pytest" in (base or "") and paths:
        record["scope"] = paths
    record["touched"] = True
    _save(repo, feature, _path(repo, feature, sha), record)
    return {"commit": sha, **record}


def worktree_tree(work: GitRepo) -> str:
    """The tree `ownit commit` would record for A's worktree right now (`add -A` into a scratch index)."""
    index = os.path.abspath(os.path.join(work.path, work.out("rev-parse", "--git-path", "index")))
    fd, scratch = tempfile.mkstemp(prefix="ownit-index-")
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
    """`ownit test --here [paths]`: the coder's run in A's worktree before it commits (see the module doc)."""
    work = state.worktree(repo, feature)
    state.exclude_local_files(work)
    head = work.out("rev-parse", "HEAD")
    base = command_for(repo, head, config)
    command = base
    if base and paths and "pytest" in base:
        # Only named tests (file::test): one process is faster than starting a worker per core (-n 0 overrides
        # -n auto). Whole files keep -n auto: one end-to-end file (tests/test_flow.py) runs for minutes on one core.
        single = " -n auto" in base and all("::" in p for p in paths)
        command = base + (" -n 0" if single else "") + " " + " ".join(f'"{p}"' for p in paths)
    timeout = int(config.get("test_timeout") or 300)
    start = time.monotonic()
    exit_code, output = (None, NO_COMMAND)
    if command:
        try:
            proc = subprocess.run(command, shell=True, cwd=work.path, capture_output=True, text=True,
                                  timeout=timeout, encoding="utf-8", errors="replace", env=_env(work.path))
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
    scratch = tempfile.mkdtemp(prefix="ownit-test-")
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
                                  encoding="utf-8", errors="replace", env=_env(scratch))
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
