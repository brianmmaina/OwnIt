"""`ownit hook`: the Claude Code hooks (docs/FLOW.md "Waking the agents").

PreToolUse reads the hook's JSON on stdin and answers with a decision, or nothing to allow:

- An agent never records a verdict or an attestation, approves a plan or changes OwnIt's settings: those are the
  engineer's.
- The coder never runs the explainer's commands (quiz, explanation, interview,
  engineer) and never edits the feature's shared dir outside its worktree: it
  runs without permission prompts, and those records are what the review rests on.
- In A's worktree (the coder), when scoping.md changed since the coder last
  read it, deny this one call and put the change in the reason. Context added
  by a hook only reaches the model after the call runs, so denying is what
  keeps a stale action from running. `ownit next` is let through: it reads
  scoping.md anyway.

The other events only track the coder for the panel: a Notification that is a
permission prompt writes coder.json in the shared dir (the idle "waiting for
your input" reminder does not: a coder waiting for review is normal); the next PreToolUse, UserPromptSubmit and Stop (it is moving again) remove it,
and so does PostToolUse in repositories set up before init stopped installing it.
Stop also writes coder-idle (the coder ended its turn, e.g. after `ownit next` said "waiting"), so the panel can
restart it once there is work; PreToolUse and UserPromptSubmit remove that.

Any error allows the call: a broken hook must not stop the engineer's session.
"""

import functools
import json
import os
import re

from ownit import lock, scoping, state
from ownit.errors import utc_now

# `ownit` as it may be written before its subcommand: quoted, as a path or a module (`python -m ownit.cli`), and
# with global flags in between (`ownit --json verdict` runs the same command as `ownit verdict --json`).
# A regular expression over shell text cannot see through a variable or an eval, so the commands themselves also
# refuse to run from the coder's worktree (cli.main); this is the first line, not the only one.
_OWNIT = r"\bownit(?:\.cli|\.__main__)?(?:\.exe|\.cmd)?['\"]?(?:\s+--?[A-Za-z][\w-]*)*\s+['\"]?"
HUMAN_ONLY = re.compile(_OWNIT + r"(?:(?:verdict|attest|discard|allow|seed)\b|(?:profile|config)\b[^\n;&|]*?\s--set\b)")
READS_SCOPING = re.compile(_OWNIT + r"next\b")
EXPLAINER_ONLY = re.compile(_OWNIT + r"(?:quiz|explanation|interview|engineer)\b")
FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
# An ownit command wrapped so that it no longer starts with `ownit ...`: the allow rules of the planner and the
# explainer (`Bash(ownit spec:*)`, ...) only match a command that starts with it, so these are refused anyway.
WRAPPED_EXPLAIN = re.compile(r"(^\s*cd\s[^\n]*?(&&|;)\s*ownit\s)|(\|\s*ownit\s)|(\b(python[0-9.]*|py)(\s+-\d+)?\s+-m\s+ownit\b)")
RUN_AS_WRITTEN = ("Run OwnIt's commands on their own, exactly as your skill writes them, from the folder you are in: "
                  "for example `ownit spec --feature <feature> --json <<'SPEC'`, then the text, then a line `SPEC`. "
                  "No cd, echo, pipes, ; or &&, and not python -m ownit: those are refused in this session. "
                  "Do not ask the engineer to change permissions; run the command again in that form.")


def _deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


TRACKED = ("PreToolUse", "Notification", "PostToolUse", "UserPromptSubmit", "Stop")


@functools.lru_cache(maxsize=None)
def _coder_shared(cwd: str) -> str | None:
    """The feature's shared dir if `cwd` is in the coder's worktree, else None.

    Read from the path alone, with no git call: the coder runs in <git common dir>/ownit/<feature>/work (or a folder
    inside it). The hook runs on every tool call, and on Windows each git process costs about 0.1 s. Cached, so one
    hook call (track, then decide) works it out once."""
    path = os.path.realpath(cwd)
    while True:
        parent, name = os.path.split(path)
        if name == state.WORKTREE_DIR:
            shared_root, feature = os.path.split(parent)
            git_dir, name = os.path.split(shared_root)
            if (name == "ownit" and state.FEATURE_RE.match(feature)
                    and os.path.isfile(os.path.join(git_dir, "HEAD"))):
                return parent
        if parent == path:
            return None
        path = parent


def in_coder_worktree(cwd: str) -> bool:
    """Whether `cwd` is the coder's worktree (or a folder inside it)."""
    return _coder_shared(cwd) is not None


def track(payload: dict) -> None:
    """Record whether the coder is waiting on the engineer. Never raises."""
    try:
        event = payload.get("hook_event_name")
        if event not in TRACKED:
            return
        shared = _coder_shared(payload.get("cwd") or os.getcwd())
        if shared is None or not os.path.isdir(shared):
            return
        path = os.path.join(shared, state.CODER_FILE)
        last = os.path.join(shared, state.LAST_TOOL_FILE)
        idle = os.path.join(shared, state.CODER_IDLE_FILE)
        if event == "Stop":
            lock.write_atomic(idle, utc_now())
        elif event in ("PreToolUse", "UserPromptSubmit") and os.path.exists(idle):
            os.remove(idle)
        if event == "PreToolUse":
            tool_input = payload.get("tool_input") or {}
            lock.write_atomic(last, json.dumps({"tool": payload.get("tool_name"),
                                                "command": tool_input.get("command")}))
            if os.path.exists(path):
                os.remove(path)  # it is moving again: init no longer installs PostToolUse, which used to clear this
            return
        if event == "Notification":
            if not _asks_permission(payload):
                return  # "waiting for your input" while idle is normal: the coder waits for review in `ownit next`
            asked = lock.read_json(last) or {}
            lock.write_atomic(path, json.dumps({"message": str(payload.get("message") or "The coder needs you"),
                                                "t": utc_now(), "tool": asked.get("tool"),
                                                "command": asked.get("command")}))
        elif os.path.exists(path):
            os.remove(path)
    except Exception:  # noqa: BLE001 - see the module docstring
        return


