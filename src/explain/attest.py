"""The attestation commit, its note, and the PR (docs/FLOW.md card 9).

Follows git-signoff: the attestation commit's tree equals its parent's, so the
PR diff is exactly the feature code. Its message carries the stamp as trailers;
a note on refs/notes/explain carries the full record (interview summary, plan,
final scoping.md, every commit's explanation and verdict).

Only the engineer attests (the hook denies `explain attest` to agents), after a
recorded interview they passed. Once the commit and note exist they stand: a
push or PR that fails is reported, not undone.
"""

import os
import re
import shutil
import subprocess
import tempfile

from explain import commits, gsa, interview, plan, profiles, quiz, scoping, state
from explain.errors import EXIT_GIT, EXIT_STALE, EXIT_USAGE, ExplainError, utc_now
from explain.gitops import NOTES_REF, GitRepo, git_common_dir, push_notes


def _feature_commits(repo: GitRepo, feature: str) -> list[str]:
    """base..B oldest first: what the PR will contain."""
    out = repo.out("rev-list", "--reverse", f"{state.target(repo, feature)[1]}..{state.refs(repo, feature)['b']}")
    return out.split() if out else []


def preconditions(repo: GitRepo, feature: str) -> list[str]:
    """What still blocks a recorded attestation. [] means ready."""
    problems = []
    b = state.refs(repo, feature)["b"]
    if gsa.stamped(repo, b):
        problems.append(f"already attested in {b[:7]}")
    pending = state.pending(repo, feature)
    if pending:
        problems.append(f"{len(pending)} commit(s) still awaiting review")
    blocking = [e["id"] for e in scoping.open_entries(state.shared_dir(repo, feature)) if e["kind"] != "steer"]
    if blocking:
        problems.append(f"open scoping entries: {', '.join(blocking)}")
    if not _feature_commits(repo, feature):
        problems.append("no approved commits to attest")
    return problems


def timeline(doc: dict) -> list[str]:
    """Every patch, reject and steer in the order they were given, with how each was resolved."""
    entries = sorted(doc["open"] + doc["resolved"], key=lambda e: int(e["id"][1:]))
    lines = []
    for e in entries:
        what = f"{e['id']} {e['kind']}" + (f" of #{e['step']} ({e['sha']})" if e["step"] is not None else "")
        what += f", reason: {e['reason']}" if e.get("reason") else ""
        outcome = f" → resolved by {e['resolved_by']}" if e.get("resolved_by") else (
            " (standing instruction)" if e["kind"] == "steer" else " (open)")
        lines.append(f"- {what}: {' '.join(e['note'].split())}{outcome}")
    return lines or ["- No patches, rejects or steers: every commit was approved as written."]


def tally(doc: dict, shas: list[str], repo: GitRepo, feature: str) -> str:
    """One line for the study: how the review went. e.g. "6 commits approved, 1 patched, 2 rejected (approach, bug)"."""
    verdicts = [(commits.read(repo, feature, s)["verdict"] or {}).get("action") for s in shas]
    rejects = [e.get("reason") or "unstated" for e in doc["open"] + doc["resolved"] if e["kind"] == "reject"]
    line = f"{len(shas)} commits approved, {verdicts.count('patch')} patched, {len(rejects)} rejected"
    if rejects:
        counts = {r: rejects.count(r) for r in dict.fromkeys(rejects)}
        line += " (" + ", ".join(f"{n} {r}" if n > 1 else r for r, n in counts.items()) + ")"
    return line + "."


def _record(repo: GitRepo, feature: str, doc: dict, shas: list[str], by: str, summary: str) -> str:
    """The note: everything a later reader needs to see what was reviewed and how."""
    with open(scoping.path(state.shared_dir(repo, feature)), encoding="utf-8") as fh:
        scoping_text = fh.read()
    parts = [f"# Explain attestation: {doc['title']}", "", f"Attested by {by} at {utc_now()}. Interview: passed.",
             "", "## Interview", "", summary.strip(), "", "## Review in numbers", "", tally(doc, shas, repo, feature),
             "", "## What happened, in order", "", *timeline(doc), "", "## Commits", ""]
    for sha in shas:
        record = commits.read(repo, feature, sha)
        verdict = record["verdict"] or {}
        parts += [f"### {sha[:7]} step #{commits.trailers(repo, sha)['step']}: {verdict.get('action', 'no verdict')}"
                  + (f" by {verdict['by']}" if verdict.get("by") else ""), "",
                  record["explanation"] or commits.NO_EXPLANATION, ""]
        taken = quiz.read(repo, feature, sha)
        if taken:
            parts += [f"Pre-flight check: {taken['result']} ({taken['asked']} asked, {taken['missed']} missed). "
                      f"{taken['summary']}", ""]
    parts += ["## scoping.md", "", scoping_text]
    return "\n".join(parts)


def _compare_url(repo: GitRepo, target: str, branch: str) -> str | None:
    url = repo.git("remote", "get-url", "origin", check=False).stdout.strip()
    match = re.match(r"^(?:https://github\.com/|git@github\.com:)(.+?)(?:\.git)?$", url)
    return f"https://github.com/{match[1]}/compare/{target}...{branch}?expand=1" if match else None


