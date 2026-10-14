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
