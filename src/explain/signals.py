"""Deterministic change signals: categorize a batch and grade its importance.

Where this fits: intensity_hints is S0 salvage. grade and triggers are S2
(Brian). When commit closes a batch it calls intensity_hints on the batch diff,
then grade/triggers with the steps' declared risks, and writes both into
batch_closed. window.may_start_next reads the grade (high -> window of 1).
"""

import os
import re

# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 523-640 @ c892880 ---
# --- science guard and intensity hints (SKILL.md Section 2) -------------------

# Content signals match added (+) diff lines only; file signals also match diff
# headers, so renames and deletions of e.g. notebooks still count.
SCIENCE_SIGNAL_PATTERNS: dict[str, re.Pattern] = {
    "scientific-imports": re.compile(
        r"^\+\s*(?:import|from)\s+(?:numpy|scipy|jax|torch|astropy|pandas|xarray)\b", re.MULTILINE
    ),
    "notebooks": re.compile(r"^(?:diff --git|\+\+\+|---) .*\.ipynb\b", re.MULTILINE),
    "rng-seeding": re.compile(r"^\+.*(?:\bseed\s*=|\.seed\(|default_rng|random_state\s*=|manual_seed)", re.MULTILINE),
    "units-or-constants": re.compile(
        r"^\+.*(?:\bhPa\b|\bkPa\b|\bkg/kg\b|\bkg[ /]?m(?:\^?-?[23]|²|³)?\b|\bm\s?s\^?-2\b|\bW[ /]?m-?2\b"
        r"|9\.80665|6\.674\d*e-11|1\.380649e-23|6\.02214)",
        re.MULTILINE,
    ),
    "solvers-integrators": re.compile(
        r"^\+.*(?:solve_ivp|odeint|scipy\.integrate|np\.linalg|scipy\.linalg|trapezoid\(|cumulative_trapezoid"
        r"|runge.?kutta|newton_krylov)",
        re.MULTILINE | re.IGNORECASE,
    ),
    "datasets-model-config": re.compile(
        r"^(?:diff --git|\+\+\+|---|\+).*(?:\.nc4?\b|netcdf|\.grib2?\b|\.zarr\b|to_zarr|open_zarr)",
        re.MULTILINE | re.IGNORECASE,
    ),
}


def detect_science_signals(diff: str) -> list[str]:
    """Names of science-guard signal categories present in a range diff, sorted."""
    return sorted(name for name, pattern in SCIENCE_SIGNAL_PATTERNS.items() if pattern.search(diff))


DOC_SUFFIXES = {".md", ".markdown", ".rst", ".txt", ".adoc", ".cff", ".html", ".css", ".svg"}
DOC_BASENAMES = {"LICENSE", "NOTICE", "CHANGELOG", "AUTHORS", "CODEOWNERS"}
DOC_BASENAME_PREFIXES = ("LICENSE", "NOTICE", "COPYING")  # LICENSE-APACHE, NOTICE.txt, COPYING.LESSER, ...
LOCKFILE_RE = re.compile(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|uv\.lock|Pipfile\.lock)$")
TEST_PATH_RE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*$|(_test|\.test|_spec|\.spec)\.[A-Za-z0-9]+$")

# Canonical High-Impact Tier 2 triggers (SKILL.md), by path and by content.
TIER2_PATH_TRIGGERS: tuple[tuple[str, re.Pattern], ...] = (
    ("security-auth", re.compile(r"(^|/)(auth|crypto|permissions)/", re.IGNORECASE)),
    ("schemas-migrations", re.compile(r"(^|/)migrations/|(^|/)schema\.sql$", re.IGNORECASE)),
    ("public-api-contracts", re.compile(r"\.proto$|(^|/)[^/]*(openapi|swagger)[^/]*\.(ya?ml|json)$", re.IGNORECASE)),
)
TIER2_CONTENT_TRIGGERS: tuple[tuple[str, re.Pattern], ...] = (
    ("schemas-migrations", re.compile(r"^\+.*\bALTER\s+TABLE\b", re.MULTILINE | re.IGNORECASE)),
)


