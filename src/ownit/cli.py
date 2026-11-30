"""`ownit` command line. Every command takes --json (NFR-3).

Structure follows git-signoff's build_parser/main (attest.py 2147-2267 @ c892880):
one OwnItError type, its code is the exit code.
"""

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from ownit import (
    CONTRACT_VERSION,
    __version__,
    attest,
    coder,
    commits,
    config,
    drafts,
    engineer,
    gitops,
    harness,
    hook,
    impact,
    install,
    interview,
    plan,
    profiles,
    quiz,
    scoping,
    state,
    testing,
    verdict,
)
from ownit.errors import EXIT_STALE, EXIT_USAGE, OwnItError


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ownit")
    p.add_argument("--version", action="store_true")
    p.add_argument("--json", action="store_true")

    sub = p.add_subparsers(dest="command")

    # ownit plan check [path] | save | show: validate a plan.md (default: plan.md at the repo root); the draft
    # plan on stdin into the shared dir (grill-me); the draft's steps (the panel's approval view).
    plan_sub = sub.add_parser("plan").add_subparsers(dest="subcommand")
    check_parser = plan_sub.add_parser("check")
    check_parser.add_argument("path", nargs="?", default="plan.md")
    check_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    for name in ("save", "show"):
        draft_parser = plan_sub.add_parser(name)
        draft_parser.add_argument("--feature")
        draft_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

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
    # Either the outcome (--result, --summary) or one answered question (--answer and the flags after it).
    quiz_parser.add_argument("--result", choices=quiz.RESULTS)
    quiz_parser.add_argument("--summary")
    quiz_parser.add_argument("--asked", type=int, default=0)
    quiz_parser.add_argument("--missed", type=int, default=0)
    quiz_parser.add_argument("--answer", help="the engineer's answer: true, false, A-D or dont-know")
    quiz_parser.add_argument("--round", type=int, default=1, help="1-based; the next number starts a new round")
    quiz_parser.add_argument("--kind", choices=quiz.KINDS, default="first")
    quiz_parser.add_argument("--scope", choices=quiz.SCOPES)
    quiz_parser.add_argument("--statement", help="the true/false statement, or the multiple-choice question")
    quiz_parser.add_argument("--correct", choices=("true", "false"), help="whether the answer was right")
    quiz_parser.add_argument("--where", default="", help="path:line or path:start-end")
    quiz_parser.add_argument("--explanation", default="")
    quiz_parser.add_argument("--confidence", choices=quiz.CONFIDENCE)
    quiz_parser.add_argument("--why", default="")
    command("quiz-log").add_argument("--out", help="also copy the page to this file")
    command("quiz-misses")  # first-try misses across the approved commits: sizes the signoff interview
    engineer_parser = command("engineer")  # no --kind: print what is known
    engineer_parser.add_argument("--kind", help="add a note: solid, shaky or misconception")
    engineer_parser.add_argument("--text", help="the note, one line")
    interview_parser = command("interview")
    interview_parser.add_argument("--assessment", choices=interview.ASSESSMENTS, required=True)
    interview_parser.add_argument("--summary", required=True)
    interview_parser.add_argument("--tradeoff", action="append", default=[], help="an acknowledged trade-off (repeat)")
    interview_parser.add_argument("--risk", action="append", default=[], help="an acknowledged risk (repeat)")
    verdict_parser = command("verdict")
    verdict_parser.add_argument("sha")
    verdict_parser.add_argument("action", choices=verdict.ACTIONS)
    verdict_parser.add_argument("--note", default="")
    verdict_parser.add_argument("--reason", choices=verdict.REJECT_REASONS, help="why a reject (required for reject)")
    verdict_parser.add_argument("--force", action="store_true", help="approve without a passed pre-flight check")
    test_parser = command("test")
    test_parser.add_argument("sha", nargs="?", help="the commit to test (the explain agent)")
    test_parser.add_argument("--here", nargs="*", metavar="PATH",
                             help="coder: test A's worktree before committing, optionally only these test files")
    test_parser.add_argument("--touched", action="store_true",
                             help="review: only the test files for the files the commit touched")
    command("steer").add_argument("text")
    command("init", feature=False).add_argument("--commit", action="store_true", help="commit what init wrote")
    command("discard", feature=False).add_argument("name")
    command("allow").add_argument("rule", help="a Claude Code permission rule, e.g. Bash(pytest:*)")
    attest_parser = command("attest")
    attest_parser.add_argument("--interview", choices=("passed", "failed"), required=True)
    attest_parser.add_argument("--summary", help="the interview record (default: the one `ownit interview` saved)")
    attest_parser.add_argument("--no-push", action="store_true", help="stop after the local commit and note")
    attest_parser.add_argument("--conversation", help="the explain agent's Claude Code session id (its transcript)")
    attest_parser.add_argument("--no-transcript-ok", action="store_true",
                               help="attest without the interview transcript's digest (GSA NO_TRANSCRIPT_DIGEST)")
    sub.add_parser("hook")  # reads the PreToolUse JSON on stdin; prints a decision or nothing
    return p


