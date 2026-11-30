"""The CLI's JSON against the types the extension reads it with (vscode/src/cli.ts), so the two can't drift apart.

The types are parsed from cli.ts itself: every field the extension declares without `?` must be in the core's
output. Optional fields and extra fields are fine (docs/CONTRACT.md: adding an optional field is not breaking).
"""

import contextlib
import io
import json
import re
from pathlib import Path

import pytest
from test_flow import (  # noqa: F401
    code_step,
    repo,  # noqa: F401 - fixture
    run,
)

import ownit
from ownit.cli import main

CLI_TS = Path(__file__).resolve().parents[1] / "vscode" / "src" / "cli.ts"


def _body(text: str, start: int) -> str:
    """The text between the `{` at `start` and its matching `}`."""
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start + 1:i]
    raise ValueError("unbalanced braces in cli.ts")


def required_fields(body: str) -> set[str]:
    """The top-level fields of a `{ ... }` type body that aren't optional (`name?:`)."""
    top, depth = [], 0
    for ch in body:
        depth += {"{": 1, "(": 1, "[": 1, "<": 1, "}": -1, ")": -1, "]": -1, ">": -1}.get(ch, 0)
        top.append(ch if depth == 0 else " ")
    flat = "".join(top)
    return set(re.findall(r"(?:^|[;{,\n])\s*([A-Za-z_]\w*)\s*:", flat))


def ts_types() -> dict[str, set[str]]:
    text = CLI_TS.read_text(encoding="utf-8")
    types = {}
    for m in re.finditer(r"export type (\w+) = (?:\([^)]*\) ?& ?)?\{", text):
        types[m.group(1)] = required_fields(_body(text, m.end() - 1))
    return types


TYPES = ts_types()


def assert_has(result: dict, type_name: str, where: str = ""):
    missing = TYPES[type_name] - set(result)
    assert not missing, f"{where or type_name}: the core's JSON lacks {sorted(missing)}, which cli.ts {type_name} needs"


def test_the_parser_reads_cli_ts():
    assert {"Status", "Show", "Row", "Entry", "Config", "Profile", "Draft", "QuizMisses", "FeatureInfo"} <= set(TYPES)
    assert {"pending", "history", "progress", "window"} <= TYPES["Status"]
    assert "tests_run" not in TYPES["Row"] and "on_b" not in TYPES["Row"]  # optional
    assert required_fields("a: { b: number; c?: string }; d?: number; e: string") == {"a", "e"}


def test_the_contract_version_matches():
    text = CLI_TS.read_text(encoding="utf-8")
    assert f"export const CONTRACT = {ownit.CONTRACT_VERSION};" in text
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        main(["--version", "--json"])  # read without an "ok" field (cli.ts coreVersion)
    version = json.loads(out.getvalue())
    assert version["contract"] == ownit.CONTRACT_VERSION and version["version"]


@pytest.fixture
def reviewed(repo):  # noqa: F811
    """Step #0 explained and approved, step #1 patched (an open entry), so status and show have content."""
    c0 = code_step(repo, 0)["commit"]
    run("explanation", c0, "--feature", "tags", stdin="Adds a tags field.\n\n## What could break\n- x\n\n## Notes\n")
    assert run("verdict", c0, "approve", "--feature", "tags")["ok"]
    c1 = code_step(repo, 1)["commit"]
    assert run("verdict", c1, "patch", "--note", "split on commas", "--feature", "tags")["ok"]
    return c0, c1


def test_status(reviewed):
    status = run("status", "--feature", "tags")
    assert_has(status, "Status")
    assert status["history"] and status["open"]
    for row in status["pending"] + status["history"]:
        assert_has(row, "Row", "status row")
    for entry in status["open"]:
        assert_has(entry, "Entry", "open entry")
    assert {"total", "on_b", "working_on", "skipped"} <= set(status["progress"])
    assert {"unreviewed", "ahead", "max"} <= set(status["window"])
    assert {"a", "b"} <= set(status["refs"])


def test_show(reviewed):
    c0, c1 = reviewed
    for sha in (c0, c1):
        show = run("show", sha, "--feature", "tags")
        assert_has(show, "Show", f"show {sha[:7]}")
        for f in show["files"]:
            assert {"path", "status", "added", "removed"} <= set(f)
        assert {"changed", "covering"} <= set(show["tests"])


def test_config_profile_features_and_plan(reviewed):
    assert_has(run("config"), "Config")
    assert_has(run("profile"), "Profile")
    features = run("features")["features"]
    assert features and all(not (TYPES["FeatureInfo"] - set(f)) for f in features)
    assert_has(run("plan", "show", "--feature", "tags"), "Draft")


def test_quiz_misses(reviewed):
    misses = run("quiz-misses", "--feature", "tags")
    assert_has(misses, "QuizMisses")


VSCODE = Path(__file__).resolve().parents[1] / "vscode"


def test_every_class_the_page_listens_on_is_one_it_draws():
    """A link whose class no template writes is a dead link (a rename once left "Try again" without its listener)."""
    js = (VSCODE / "media" / "views.js").read_text(encoding="utf-8")
    queried = set(re.findall(r'querySelector(?:All)?\(\s*["\']\.([A-Za-z][\w-]*)', js))
    assert len(queried) > 50
    drawn = [c for c in queried if re.search(
        r'(class(Name)?\s*=\s*["\'`][^"\'`>]*\b' + re.escape(c) + r'\b)|classList\.\w+\(["\']' + re.escape(c), js)]
    assert sorted(queried - set(drawn)) == []


def test_the_webviews_load_no_remote_images():
    """The chat draws markdown an agent wrote: an https image address would send its contents anywhere, unasked."""
    csp = re.search(r"`img-src ([^`]*)`", (VSCODE / "src" / "views.ts").read_text(encoding="utf-8"))
    assert csp and "http" not in csp[1]


def test_the_explainers_prompt_still_says_explain():
    text = (VSCODE / "src" / "core.ts").read_text(encoding="utf-8")
    assert "Explain at a normal depth." in text and "OwnIt at a normal depth" not in text