def _is_doc_path(path: str) -> bool:
    name = os.path.basename(path)
    return (
        name in DOC_BASENAMES
        or name.startswith(DOC_BASENAME_PREFIXES)
        or os.path.splitext(name)[1].lower() in DOC_SUFFIXES
    )


def _is_test_path(path: str) -> bool:
    return bool(TEST_PATH_RE.search(path))


def intensity_hints(numstat: str, diff: str, science_signals: list[str]) -> dict:
    """Informative counts for the agent's intensity classification.

    The agent remains authoritative for classification; these numbers keep it
    from miscounting. `executable_lines_changed` excludes documentation,
    lockfiles, tests, and binary files (numstat `-`).
    """
    changed_files = 0
    executable_files = 0
    executable_lines = 0
    components: set[str] = set()
    tier2: dict[str, set[str]] = {}
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        # renames are reported as `old => new` or `{a => b}/c`; use the new name
        path = re.sub(r"\{[^{}]* => ([^{}]*)\}", r"\1", path)
        if " => " in path:
            path = path.split(" => ", 1)[1]
        changed_files += 1
        for name, pattern in TIER2_PATH_TRIGGERS:
            if pattern.search(path) and not _is_doc_path(path):
                tier2.setdefault(name, set()).add(path)
        if _is_doc_path(path) or _is_test_path(path) or LOCKFILE_RE.search(path):
            continue
        executable_files += 1
        # A component is a directory with executable changes (a root file is
        # its own component): the unit that fails, and reverts, on its own.
        components.add(os.path.dirname(path) or path)
        if added.isdigit() and deleted.isdigit():
            executable_lines += int(added) + int(deleted)
    for name, pattern in TIER2_CONTENT_TRIGGERS:
        if pattern.search(diff):
            tier2.setdefault(name, set()).add("<diff content>")
    if science_signals:
        tier2["scientific-computation"] = set(science_signals)
    if executable_files > 5 or executable_lines > 200:
        tier2["executable-blast-radius"] = {f"{executable_files} files / {executable_lines} lines"}
    return {
        "changed_files": changed_files,
        "executable_files": executable_files,
        "executable_lines_changed": executable_lines,
        "components": sorted(components),
        # Skeptical floor for expansive ranges (SKILL.md Section 2): eight
        # probes, plus two for every component beyond the second, so a range
        # that bundles several independently revertable changes is probed on
        # each of their failure modes rather than on a sample of them.
        "skeptical_min_probes": skeptical_min_probes(len(components)),
        "tier2_triggers": {name: sorted(paths) for name, paths in sorted(tier2.items())},
    }


def skeptical_min_probes(components: int) -> int:
    return max(8, 4 + 2 * components)
# --- end salvaged skills/git-signoff/attest.py 523-640 ---


# --- new in Explain (sprint 2) -------------------------------------------

GRADES = ("low", "normal", "high")

# A plan step's declared `risk:` and the Tier-2 trigger it stands for (docs/CONTRACT.md section 1).
RISK_TRIGGERS = {
    "auth": "security-auth",
    "schema": "schemas-migrations",
    "public-api": "public-api-contracts",
    "science": "scientific-computation",
    "blast-radius": "executable-blast-radius",
}


def triggers(hints: dict, declared: tuple[str, ...] | list[str] = ()) -> list[str]:
    """Tier-2 trigger names for a batch: those found in the diff plus those its steps declared."""
    found = set(hints["tier2_triggers"])
    found.update(RISK_TRIGGERS[risk] for risk in declared if risk)
    return sorted(found)


def grade(hints: dict, declared: tuple[str, ...] | list[str] = ()) -> str:
    """Map intensity_hints() and the batch's declared risks to a batch grade.

    Any Tier-2 trigger, found or declared -> "high" (window shrinks to 1, FR-6);
    no executable file changed (docs, tests, lockfiles only) -> "low"; else
    "normal". A declared risk can only raise the grade.
    """
    if triggers(hints, declared):
        return "high"
    # intensity_hints already left docs, tests, lockfiles and binaries out of executable_files
    if hints["executable_files"] == 0:
        return "low"
    return "normal"
