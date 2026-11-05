"""scoping.md: seed, entries, resolve, and the format round trip (docs/CONTRACT.md section 2)."""

from pathlib import Path

import pytest

from explain import scoping
from explain.errors import EXIT_USAGE, ExplainError

PLAN = (Path(__file__).resolve().parents[1] / "fixtures" / "plan.md").read_text(encoding="utf-8")
ME = "bmmaina@bu.edu"


@pytest.fixture
def shared(tmp_path):
    scoping.seed(str(tmp_path), PLAN)
    return str(tmp_path)


def test_seed_holds_the_plan_verbatim(shared):
    doc = scoping.read(shared)
    assert doc["title"] == "Tags for notes"
    assert doc["plan"] == PLAN
    assert doc["open"] == [] and doc["resolved"] == []


def test_seed_twice_is_refused(shared):
    with pytest.raises(ExplainError) as info:
        scoping.seed(shared, PLAN)
    assert info.value.code == EXIT_USAGE


def test_unseeded_feature_is_a_usage_error(tmp_path):
    with pytest.raises(ExplainError) as info:
        scoping.open_entries(str(tmp_path))
    assert info.value.code == EXIT_USAGE


def test_entries_get_increasing_ids(shared):
    assert scoping.add_entry(shared, "patch", "split on commas", ME, step=1, sha="3b248a58ad51") == "S1"
    assert scoping.add_entry(shared, "steer", "reuse query.with_tag", ME) == "S2"
    entries = scoping.open_entries(shared)
    assert [(e["id"], e["kind"], e["step"], e["sha"]) for e in entries] == [
        ("S1", "patch", 1, "3b248a5"),
        ("S2", "steer", None, None),
    ]
    assert entries[0]["note"] == "split on commas"


def test_resolve_moves_the_entry_and_ids_never_repeat(shared):
    scoping.add_entry(shared, "reject", "wrong design", ME, step=3, sha="def5678", reason="approach")
    scoping.resolve(shared, "S1", "9ab0cde123")
    doc = scoping.read(shared)
    assert doc["open"] == []
    assert doc["resolved"][0]["id"] == "S1" and doc["resolved"][0]["resolved_by"] == "9ab0cde"
    assert doc["resolved"][0]["reason"] == "approach"
    assert "### S1 reject #3 def5678 [approach] (" in Path(scoping.path(shared)).read_text(encoding="utf-8")
    assert scoping.add_entry(shared, "steer", "next", ME) == "S2"


def test_resolve_unknown_entry(shared):
    with pytest.raises(ExplainError) as info:
        scoping.resolve(shared, "S9", "abc")
    assert info.value.code == EXIT_USAGE


def test_round_trip(shared):
    scoping.add_entry(shared, "patch", "line one\nline two", ME, step=1, sha="aaaaaaa")
    scoping.add_entry(shared, "steer", "go", ME)
    scoping.add_entry(shared, "reject", "redo", ME, step=2, sha="ccccccc", reason="scope")
    scoping.resolve(shared, "S2", "bbbbbbb")
    text = Path(scoping.path(shared)).read_text(encoding="utf-8")
    assert scoping.render(scoping.parse(text)) == text
    assert scoping.open_entries(shared)[0]["note"] == "line one\nline two"


@pytest.mark.parametrize("kind,step", [("patch", None), ("steer", 2), ("approve", 1)])
def test_bad_entries_are_refused(shared, kind, step):
    with pytest.raises(ExplainError) as info:
        scoping.add_entry(shared, kind, "x", ME, step=step, sha="abc" if step is not None else None)
    assert info.value.code == EXIT_USAGE


def test_note_cannot_fake_a_heading(shared):
    with pytest.raises(ExplainError):
        scoping.add_entry(shared, "steer", "ok\n## Resolved", ME)


def test_hash_changes_with_the_file(shared):
    before = scoping.content_hash(shared)
    scoping.add_entry(shared, "steer", "x", ME)
    assert scoping.content_hash(shared) != before
