"""Domain profiles (software-general, domain-science) read by grill-me and the explainer."""

import hashlib
import os
import re
from dataclasses import dataclass
from typing import Mapping

from explain.errors import EXIT_PROFILE, ExplainError

PROFILES_DIR = os.path.join(os.path.dirname(__file__), "profiles")


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 428-520 @ c892880 (paths and env var renamed to .explain / EXPLAIN_PROFILE_FILE) ---
PROFILE_ENV_VAR = "EXPLAIN_PROFILE_FILE"
REPO_PROFILE_RELPATH = os.path.join(".explain", "profile.md")
EMBEDDED_PROFILE_ID = "software-general"

SOURCE_ENV_OVERRIDE = "env-override"
SOURCE_REPO_LOCAL = "repo-local"
SOURCE_EMBEDDED = "embedded-default"

_BEGIN_MARKER = b"INTERVIEW-PROFILE:BEGIN"
_END_MARKER = b"INTERVIEW-PROFILE:END"
_PROFILE_ID_RE = re.compile(rb"^Profile-ID:[ \t]*([a-z0-9-]+)[ \t]*$", re.MULTILINE)


@dataclass
class ProfileResolution:
    """``digest`` is the 12-hex prefix written as ``/sha256:<digest>`` in the
    ``interview=`` token; None exactly when the embedded default is active.
    ``fallback_reason`` is set when a file-sourced profile was malformed and
    therefore announced-and-ignored in favor of the embedded default."""

    source: str
    path: str | None
    profile_id: str
    digest: str | None
    fallback_reason: str | None = None


def profile_block_digest(data: bytes) -> str:
    """12-hex digest prefix of the delimited profile block.

    Byte-equivalent to the historical pipeline
    ``sed -n '/INTERVIEW-PROFILE:BEGIN/,/INTERVIEW-PROFILE:END/p' | sha256sum | cut -c1-12``,
    including sed's range semantics (the end pattern is not tested on the line
    that opened the range, and an unclosed range runs to EOF). Pinned by the
    digest-parity test so file-sourced profile digests never change meaning.
    """
    selected = []
    in_range = False
    for line in data.splitlines(keepends=True):
        if in_range:
            selected.append(line)
            if _END_MARKER in line:
                in_range = False
        elif _BEGIN_MARKER in line:
            selected.append(line)
            in_range = True
    return hashlib.sha256(b"".join(selected)).hexdigest()[:12]


def _validate_profile(data: bytes) -> tuple[str | None, str | None]:
    begins = data.count(_BEGIN_MARKER)
    ends = data.count(_END_MARKER)
    if begins != 1 or ends != 1:
        return None, (
            f"expected exactly one delimited INTERVIEW-PROFILE block, found {begins} BEGIN / {ends} END marker(s)"
        )
    start = data.index(_BEGIN_MARKER)
    end = data.index(_END_MARKER)
    if end < start:
        return None, "INTERVIEW-PROFILE:END marker precedes BEGIN marker"
    m = _PROFILE_ID_RE.search(data, start, end)
    if not m:
        return None, "missing or malformed Profile-ID line inside the profile block"
    return m.group(1).decode("ascii"), None


def _embedded(fallback_reason: str | None = None) -> ProfileResolution:
    return ProfileResolution(SOURCE_EMBEDDED, None, EMBEDDED_PROFILE_ID, None, fallback_reason)


def _resolve_file(path: str, source: str) -> ProfileResolution:
    with open(path, "rb") as f:
        data = f.read()
    profile_id, reason = _validate_profile(data)
    if profile_id is None:
        return _embedded(f"malformed profile at {path} ({reason}); using embedded default")
    return ProfileResolution(source, path, profile_id, profile_block_digest(data))


def resolve_profile(root: str, env: Mapping[str, str] | None = None) -> ProfileResolution:
    """EXPLAIN_PROFILE_FILE (unreadable → exit 5, never a fallback) →
    <root>/.explain/profile.md → embedded default."""
    environ = os.environ if env is None else env
    override = (environ.get(PROFILE_ENV_VAR) or "").strip()
    if override:
        expanded = os.path.expanduser(override)
        if not (os.path.isfile(expanded) and os.access(expanded, os.R_OK)):
            raise ExplainError(EXIT_PROFILE, f"{PROFILE_ENV_VAR} is set but unreadable: {override}. Aborting.")
        return _resolve_file(expanded, SOURCE_ENV_OVERRIDE)
    repo_local = os.path.join(root, REPO_PROFILE_RELPATH)
    if os.path.isfile(repo_local) and os.access(repo_local, os.R_OK):
        return _resolve_file(repo_local, SOURCE_REPO_LOCAL)
    return _embedded()
# --- end salvaged skills/git-signoff/attest.py 428-520 ---


# --- choosing a profile (the Start flow, first use in a repo) -------------------

# One line each, shown to the engineer when they pick. Keep in step with the profile files.
CHOICES = {
    "software-general": (
        "General software: probes algorithmic complexity, data-structure invariants, API contracts and "
        "backward compatibility. Pick it for apps, tools and libraries."
    ),
    "domain-science": (
        "Research code: probes units, numerical stability, statistical validity, uncertainty and "
        "reproducibility, where the risk is a plausible but wrong result rather than a crash."
    ),
}


def chosen(root: str) -> dict:
    """{"configured", "id", "source", "choices"}. configured is False until the
    engineer has picked a profile for this repo (.explain/profile.md exists)."""
    resolution = resolve_profile(root)
    return {
        "configured": resolution.source != SOURCE_EMBEDDED,
        "id": resolution.profile_id,
        "source": resolution.source,
        "choices": [{"id": pid, "summary": text} for pid, text in CHOICES.items()],
    }


def choose(root: str, profile_id: str) -> str:
    """Install an embedded profile as the repo's .explain/profile.md. Returns its path."""
    if profile_id not in CHOICES:
        raise ExplainError(EXIT_PROFILE, f"unknown profile {profile_id!r}; choose one of {', '.join(CHOICES)}")
    with open(os.path.join(PROFILES_DIR, f"{profile_id}.md"), "rb") as fh:
        source = fh.read().replace(b"\r\n", b"\n")
    # Copy only the delimited block: the file around it is install notes, and may mention the markers in prose.
    start = source.find(b"\n<!-- " + _BEGIN_MARKER) + 1
    end = source.find(b"\n", source.find(_END_MARKER, start))
    if start == 0 or end < start:
        raise ExplainError(EXIT_PROFILE, f"embedded profile {profile_id} has no INTERVIEW-PROFILE block")
    data = b"# Repo profile, chosen with `explain profile --set " + profile_id.encode() + b"`\n\n" + source[start:end] + b"\n"
    if _validate_profile(data)[0] != profile_id:
        raise ExplainError(EXIT_PROFILE, f"embedded profile {profile_id} is malformed")
    target = os.path.join(root, REPO_PROFILE_RELPATH)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as fh:
        fh.write(data)
    return target
