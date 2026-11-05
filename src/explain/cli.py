"""`explain` command line. Every command takes --json (NFR-3).

Structure follows git-signoff's build_parser/main (attest.py 2147-2267 @ c892880):
one ExplainError type, its code is the exit code.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from explain import (
    CONTRACT_VERSION,
    __version__,
    attest,
    coder,
    commits,
    config,
    gitops,
    hook,
    impact,
    install,
    interview,
    plan,
    planning,
    profiles,
    quiz,
    scoping,
    state,
    verdict,
)
from explain.errors import EXIT_USAGE, ExplainError

# docs/CONTRACT.md section 4. start/seed set a feature up; next/commit are the
# coder's; explanation is the explain agent's; verdict/steer/attest are the
# engineer's (the hook keeps agents off verdict and attest).
COMMANDS = ("init", "config", "features", "profile", "start", "spec", "seed", "status", "show", "plan", "next", "commit", "explanation", "quiz", "interview",
            "verdict", "steer", "attest", "discard", "allow", "hook", "mcp")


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

    # explain plan save [--feature f] — the draft plan on stdin, into the shared dir (grill-me).
    save_parser = plan_sub.add_parser("save")
    save_parser.add_argument("--feature")
    save_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    # explain plan show [--feature f] — the draft plan's steps, for the panel's approval view.
    show_parser = plan_sub.add_parser("show")
    show_parser.add_argument("--feature")
    show_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    def command(name: str, feature: bool = True) -> argparse.ArgumentParser:
        parser = sub.add_parser(name)
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if feature:
            # Defaults to the feature whose branch is checked out (the coder runs in A's worktree).
            parser.add_argument("--feature")
        return parser

    command("features", feature=False)
    command("config", feature=False).add_argument("--set", dest="pairs", action="append", default=[],
                                                  metavar="KEY=VALUE", help="change a setting (repeatable)")
    command("profile", feature=False).add_argument("--set", dest="set_id", help="install this profile for the repo")
    command("start", feature=False).add_argument("name")
    command("spec")  # the confirmed spec summary comes on stdin
    seed_parser = command("seed")
    seed_parser.add_argument("--plan", help="plan.md to seed from (default: the one grill-me wrote in the shared dir)")
    seed_parser.add_argument("--spec", help="spec summary to seed with (default: the one grill-me saved, if any)")
    command("status")
    command("next").add_argument("--wait", type=float, default=60.0, help="seconds to wait while the window is full")
    commit_parser = command("commit")
    commit_parser.add_argument("step", type=int)
    commit_parser.add_argument("-m", "--message", required=True)
    commit_parser.add_argument("--resolves", help="the scoping entry this fix or redo answers, e.g. S1")
    command("show").add_argument("sha")
    command("explanation").add_argument("sha")  # the text comes on stdin
    quiz_parser = command("quiz")
    quiz_parser.add_argument("sha")
    quiz_parser.add_argument("--result", choices=quiz.RESULTS, required=True)
    quiz_parser.add_argument("--summary", required=True)
    quiz_parser.add_argument("--asked", type=int, default=0)
    quiz_parser.add_argument("--missed", type=int, default=0)
    interview_parser = command("interview")
    interview_parser.add_argument("--assessment", choices=interview.ASSESSMENTS, required=True)
    interview_parser.add_argument("--summary", required=True)
    verdict_parser = command("verdict")
    verdict_parser.add_argument("sha")
    verdict_parser.add_argument("action", choices=verdict.ACTIONS)
    verdict_parser.add_argument("--note", default="")
    command("steer").add_argument("text")
    command("init", feature=False).add_argument("--commit", action="store_true", help="commit what init wrote")
    command("discard", feature=False).add_argument("name")
    command("allow").add_argument("rule", help="a Claude Code permission rule, e.g. Bash(pytest:*)")
    attest_parser = command("attest")
    attest_parser.add_argument("--interview", choices=("passed", "failed"), required=True)
    attest_parser.add_argument("--summary", help="the interview record (default: the one `explain interview` saved)")
    attest_parser.add_argument("--no-push", action="store_true", help="stop after the local commit and note")
    sub.add_parser("hook")  # reads the PreToolUse JSON on stdin; prints a decision or nothing

    # Not implemented yet.
    for name in COMMANDS:
        if name not in sub.choices:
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
# The feature commands. Each returns (result, one line for humans).
# ---------------------------------------------------------------------------
def _repo() -> gitops.GitRepo:
    return gitops.GitRepo(gitops.repo_root())


def _settings(repo: gitops.GitRepo) -> dict:
    # Read from the main checkout: A's worktree may predate a config change.
    return config.load(os.path.dirname(gitops.git_common_dir(repo)))


def _start(args):
    repo = _repo()
    result = state.start(repo, state.check_feature(args.name), _settings(repo))
    return result, f"started {result['feature']} from {result['target']}; the coder works in {result['worktree']}"


def _seed(args):
    # Gate 2: the engineer approved the plan (the panel's Approve plan button, or by hand). The hook keeps agents
    # off it. scoping.md gets the confirmed spec summary and the plan, each verbatim.
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    shared = state.shared_dir(repo, feature)
    path = os.path.abspath(args.plan) if args.plan else os.path.join(shared, state.PLAN_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        raise ExplainError(EXIT_USAGE, f"no plan at {path}") from None
    plan.parse(text)  # refuses an invalid plan
    if path != os.path.join(shared, state.PLAN_FILE):
        with open(os.path.join(shared, state.PLAN_FILE), "w", encoding="utf-8") as fh:
            fh.write(text)
    if args.spec:
        try:
            with open(os.path.abspath(args.spec), encoding="utf-8") as fh:
                spec = fh.read()
        except FileNotFoundError:
            raise ExplainError(EXIT_USAGE, f"no spec at {args.spec}") from None
    else:
        spec = planning.read_spec(shared)
    result = {"scoping": scoping.seed(shared, text, spec), "plan_rev": plan.revision(text), "spec": bool(spec.strip())}
    return result, f"seeded {feature}: the coder can start"


def _config(args):
    repo = _repo()
    root = os.path.dirname(gitops.git_common_dir(repo))
    if args.pairs:
        changes = {}
        for pair in args.pairs:
            key, sep, value = pair.partition("=")
            if not sep:
                raise ExplainError(EXIT_USAGE, f"--set takes KEY=VALUE, got {pair!r}")
            changes[key.strip()] = value.strip()
        config.write(root, changes)
    settings = config.load(root)
    target, source = config.integration_branch(repo, settings)
    branches = [b for b in repo.out("for-each-ref", "--format=%(refname:short)", "refs/heads").split()
                if not b.startswith(("explain/", "explain-work/"))]
    result = {
        "initialized": os.path.isfile(os.path.join(root, config.CONFIG_RELPATH)) and _has_hook(root),
        "settings": {"integration_branch": config.read_config(root).get("integration_branch"),
                     "max_unverified": settings["max_unverified"]},
        "target": {"name": target, "source": source},
        "branches": branches,
        "settable": config.SETTABLE,
    }
    return result, f"target {target} ({source}); coder may be {settings['max_unverified']} ahead"


def _has_hook(root: str) -> bool:
    try:
        with open(os.path.join(root, ".claude", "settings.json"), encoding="utf-8") as fh:
            return "explain hook" in fh.read()
    except OSError:
        return False


def _features(args):
    repo = _repo()
    result = {"features": planning.features(repo, _settings(repo))}
    lines = [f"{f['name']:<20} {f['stage']:<9} {f['title'] or ''}" for f in result["features"]]
    return result, "\n".join(lines) or "no features in this repository yet"


def _profile(args):
    root = os.path.dirname(gitops.git_common_dir(_repo()))
    if args.set_id:
        path = profiles.choose(root, args.set_id)
        return {**profiles.chosen(root), "path": path}, f"profile set to {args.set_id} ({path})"
    result = profiles.chosen(root)
    return result, f"profile {result['id']} ({'chosen' if result['configured'] else 'default, not chosen yet'})"


def _spec(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = planning.save_spec(state.shared_dir(repo, feature), sys.stdin.read())
    return result, f"spec saved for {feature}"


def _plan_save(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = planning.save_plan(state.shared_dir(repo, feature), sys.stdin.read())
    return result, f"plan saved for {feature}: {result['steps']} step(s); waiting for the engineer to approve it"


def _plan_show(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = {"feature": feature, **planning.draft(state.shared_dir(repo, feature))}
    steps = (result["plan"] or {}).get("steps", [])
    return result, "\n".join(f"#{s['number']} {s['title']}" for s in steps) or (result["error"] or "no plan yet")


def _status(args):
    repo = _repo()
    result = commits.status(repo, state.feature_from(repo, args.feature), _settings(repo))
    lines = [f"{result['feature']}: {result['window']['unreviewed']}/{result['window']['max']} awaiting review"]
    for row in result["pending"]:
        lines.append(f"  {row['commit'][:7]} #{row['step']} explained={row['explained']} verdict={row['verdict']}")
    lines += [f"  open {e['id']} {e['kind']}: {e['note']}" for e in result["open"]]
    return result, "\n".join(lines)


def _next(args):
    repo = _repo()
    result = coder.next_action(repo, state.feature_from(repo, args.feature), _settings(repo), wait=args.wait)
    return result, json.dumps(result, indent=2)


def _commit(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = coder.commit(repo, feature, _settings(repo), args.step, args.message, args.resolves)
    return result, f"committed {result['commit'][:7]} for step #{result['step']}"


def _explanation(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    commits.put_explanation(repo, feature, args.sha, sys.stdin.read())
    return {"commit": commits.full_sha(repo, args.sha)}, f"explanation stored for {args.sha}"


def _show(args):
    repo = _repo()
    result = impact.show(repo, state.feature_from(repo, args.feature), args.sha)
    lines = [f"{result['commit'][:7]} #{result['step']} {result['subject']}"]
    lines += [f"  {f['status']:<8} {f['path']} +{f['added']} -{f['removed']}" for f in result["files"]]
    lines += [f"  {s['change']:<8} {s['name']} ({s['file']}:{s['line']})" for s in result["symbols"]]
    lines += [f"  used by  {u['file']}:{u['line']} {u['text']}" for u in result["used_by"]]
    return result, "\n".join(lines)


def _quiz(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = quiz.put(repo, feature, args.sha, args.result, args.summary, args.asked, args.missed)
    return result, f"quiz {args.result} for {result['commit'][:7]}; the panel records the approval"


def _interview(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = interview.put(repo, feature, args.assessment, args.summary)
    return result, f"interview recorded ({args.assessment}); the engineer attests from the panel or with explain attest"


def _verdict(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = verdict.record(repo, feature, args.sha, args.action, verdict.reviewer(repo), args.note)
    entry = f" ({result['entry']})" if result["entry"] else ""
    return result, f"{args.action} {result['commit'][:7]}{entry}; B is at {result['b'][:7]}"


def _steer(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    entry = scoping.add_entry(state.shared_dir(repo, feature), "steer", args.text, verdict.reviewer(repo))
    return {"entry": entry}, f"steer recorded as {entry}"


def _init(args):
    root = Path(gitops.repo_root())
    written = install.run_init(root)
    committed = install.commit_setup(root) if args.commit else None
    lines = [f"wrote {p}" for p in written] + ([f"committed {committed[:7]}"] if committed else [])
    return {"written": [str(p) for p in written], "committed": committed}, "\n".join(lines) or "nothing to do"


def _discard(args):
    result = state.discard(_repo(), state.check_feature(args.name))
    return result, "\n".join(f"removed {p}" for p in result["removed"])


def _allow(args):
    repo = _repo()
    result = state.allow(repo, state.feature_from(repo, args.feature), args.rule)
    return result, f"the coder may now run {args.rule} without asking"


def _attest(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = attest.attest(repo, feature, verdict.reviewer(repo), args.interview, args.summary,
                           push=not args.no_push)
    lines = [f"attested {feature}: {result['commit'][:7]} on {state.branch_b(feature)}"]
    lines += [f"PR: {result['pr']}"] if result["pr"] else []
    lines += [f"compare: {result['compare']}"] if result["compare"] else []
    lines += result["messages"]
    return result, "\n".join(lines)


def _hook() -> int:
    # Never fail: a broken hook would block every tool call in the engineer's session.
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    hook.track(payload)
    decision = hook.decide(payload)
    if decision:
        print(json.dumps(decision))
    return 0


HANDLERS = {"config": _config, "features": _features, "profile": _profile, "spec": _spec, "init": _init, "attest": _attest, "seed": _seed, "start": _start, "status": _status, "show": _show,
            "next": _next, "commit": _commit, "explanation": _explanation, "quiz": _quiz, "interview": _interview,
            "verdict": _verdict, "steer": _steer, "discard": _discard, "allow": _allow}


# ---------------------------------------------------------------------------
# main: dispatch to the right command.
# ---------------------------------------------------------------------------
def _utf8_streams() -> None:
    """Agents pipe UTF-8 text in and read JSON out; on Windows the default stream encoding is the ANSI code page,
    which turns a dash into "â€”". Always speak UTF-8."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass  # replaced streams (tests) or already detached


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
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
            if args.subcommand in ("save", "show"):
                result, human = (_plan_save if args.subcommand == "save" else _plan_show)(args)
                print(json.dumps({"ok": True, **result}) if args.json else human)
                return 0
            raise ExplainError(EXIT_USAGE, "explain plan needs 'check', 'save' or 'show'")

        if args.command == "hook":
            return _hook()

        if args.command in HANDLERS:
            result, human = HANDLERS[args.command](args)
            print(json.dumps({"ok": True, **result}) if args.json else human)
            return 0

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