# ---------------------------------------------------------------------------
# The feature commands. Each returns (result, one line for humans).
# ---------------------------------------------------------------------------
def _repo() -> gitops.GitRepo:
    return gitops.GitRepo(gitops.repo_root())


def _read(path: str, what: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        raise OwnItError(EXIT_USAGE, f"no {what} at {path}") from None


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
    text = _read(path, "plan")
    plan.parse(text)  # refuses an invalid plan
    if path != os.path.join(shared, state.PLAN_FILE):
        with open(os.path.join(shared, state.PLAN_FILE), "w", encoding="utf-8") as fh:
            fh.write(text)
    spec = _read(os.path.abspath(args.spec), "spec") if args.spec else drafts.read_spec(shared)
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
                raise OwnItError(EXIT_USAGE, f"--set takes KEY=VALUE, got {pair!r}")
            changes[key.strip()] = value.strip()
        config.write(root, changes)
    settings = config.load(root)
    target, source = config.integration_branch(repo, settings)
    branches = [b for b in repo.out("for-each-ref", "--format=%(refname:short)", "refs/heads").split()
                if not b.startswith(("ownit/", "ownit-work/"))]
    result = {
        "initialized": os.path.isfile(os.path.join(root, config.CONFIG_RELPATH)) and _has_hook(root),
        "settings": {"integration_branch": config.read_config(root).get("integration_branch"),
                     "max_unverified": settings["max_unverified"], "require_quiz": settings["require_quiz"],
                     "test_command": settings["test_command"], "test_timeout": settings["test_timeout"],
                     "quiz_questions": settings["quiz_questions"], "ponytail": settings["ponytail"]},
        "target": {"name": target, "source": source},
        "branches": branches,
    }
    return result, f"target {target} ({source}); coder may be {settings['max_unverified']} ahead"


def _has_hook(root: str) -> bool:
    try:
        with open(os.path.join(root, ".claude", "settings.json"), encoding="utf-8") as fh:
            return "ownit hook" in fh.read()
    except OSError:
        return False


def _features(args):
    repo = _repo()
    result = {"features": drafts.features(repo, _settings(repo))}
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
    result = drafts.save_spec(state.shared_dir(repo, feature), sys.stdin.read())
    return result, f"spec saved for {feature}"


def _plan_check(args):
    # The default plan.md is at the repo root, even from a subfolder; an explicit path is relative to the cwd.
    root = gitops.repo_root()
    text = _read(os.path.join(root, "plan.md") if args.path == "plan.md" else os.path.abspath(args.path), "plan")
    steps = plan.parse(text)
    rev = plan.revision(text)
    lines = [f"plan ok: {len(steps)} step(s), revision {rev}"]
    lines += [f"  #{s.number} {s.title}" + (f" [risk: {s.risk}]" if s.risk else "") for s in steps]
    return {"plan_rev": rev, "steps": [asdict(s) for s in steps]}, "\n".join(lines)


def _plan_save(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = drafts.save_plan(state.shared_dir(repo, feature), sys.stdin.read())
    return result, f"plan saved for {feature}: {result['steps']} step(s); waiting for the engineer to approve it"


def _plan_show(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = {"feature": feature, **drafts.draft(state.shared_dir(repo, feature))}
    steps = (result["plan"] or {}).get("steps", [])
    return result, "\n".join(f"#{s['number']} {s['title']}" for s in steps) or (result["error"] or "no plan yet")


def _plan(args):
    handler = {"check": _plan_check, "save": _plan_save, "show": _plan_show}.get(args.subcommand)
    if handler is None:
        raise OwnItError(EXIT_USAGE, "ownit plan needs 'check', 'save' or 'show'")
    return handler(args)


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
    result["quiz_questions"] = int(_settings(repo)["quiz_questions"])  # the explainer sizes the quiz from show
    lines = [f"{result['commit'][:7]} #{result['step']} {result['subject']}"]
    lines += [f"  {f['status']:<8} {f['path']} +{f['added']} -{f['removed']}" for f in result["files"]]
    lines += [f"  {s['change']:<8} {s['name']} ({s['file']}:{s['line']})" for s in result["symbols"]]
    lines += [f"  used by  {u['file']}:{u['line']} {u['text']}" for u in result["used_by"]]
    return result, "\n".join(lines)


def _test(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    if args.touched and args.sha is None:
        raise OwnItError(EXIT_USAGE, "--touched needs a commit")
    if (args.sha is None) == (args.here is None):
        raise OwnItError(EXIT_USAGE, "give a commit, or --here [test files] to test A's worktree")
    if args.here is not None:
        result = testing.run_here(repo, feature, _settings(repo), args.here)
        where = "worktree"
    elif args.touched:
        result = testing.run_touched(repo, feature, args.sha, _settings(repo))
        where = result["commit"][:7] + (" (reused the coder's run on this tree)" if result.get("reused") else "")
    else:
        result = testing.run(repo, feature, args.sha, _settings(repo))
        where = result["commit"][:7] + (" (reused the coder's run on this tree)" if result.get("reused") else "")
    word = ("passed" if result["passed"] else "failed" if result["ran"]
            else "skipped" if result.get("skipped") else "could not run")
    return result, f"{where}: {result['command'] or 'tests'} {word}\n{result['tail']}"


def _quiz(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    if args.answer is not None:
        if args.result is not None:
            raise OwnItError(EXIT_USAGE, "record an answer or a result, not both")
        if args.scope is None or args.statement is None or args.correct is None:
            raise OwnItError(EXIT_USAGE, "an answer needs --scope, --statement and --correct")
        result = quiz.answer(repo, feature, args.sha, args.round, args.kind, args.scope, args.statement, args.answer,
                             args.correct == "true", args.where, args.explanation, args.confidence, args.why)
        return result, f"round {result['round']} ({result['kind']}): {result['score']} for {result['commit'][:7]}"
    if args.result is None or args.summary is None:
        raise OwnItError(EXIT_USAGE, "give --result and --summary, or record an answer with --answer")
    result = quiz.put(repo, feature, args.sha, args.result, args.summary, args.asked, args.missed)
    return result, f"pre-flight check {args.result} for {result['commit'][:7]}; the panel records the approval"


def _quiz_log(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    text = quiz.render_log(repo, feature)
    if args.out:
        out = os.path.abspath(args.out)
        try:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        except OSError as exc:
            raise OwnItError(EXIT_USAGE, f"could not write {out} ({exc})") from exc
    return {"path": quiz.log_path(repo, feature), "out": os.path.abspath(args.out) if args.out else None,
            "text": text}, text


def _quiz_misses(args):
    repo = _repo()
    result = quiz.first_try(repo, state.feature_from(repo, args.feature))
    lines = [f"first try: {result['missed']} of {result['asked']} missed over {result['quizzed']} commits; "
             f"signoff: {result['size']}"]
    lines += [f"  {m['commit'][:7]} [{m['scope']}] {m['where']}: {m['statement']}" for m in result["misses"]]
    return result, "\n".join(lines)


def _engineer(args):
    repo = _repo()
    if args.kind:
        entry = engineer.add(repo, state.feature_from(repo, args.feature), args.kind, args.text or "")
        return entry, f"noted: {entry['kind']}: {entry['text']}"
    entries = engineer.read(repo)
    return {"entries": entries}, "\n".join(f"{e['kind']} ({e['feature']}): {e['text']}" for e in entries) or "nothing yet"


def _interview(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = interview.put(repo, feature, args.assessment, args.summary, args.tradeoff, args.risk)
    return result, f"interview recorded ({args.assessment}); the engineer attests from the panel or with ownit attest"


def _verdict(args):
    repo = _repo()
    feature = state.feature_from(repo, args.feature)
    result = verdict.record(repo, feature, args.sha, args.action, verdict.reviewer(repo), args.note,
                            reason=args.reason, force=args.force,
                            require_quiz=bool(_settings(repo).get("require_quiz", True)))
    entry = f" ({result['entry']})" if result["entry"] else ""
    kept = f"; the coder's uncommitted work is kept as {result['wip'][:7]}" if result.get("wip") else ""
    return result, f"{args.action} {result['commit'][:7]}{entry}; B is at {result['b'][:7]}{kept}"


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
    root = os.path.dirname(gitops.git_common_dir(repo))
    adapter = (harness.ClaudeCodeAdapter(args.conversation, cwd=root) if args.conversation
               else harness.resolve_adapter(cwd=root))
    transcript = adapter.fetch_transcript_bytes() if adapter else None
    conversation = adapter.resolve_conversation_id() if adapter else None
    result = attest.attest(repo, feature, verdict.reviewer(repo), args.interview, args.summary,
                           push=not args.no_push, transcript=transcript, conversation_id=conversation,
                           ack_no_transcript=args.no_transcript_ok,
                           harness_id=adapter.harness_id if adapter else "claude-code")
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


HANDLERS = {"config": _config, "features": _features, "profile": _profile, "spec": _spec, "init": _init, "attest": _attest,
            "seed": _seed, "start": _start, "status": _status, "show": _show, "plan": _plan, "next": _next,
            "commit": _commit, "explanation": _explanation, "quiz": _quiz, "quiz-log": _quiz_log, "quiz-misses": _quiz_misses, "test": _test, "interview": _interview,
            "engineer": _engineer, "verdict": _verdict, "steer": _steer, "discard": _discard, "allow": _allow}


ENGINEER_ONLY = ("verdict", "attest", "discard", "allow", "seed")


def _engineers(args) -> bool:
    """A command only the engineer runs (the ones hook.HUMAN_ONLY keeps agents off)."""
    return (args.command in ENGINEER_ONLY or (args.command == "profile" and bool(args.set_id))
            or (args.command == "config" and bool(args.pairs)))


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
        print(json.dumps(info) if args.json else f"ownit {__version__} (contract {CONTRACT_VERSION})")
        return 0

    try:
        if args.command is None:
            raise OwnItError(EXIT_USAGE, "no command given; see ownit --help")
        if args.command == "hook":
            return _hook()
        # The hook reads shell text, which can hide a command (a variable, an eval). The coder's worktree is where
        # the coder runs and where the engineer never does, so there the command itself refuses too.
        if _engineers(args) and hook.in_coder_worktree(os.getcwd()):
            raise OwnItError(EXIT_STALE, f"ownit {args.command} is the engineer's to run, not the coder's: it is "
                                         "refused inside the coder's worktree. Carry on with `ownit next`.")
        result, human = HANDLERS[args.command](args)
        print(json.dumps({"ok": True, **result}) if args.json else human)
        return 0
    except OwnItError as exc:
        # CONTRACT section 4: on failure with --json, print JSON to stdout.
        if args.json:
            print(json.dumps({"ok": False, "code": exc.code, "error": str(exc)}))
        # Human-readable message always goes to stderr.
        print(f"ownit: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
