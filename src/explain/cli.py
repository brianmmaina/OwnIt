"""`explain` command line. Every command takes --json (NFR-3).

Structure follows git-signoff's build_parser/main (attest.py 2147-2267 @ c892880):
one ExplainError type, its code is the exit code.
"""

import argparse
import json
import sys

from explain import CONTRACT_VERSION, __version__
from explain.errors import EXIT_USAGE, ExplainError

COMMANDS = ("init", "status", "plan", "next", "commit", "verdict", "steer", "ask", "mcp")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="explain")
    p.add_argument("--version", action="store_true")
    p.add_argument("--json", action="store_true")
    sub = p.add_subparsers(dest="command")
    for name in COMMANDS:
        sub.add_parser(name)
    return p


def main(argv: list[str] | None = None) -> int:
    args, _rest = build_parser().parse_known_args(argv)
    if args.version:
        info = {"version": __version__, "contract": CONTRACT_VERSION}
        print(json.dumps(info) if args.json else f"explain {__version__} (contract {CONTRACT_VERSION})")
        return 0
    try:
        if args.command is None:
            raise ExplainError(EXIT_USAGE, "no command given; see explain --help")
        raise ExplainError(EXIT_USAGE, f"`explain {args.command}` is not implemented yet")
    except ExplainError as exc:
        print(f"explain: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
