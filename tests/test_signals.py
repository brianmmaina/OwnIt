"""Ported from git-signoff scripts/tests/test_attest.py lines 340-375 @ c892880."""

from explain import signals as attest


def test_intensity_hints_blast_radius_and_renames():
    numstat = "\n".join(f"50\t0\tsrc/mod{i}.py" for i in range(6)) + "\n3\t2\tsrc/{old => new}/thing.py\n-\t-\timg.png\n"
    hints = attest.intensity_hints(numstat, "", [])
    assert hints["changed_files"] == 8
    assert hints["executable_files"] == 8
    assert hints["executable_lines_changed"] == 305
    assert "executable-blast-radius" in hints["tier2_triggers"]
    docs_only = attest.intensity_hints("500\t0\tREADME.md\n10\t0\tauth/README.md\n", "", [])
    assert docs_only["executable_lines_changed"] == 0
    assert docs_only["tier2_triggers"] == {}  # path tokens do not trigger on docs
    assert docs_only["components"] == [] and docs_only["skeptical_min_probes"] == 8


def test_intensity_hints_components_scale_the_skeptical_floor():
    """A bundled range is interviewed as the sum of its changes: the floor is
    max(8, 4 + 2 * components), a component being a directory with executable
    changes (root files count as their own; docs, tests, lockfiles do not)."""
    numstat = (
        "1\t1\tinit.py\n"
        "40\t2\tskills/git-signoff/attest.py\n"
        "5\t5\tskills/git-signoff/verify_signoff.py\n"
        "9\t0\tscripts/recover_notes.py\n"
        "3\t3\tverify/action.yml\n"
        "2\t2\t.github/workflows/tag.yml\n"
        "100\t0\tscripts/tests/test_attest.py\n"
        "200\t0\tdocs/attest-any-target.md\n"
        "0\t293\tLICENSE-SPEC\n"          # a license file, whatever its suffix, is not a component
        "4\t1\tCITATION.cff\n"
        "3\t3\tsite/index.html\n"
    )
    hints = attest.intensity_hints(numstat, "", [])
    assert hints["components"] == [".github/workflows", "init.py", "scripts", "skills/git-signoff", "verify"]
    assert hints["skeptical_min_probes"] == 4 + 2 * 5
    assert attest.skeptical_min_probes(0) == 8 and attest.skeptical_min_probes(2) == 8
    assert attest.skeptical_min_probes(3) == 10


# --- grade (new in Explain, sprint 2) -----------------------------------------


def test_grade_docs_and_tests_only_is_low():
    hints = attest.intensity_hints("20\t0\tREADME.md\n10\t2\ttests/test_cli.py\n", "", [])
    assert attest.grade(hints) == "low"


def test_grade_executable_change_is_normal():
    hints = attest.intensity_hints("12\t3\tnotes/cli.py\n5\t0\tREADME.md\n", "", [])
    assert attest.grade(hints) == "normal"
    assert attest.triggers(hints) == []


def test_grade_tier2_trigger_is_high():
    """FR-6: a migration, or ALTER TABLE in the diff, makes the batch high."""
    by_path = attest.intensity_hints("30\t0\tnotes/migrations/v1_to_v2.py\n", "", [])
    by_content = attest.intensity_hints("2\t0\tnotes/db.py\n", "+    cur.execute('ALTER TABLE notes ADD tags')\n", [])
    assert attest.grade(by_path) == attest.grade(by_content) == "high"
    assert attest.triggers(by_path) == ["schemas-migrations"]


def test_declared_risk_only_raises_the_grade():
    """CONTRACT section 1: a declared risk is a Tier-2 trigger; it never lowers a grade."""
    docs = attest.intensity_hints("20\t0\tREADME.md\n", "", [])
    assert attest.grade(docs, ["schema"]) == "high"
    assert attest.triggers(docs, ["schema", None]) == ["schemas-migrations"]
    migration = attest.intensity_hints("30\t0\tnotes/migrations/v1_to_v2.py\n", "", [])
    assert attest.grade(migration, []) == "high"


def test_every_plan_risk_maps_to_a_trigger():
    from explain import plan

    assert set(attest.RISK_TRIGGERS) == set(plan.RISKS)
