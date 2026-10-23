"""`explain` command line. Every command takes --json (NFR-3).

Structure follows git-signoff's build_parser/main (attest.py 2147-2267 @ c892880):
one ExplainError type, its code is the exit code.

Where this fits: the wiring for every core module. S1 (Davide): plan check and
plan rev. S2 (Davide): status, next, commit, verdict, steer; commit also
closes a batch every batch_size steps (snapshot + signals -> batch_closed).
S3 adds `explain mcp`, S4 `explain ask`, S7 `explain init`.
"""

import argparse
import json
import os
import sys

from explain import CONTRACT_VERSION, __version__, gitops, ledger, plan
from explain.errors import EXIT_USAGE, ExplainError, utc_now

COMMANDS = ("init", "status", "plan", "next", "commit", "verdict", "steer", "ask", "mcp")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="explain")
    p.add_argument("--version", action="store_true")
    p.add_argument("--json", action="store_true")

    sub = p.add_subparsers(dest="command")

    # "plan" has sub-subcommands: "check" and "rev".
    # Usage: explain plan check [path]
    #        explain plan rev [path]
    plan_parser = sub.add_parser("plan")
    plan_sub = plan_parser.add_subparsers(dest="subcommand")

    # explain plan check [path] — validate plan.md, print parsed steps.
    # "path" is optional; defaults to "plan.md" at the repo root.
    check_parser = plan_sub.add_parser("check")
    check_parser.add_argument("path", nargs="?", default="plan.md")
    check_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    # explain plan rev [path] — validate, then record revision to ledger.
    rev_parser = plan_sub.add_parser("rev")
    rev_parser.add_argument("path", nargs="?", default="plan.md")
    rev_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    # All other commands (not implemented yet).
    for name in COMMANDS:
        if name != "plan":
            sub.add_parser(name)

    return p


# ---------------------------------------------------------------------------
# plan check: validate plan.md and print the parsed steps as JSON.
# ---------------------------------------------------------------------------
def _plan_check(args) -> int:
    # The default plan.md lives at the repo root, even if the terminal is in a
    # subfolder like src/. An explicit path is relative to the current folder.
    root = gitops.repo_root()
    path = os.path.join(root, "plan.md") if args.path == "plan.md" else os.path.abspath(args.path)

    # Read the plan file from disk.
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        raise ExplainError(EXIT_USAGE, f"no plan at {path}") from None

    # plan.parse() does ALL validation (Brian's code).
    # If the plan is invalid it raises ExplainError(EXIT_USAGE, message)
    # and we never reach the next line — the except block handles it.
    # If it returns, the plan is valid and we get a list of Step objects.
    # Each Step has: .number, .title, .intent, .touches, .acceptance,
    #                .depends_on, .risk
    steps = plan.parse(text)

    # plan.revision() computes the SHA-256 hash of the plan text (Brian's code).
    # Returns a string like "sha256:abc123..."
    rev = plan.revision(text)

    # Build the success output exactly as CONTRACT section 4 specifies.
    result = {
        "ok": True,
        "plan_rev": rev,
        "steps": [
            {
                "number": step.number,
                "title": step.title,
                "intent": step.intent,
                "touches": step.touches,
                "acceptance": step.acceptance,
                "depends_on": step.depends_on,
                "risk": step.risk,
            }
            for step in steps
        ],
    }

    if args.json:
        # --json: print exactly one JSON object to stdout (CONTRACT section 4).
        print(json.dumps(result))
    else:
        # Human-readable summary when --json is not passed.
        print(f"plan ok: {len(steps)} step(s), revision {rev}")
        for step in steps:
            risk_tag = f" [risk: {step.risk}]" if step.risk else ""
            print(f"  #{step.number} {step.title}{risk_tag}")

    return 0


# ---------------------------------------------------------------------------
# plan rev: validate plan.md, then record the revision to the ledger
#           if it changed since last time.
# ---------------------------------------------------------------------------
def _plan_rev(args) -> int:
    # Same first steps as plan check: find repo, read file, parse, hash.
    root = gitops.repo_root()
    path = os.path.join(root, "plan.md") if args.path == "plan.md" else os.path.abspath(args.path)

    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        raise ExplainError(EXIT_USAGE, f"no plan at {path}") from None

    # Validate the plan. Raises ExplainError if invalid.
    steps = plan.parse(text)

    # Compute the current revision hash.
    rev = plan.revision(text)

    # The ledger lives in the git common dir (shared by all worktrees).
    repo = gitops.GitRepo(root)
    common_dir = gitops.git_common_dir(repo)

    # Derive session name from the branch: explain/work/tags -> "tags".
    session = _session_name(repo)

    # Read all existing ledger events (Brian's code).
    # Returns a list of dicts, one per event line in ledger.jsonl.
    events = ledger.read(common_dir)

    # Walk backwards through events to find this session's last plan_revised event.
    # If there is none yet, previous stays None.
    previous = None
    for event in reversed(events):
        if event.get("type") == "plan_revised" and event.get("session") == session:
            previous = event.get("plan_rev")
            break

    # Only append a new event if the revision actually changed.
    recorded = False
    if rev != previous:
        ledger.append(common_dir, {
            "v": 1,                                     # event schema version
            "t": utc_now(),                             # UTC timestamp
            "type": "plan_revised",                     # event type
            "session": session,                         # e.g. "tags"
            "plan_rev": rev,                            # "sha256:abc..."
            "steps": [step.number for step in steps],   # [0, 1, 2, ...]
        })
        recorded = True

    # Build the success output exactly as CONTRACT section 4 specifies.
    result = {
        "ok": True,
        "plan_rev": rev,
        "previous": previous,    # null if this is the first revision
        "recorded": recorded,    # true if we appended to the ledger
    }

    if args.json:
        print(json.dumps(result))
    else:
        if recorded:
            prev_str = previous if previous else "(none)"
            print(f"plan revision recorded: {rev} (previous: {prev_str})")
        else:
            print(f"plan unchanged: {rev}")

    return 0


def _session_name(repo: gitops.GitRepo) -> str:
    """Derive the session name from the current branch.

    Branch explain/work/tags -> session "tags".
    Any other branch name is used as-is.
    """
    branch = repo.out("rev-parse", "--abbrev-ref", "HEAD")
    if branch.startswith(gitops.WORK_PREFIX):
        return branch[len(gitops.WORK_PREFIX):]
    return branch


# ---------------------------------------------------------------------------
# main: dispatch to the right command.
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    args, _rest = build_parser().parse_known_args(argv)

    # --version is handled before any command.
    if args.version:
        info = {"version": __version__, "contract": CONTRACT_VERSION}
        print(json.dumps(info) if args.json else f"explain {__version__} (contract {CONTRACT_VERSION})")
        return 0

    try:
        if args.command is None:
            raise ExplainError(EXIT_USAGE, "no command given; see explain --help")

        if args.command == "plan":
            if args.subcommand == "check":
                return _plan_check(args)
            elif args.subcommand == "rev":
                return _plan_rev(args)
            else:
                raise ExplainError(EXIT_USAGE, "explain plan needs 'check' or 'rev'")

        # All other commands are not implemented yet.
        raise ExplainError(EXIT_USAGE, f"`explain {args.command}` is not implemented yet")

    except ExplainError as exc:
        # CONTRACT section 4: on failure with --json, print JSON to stdout.
        if args.json:
            print(json.dumps({"ok": False, "code": exc.code, "error": str(exc)}))
        # Human-readable message always goes to stderr.
        print(f"explain: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
