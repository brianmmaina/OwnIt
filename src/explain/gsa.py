"""The attestation in git-signoff's format (GSA v1.0, docs/FLOW.md card 10).

Explain's stamp commit carries git-signoff's `Signoff-*` trailers as well as its
own `Explain-*` ones, and the payload is mirrored to `refs/notes/signoff` on the
reviewed commit and its tree, so git-signoff's verifier (`verify_signoff.py`)
and CI accept a feature reviewed with Explain. Schema: git-signoff
skills/git-signoff/specs/gsa-core.md §2.1-§2.5.

The reviewed commit is B's tip before the stamp. The transcript is the explain
agent's session (it ran the interview); without it the status is
VERIFIED_BY_HUMAN_NO_TRANSCRIPT_DIGEST, which the engineer has to accept
explicitly (§2.2).
"""

import hashlib
import re

from explain.errors import EXIT_USAGE, ExplainError, utc_now
from explain.gitops import GitRepo

SPEC_VERSION = "1.0"
NOTES_REF = "refs/notes/signoff"
NOTES_TRACKING_REF = "refs/notes/signoff-remote"
WITH_DIGEST = "VERIFIED_BY_HUMAN"
NO_DIGEST = "VERIFIED_BY_HUMAN_NO_TRANSCRIPT_DIGEST"


def single_line(label: str, value: str) -> str:
    """§2.3: every value on one line; nothing that could read as a second trailer."""
    value = value.strip()
    if "\n" in value or "\r" in value:
        raise ExplainError(EXIT_USAGE, f"{label} must be one line: {value[:60]!r}")
    if value.startswith("Signoff-"):
        raise ExplainError(EXIT_USAGE, f"{label} may not begin with 'Signoff-'")
    return value


def summary_paragraph(summary: str) -> str:
    """The interview summary as one paragraph: line breaks folded, no line starting with Signoff-."""
    text = " ".join(summary.split())
    if text.startswith("Signoff-"):
        text = "Summary: " + text
    return text


def message(
    repo: GitRepo,
    reviewed: str,
    target: str,
    by: str,
    summary: str,
    tradeoffs: list[str],
    risks: list[str],
    transcript: bytes | None,
    conversation_id: str | None,
    profile: str,
    ack_no_transcript: bool,
    extra: dict[str, str],
    harness_id: str = "claude-code",
) -> str:
    """The full attestation message: [SIGNOFF] subject, summary, Signoff-* trailers, then Explain's own."""
    if transcript is None and not ack_no_transcript:
        raise ExplainError(EXIT_USAGE, "the interview transcript was not found; attest without its digest only "
                                       "with --no-transcript-ok")
    base = repo.git("merge-base", target, reviewed, check=False).stdout.strip() or reviewed
    trailers: list[tuple[str, str]] = [
        ("Signoff-Spec-Version", SPEC_VERSION),
        ("Signoff-Status", WITH_DIGEST if transcript is not None else NO_DIGEST),
        ("Signoff-Timestamp", utc_now()),
        ("Signoff-Base-SHA", base),
        ("Signoff-Reviewed-Commit-SHA", reviewed),
        ("Signoff-Reviewed-Tree-SHA", repo.out("rev-parse", f"{reviewed}^{{tree}}")),
        ("Signoff-Harness-ID", single_line("harness", harness_id)),
        ("Signoff-Conversation-ID", single_line("conversation id", conversation_id or "unavailable")),
        ("Signoff-Transcript-Digest",
         "sha256:" + hashlib.sha256(transcript).hexdigest() if transcript is not None else "unavailable"),
        ("Signoff-Transcript-Bytes", str(len(transcript)) if transcript is not None else "unavailable"),
    ]
    trailers += [("Signoff-Tradeoff", single_line("trade-off", t)) for t in tradeoffs] or [("Signoff-Tradeoff", "none")]
    trailers += [("Signoff-Risk", single_line("risk", r)) for r in risks] or [("Signoff-Risk", "none")]
    trailers += [
        ("Signoff-Verified-By", single_line("email", by)),
        ("Signoff-Agent", f"harness={harness_id}/N/A model=N/A reasoning=N/A interview=standard/{profile}"),
    ]
    trailers += [(key, single_line(key, value)) for key, value in extra.items()]
    body = "\n".join(f"{k}: {v}" for k, v in trailers)
    return f"[SIGNOFF {reviewed[:7]}]: human comprehension and risk attestation\n\n{summary_paragraph(summary)}\n\n{body}"


def stamped(repo: GitRepo, sha: str) -> str | None:
    """The reviewed commit when `sha` is Explain's stamp commit (a [SIGNOFF] subject, one parent, the parent's
    tree), else None."""
    parents, tree, subject = repo.out("log", "-1", "--format=%P%x00%T%x00%s", sha).strip().split("\0", 2)
    parents = parents.split()
    if len(parents) != 1 or not re.match(r"\[SIGNOFF [0-9a-f]{7,40}\]:", subject):
        return None
    return parents[0] if repo.out("rev-parse", f"{parents[0]}^{{tree}}").strip() == tree else None


def payload(full_message: str) -> str:
    """What the notes carry: the message from the subject line on (one attestation block)."""
    return full_message.strip() + "\n"