def _asks_permission(payload: dict) -> bool:
    """A permission prompt, as opposed to Claude Code's idle reminder."""
    kind = payload.get("notification_type")
    if kind:
        return kind == "permission_prompt"
    return "permission" in str(payload.get("message", "")).lower()


def _scoping_changed(cwd: str) -> str | None:
    """The new open entries, if this is the coder and scoping.md changed; else None."""
    shared = _coder_shared(cwd)
    if shared is None:
        return None
    if not os.path.exists(scoping.path(shared)):
        return None
    current = scoping.content_hash(shared)
    seen_path = os.path.join(shared, state.SEEN_FILE)
    try:
        with open(seen_path, encoding="utf-8") as fh:
            seen = fh.read().strip()
    except FileNotFoundError:
        seen = None
    if seen == current:
        return None
    with open(seen_path, "w", encoding="utf-8") as fh:
        fh.write(current + "\n")
    if seen is None:
        return None  # first call: the coder starts from `ownit next`, which reads it all
    entries = scoping.open_entries(shared)
    lines = [f"{e['id']} {e['kind']}" + (f" #{e['step']} {e['sha']}" if e["step"] is not None else "")
             + f": {e['note']}" for e in entries]
    return "\n".join(lines) or "(no open entries)"


# The tag must be quoted (<<'SPEC'): with a bare tag the shell still runs `...` and $(...) inside the text.
OWNIT_HEREDOC = re.compile(r"^\s*ownit\s[^\n]*<<-?\s*(['\"])(\w+)\1\s*\n(.*)\n\s*\2\s*$", re.S)


def _command_line(command: str) -> str:
    """The part of a command that runs. For `ownit spec ... <<'SPEC'` + text + `SPEC` and nothing after it, only
    its first line: the text is the engineer's spec or plan handed to ownit, which may well mention
    `ownit seed` or `ownit verdict`, not commands. A heredoc fed to anything else (bash, sh) is checked whole, and
    so is one with an unquoted tag (<<SPEC): there the shell runs any `...` or $(...) in the text."""
    match = OWNIT_HEREDOC.match(command)
    if not match or any(line.strip() == match.group(2) for line in match.group(3).split("\n")):
        return command  # no such heredoc, or its tag closes earlier and more commands follow: check it all
    return command.split("\n", 1)[0]


def _inside(path: str, root: str) -> bool:
    root = os.path.realpath(root)
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # another drive (Windows)
        return False


def _coder_refused(payload: dict, command: str) -> str | None:
    """Why this call is refused to the coder, or None. Only the coder's worktree is checked: the explainer, which
    runs these commands, works in the main checkout."""
    tool = payload.get("tool_name")
    if not (EXPLAINER_ONLY.search(command) or tool in FILE_TOOLS):
        return None  # most calls: no git call needed
    cwd = payload.get("cwd") or os.getcwd()
    shared = _coder_shared(cwd)
    if shared is None:
        return None
    if EXPLAINER_ONLY.search(command):
        return ("Pre-flight checks, explanations, the interview and the engineer notes are the explainer's to record, not "
                "yours. Carry on with `ownit next`.")
    target = (payload.get("tool_input") or {}).get("file_path") or (payload.get("tool_input") or {}).get("notebook_path")
    if not target:
        return None
    target = os.path.realpath(os.path.join(cwd, target))
    if _inside(target, shared) and not _inside(target, os.path.join(shared, state.WORKTREE_DIR)):
        return ("That file is OwnIt's record of the review, outside your worktree. Edit only files in your "
                "worktree; `ownit next` tells you what to do.")
    return None


def decide(payload: dict) -> dict | None:
    if payload.get("hook_event_name", "PreToolUse") != "PreToolUse":
        return None
    try:
        command = (payload.get("tool_input") or {}).get("command", "") if payload.get("tool_name") == "Bash" else ""
        command = _command_line(command)
        if HUMAN_ONLY.search(command):
            return _deny("Only the engineer approves the plan, records verdicts, attests, discards features, picks "
                         "the profile, changes OwnIt's settings and changes what the coder may run. Ask them to do "
                         "it themselves.")
        refused = _coder_refused(payload, command)
        if refused:
            return _deny(refused)
        if payload.get("permission_mode") == "dontAsk" and WRAPPED_EXPLAIN.search(command):
            # The planner and the explainer run in dontAsk mode (the coder does not): say how to fix the call,
            # instead of Claude Code's bare "permission denied" that makes them ask the engineer for permissions.
            return _deny(RUN_AS_WRITTEN)
        if READS_SCOPING.search(command):
            return None
        changed = _scoping_changed(payload.get("cwd") or os.getcwd())
        if changed:
            return _deny("scoping.md changed while you were working. Open entries:\n" + changed
                         + "\nRun `ownit next` before anything else; it puts fixes first.")
    except Exception:  # noqa: BLE001 - see the module docstring
        return None
    return None
