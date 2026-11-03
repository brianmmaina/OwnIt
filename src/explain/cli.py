"""`explain` command line. Every command takes --json (NFR-3).

Structure follows git-signoff's build_parser/main (attest.py 2147-2267 @ c892880):
one ExplainError type, its code is the exit code.
"""

import argparse
import json
import os
import sys

from explain import CONTRACT_VERSION, __version__, gitops, plan
from explain.errors import EXIT_USAGE, ExplainError

# docs/CONTRACT.md section 4. start/seed set a feature up, next/commit are the
# coder's (also MCP tools), verdict/steer are the panel's, hook is the
# PreToolUse hook, attest ends a feature.
COMMANDS = ("init", "start", "seed", "status", "plan", "next", "commit", "verdict", "steer", "attest", "hook", "mcp")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="explain")
    p.add_argument("--version", action="store_true")
    p.add_argument("--json", action="store_true")

    sub = p.add_subparsers(dest="command")

    # "plan" has one sub-subcommand: "check".
    # Usage: explain plan check [path]
    plan_parser = sub.add_parser("plan")
    plan_sub = plan_parser.add_subparsers(dest="subcommand")

    # explain plan check [path] — validate plan.md, print parsed steps.
    # "path" is optional; defaults to "plan.md" at the repo root.
    check_parser = plan_sub.add_parser("check")
    check_parser.add_argument("path", nargs="?", default="plan.md")
    check_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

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
            else:
                raise ExplainError(EXIT_USAGE, "explain plan needs 'check'")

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
