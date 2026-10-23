"""plan.md parsing, validation and revisions (docs/CONTRACT.md section 1)."""

from pathlib import Path

import pytest

from explain.errors import EXIT_USAGE, ExplainError
from explain.plan import Step, parse, revision

FIXTURE_PLAN = Path(__file__).resolve().parents[1] / "fixtures" / "plan.md"

GOOD = """# Plan: example

Free text before the first step is ignored.

## #0 First step
- intent: why it exists
- touches: a.py, tests/test_a.py
- acceptance: a reviewer can tell

## #1 Second step
- intent: builds on the first

- depends-on: #0
- risk: schema
"""


def rejects(text: str, *fragments: str) -> str:
    with pytest.raises(ExplainError) as info:
        parse(text)
    assert info.value.code == EXIT_USAGE
    message = str(info.value)
    for fragment in fragments:
        assert fragment in message, message
    return message


def test_parses_all_fields():
    """FR-2: every field in the contract table maps onto Step."""
    assert parse(GOOD) == [
        Step(number=0, title="First step", intent="why it exists", touches=["a.py", "tests/test_a.py"],
             acceptance="a reviewer can tell"),
        Step(number=1, title="Second step", intent="builds on the first", depends_on=[0], risk="schema"),
    ]


def test_fixture_plan_parses():
    """FR-1, FR-2: the reference plan grill-me is measured against is valid."""
    steps = parse(FIXTURE_PLAN.read_text(encoding="utf-8"))
    assert [s.number for s in steps] == [0, 1, 2, 3, 4, 5]
    assert steps[3].depends_on == [1, 2]
    assert steps[4].risk == "schema"
    assert steps[5].touches == ["README.md"]


def test_values_may_contain_colons():
    plan = "## #0 Retry\n- intent: retry: three times\n- acceptance: 5xx -> retry; 4xx: fail\n"
    assert parse(plan)[0].acceptance == "5xx -> retry; 4xx: fail"


def test_crlf_plan_parses():
    assert parse(GOOD.replace("\n", "\r\n")) == parse(GOOD)


def test_unicode_line_separator_stays_inside_a_value():
    """Only \\n, \\r\\n and \\r end a line; U+2028 in a value is kept, not split."""
    assert parse("## #0 A\n- intent: keep\u2028this together\n")[0].intent == "keep\u2028this together"


# --- the three rejections named in the FR-2 acceptance test --------------------


def test_rejects_missing_intent():
    """FR-2: a step without an intent is refused."""
    rejects("## #0 Only\n- touches: a.py\n", "step #0", "missing intent")


def test_rejects_empty_intent():
    rejects("## #0 Only\n- intent:\n", "step #0", "missing intent")


def test_rejects_unknown_dependency():
    """FR-2: depends-on naming a step that does not exist is refused."""
    rejects("## #0 A\n- intent: x\n- depends-on: #4\n", "step #0", "#4", "does not exist")


def test_rejects_cycle():
    """FR-2: a dependency cycle is refused, and the message shows the cycle."""
    plan = (
        "## #0 A\n- intent: x\n- depends-on: #2\n"
        "## #1 B\n- intent: x\n- depends-on: #0\n"
        "## #2 C\n- intent: x\n- depends-on: #1\n"
    )
    rejects(plan, "dependency cycle", "#0 -> #2 -> #1 -> #0")


# --- the rest of the contract's validation list --------------------------------


def test_rejects_self_dependency():
    rejects("## #0 A\n- intent: x\n- depends-on: #0\n", "depends on itself")


def test_forward_dependency_without_cycle_is_allowed():
    plan = "## #0 A\n- intent: x\n- depends-on: #1\n## #1 B\n- intent: y\n"
    assert parse(plan)[0].depends_on == [1]


def test_rejects_no_steps():
    rejects("# Plan\n\nJust prose.\n", "no steps")


@pytest.mark.parametrize("heading", ["## #0", "## 0 Title", "## Step 0", "##  #0 Title", "## #x Title", "## #\u0660 Arabic-Indic zero"])
def test_rejects_malformed_heading(heading):
    rejects(f"{heading}\n- intent: x\n", "line 1", "## #<n> <title>")


def test_rejects_numbering_that_does_not_start_at_zero():
    rejects("## #1 A\n- intent: x\n", "expected step #0, got #1")


def test_rejects_gap():
    rejects("## #0 A\n- intent: x\n## #2 B\n- intent: y\n", "line 3", "expected step #1, got #2")


def test_rejects_duplicate_number():
    rejects("## #0 A\n- intent: x\n## #0 B\n- intent: y\n", "expected step #1, got #0")


def test_rejects_unknown_key():
    rejects("## #0 A\n- intent: x\n- owner: brian\n", "step #0 (line 3)", "unknown key 'owner'")


def test_keys_are_case_sensitive():
    rejects("## #0 A\n- Intent: x\n", "unknown key 'Intent'")


def test_rejects_repeated_key():
    rejects("## #0 A\n- intent: x\n- intent: y\n", "step #0 (line 3)", "'intent' appears twice")


def test_rejects_unknown_risk():
    rejects("## #0 A\n- intent: x\n- risk: security\n", "unknown risk 'security'", "public-api")


def test_rejects_stray_prose_inside_a_step():
    rejects("## #0 A\n- intent: x\nsome prose the parser would drop\n", "step #0 (line 3)", "- <key>: <value>")


def test_rejects_non_ascii_digit_in_dependency():
    rejects("## #0 A\n- intent: x\n## #1 B\n- intent: y\n- depends-on: #\u0660\n", "depends-on entries look like #<n>")


def test_rejects_malformed_dependency():
    rejects("## #0 A\n- intent: x\n## #1 B\n- intent: y\n- depends-on: 0\n", "depends-on entries look like #<n>", "got '0'")


# --- revision ------------------------------------------------------------------


def test_revision_format():
    """FR-7: plan_rev is part of every batch fingerprint."""
    rev = revision(GOOD)
    assert rev.startswith("sha256:") and len(rev) == len("sha256:") + 64


def test_revision_ignores_line_endings():
    """NFR-4: the same plan has the same revision on Windows and Linux."""
    assert revision(GOOD) == revision(GOOD.replace("\n", "\r\n")) == revision(GOOD.replace("\n", "\r"))


def test_any_other_edit_is_a_new_revision():
    assert revision(GOOD) != revision(GOOD + " ")
    assert revision(GOOD) != revision(GOOD.replace("why it exists", "why it exist"))