def attest(repo: GitRepo, feature: str, by: str, result: str, summary: str | None, push: bool = True,
           transcript: bytes | None = None, conversation_id: str | None = None,
           ack_no_transcript: bool = False, harness_id: str = "claude-code") -> dict:
    """Write the attestation commit on B and its notes, then push and open the PR.

    The commit is a GSA v1.0 attestation of B's tip (gsa.py) that also carries Explain's trailers. transcript:
    the explain agent's session bytes (it ran the interview); without them ack_no_transcript must be set."""
    if result != "passed":
        raise ExplainError(EXIT_USAGE, "only a passed interview can be attested; review more, then retake it")
    if not (summary or "").strip():
        recorded = interview.read(repo, feature)
        if recorded is None:
            raise ExplainError(EXIT_USAGE, "no interview recorded: run the signoff interview or pass --summary")
        if not recorded["current"]:
            raise ExplainError(EXIT_STALE, "the recorded interview predates the latest approvals; retake it")
        summary = recorded["summary"]
    recorded = interview.read(repo, feature) or {}
    problems = preconditions(repo, feature)
    if problems:
        raise ExplainError(EXIT_STALE, "not ready to attest: " + "; ".join(problems))

    shared = state.shared_dir(repo, feature)
    doc = scoping.read(shared)
    shas = _feature_commits(repo, feature)
    verdicts = [(commits.read(repo, feature, s)["verdict"] or {}).get("action") for s in shas]
    rejected = sum(1 for e in doc["resolved"] if e["kind"] == "reject")
    trailers = {
        "Explain-Attested-By": by,
        "Explain-Plan": plan.revision(doc["plan"]),
        "Explain-Commits": f"{len(shas)} reviewed ({verdicts.count('patch')} patched, {rejected} rejected and redone)",
        "Explain-Interview": "passed",
    }
    branch = state.branch_b(feature)
    old_b = state.refs(repo, feature)["b"]
    target_name, base = state.target(repo, feature)
    target_ref = target_name if repo.git("rev-parse", "--verify", "-q", target_name, check=False).returncode == 0 else base
    resolution = profiles.resolve_profile(os.path.dirname(git_common_dir(repo)))
    profile = resolution.profile_id + (f"/sha256:{resolution.digest}" if resolution.digest else "")
    message = gsa.message(repo, old_b, target_ref, by, summary, recorded.get("tradeoffs", []),
                          recorded.get("risks", []), transcript, conversation_id, profile, ack_no_transcript, trailers,
                          harness_id)
    new_b = repo.out("commit-tree", f"{old_b}^{{tree}}", "-p", old_b, "-m", message)
    state.move_ref(repo, f"refs/heads/{branch}", new_b, old_b)
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(_record(repo, feature, doc, shas, by, summary))
    try:
        note = repo.git("notes", f"--ref={NOTES_REF}", "add", "-F", fh.name, new_b, check=False)
    finally:
        os.remove(fh.name)
    if note.returncode != 0:
        state.move_ref(repo, f"refs/heads/{branch}", old_b, new_b)
        raise ExplainError(EXIT_GIT, f"writing the note failed ({note.stderr.strip()}); B is back at {old_b[:7]}")
    # git-signoff's mirror: the same payload on the reviewed commit and its tree (gsa-core §2.5).
    for target_obj in (old_b, repo.out("rev-parse", f"{old_b}^{{tree}}")):
        mirrored = repo.git("notes", f"--ref={gsa.NOTES_REF}", "append", "-m", gsa.payload(message), target_obj,
                            check=False)
        if mirrored.returncode != 0:
            raise ExplainError(EXIT_GIT, f"mirroring the attestation to {gsa.NOTES_REF} failed: "
                                         f"{mirrored.stderr.strip()} (the stamp commit {new_b[:7]} stands)")

    result = {"commit": new_b, "note": True, "pushed": False, "pr": None, "compare": None, "messages": []}
    has_origin = repo.git("remote", "get-url", "origin", check=False).returncode == 0
    if not push or not has_origin:
        result["messages"].append("not pushed" + ("" if push else " (--no-push)") + f"; B is {branch} locally")
        return result
    pushed = repo.git("push", "-q", "origin", f"refs/heads/{branch}:refs/heads/{branch}", check=False)
    if pushed.returncode != 0:
        result["messages"].append(f"push failed: {pushed.stderr.strip()}")
        return result
    notes_ok, _merged, reason = push_notes(repo)
    gsa_ok, _gsa_merged, gsa_reason = push_notes(repo, ref=gsa.NOTES_REF, tracking=gsa.NOTES_TRACKING_REF)
    if not gsa_ok:
        result["messages"].append(f"{gsa.NOTES_REF} not pushed: {gsa_reason}")
    result["pushed"] = True
    if not notes_ok:
        result["messages"].append(f"notes not pushed: {reason}")

    target = state.target(repo, feature)[0]
    body = (f"Reviewed commit by commit with Explain and attested by {by}. {tally(doc, shas, repo, feature)}\n\n"
            + "\n".join(f"{k}: {v}" for k, v in trailers.items())
            + f"\n\nThe full record (explanations, verdicts, interview) is the git note on {new_b[:7]} "
            f"(`git fetch origin {NOTES_REF}:{NOTES_REF} && git notes --ref={NOTES_REF} show {new_b[:7]}`).")
    result["body"] = body
    if shutil.which("gh"):
        proc = subprocess.run(["gh", "pr", "create", "--base", target, "--head", branch, "--title", doc["title"],
                               "--body", body], cwd=repo.path, capture_output=True, text=True)
        if proc.returncode == 0:
            result["pr"] = proc.stdout.strip().splitlines()[-1]
            return result
        result["messages"].append(f"gh pr create failed: {proc.stderr.strip()}")
    result["compare"] = _compare_url(repo, target, branch)
    result["messages"].append("open the PR with the stamp above as its description")
    return result
