"""`explain init`: config, .mcp.json, Claude Code hook, skills (FR-17).

Explain latches onto the engineer's own harness (docs/FLOW.md "Hosting the
agents"): .mcp.json registers `explain mcp`, and .claude/settings.json gets a
PreToolUse hook running `explain hook`, which denies a tool call when
scoping.md changed since the coder last saw it, or when it runs `explain verdict`.

Pattern source: init.py lines 257-700 @ c892880 (detect_git_context,
validate_policy_a, vendor_skill). Only the symlink guard is copied so far.
"""

from pathlib import Path


# --- salvaged: jerrylin96/git-signoff init.py lines 349-374 @ c892880 ---
def ensure_no_symlink_in_path(repo_root: Path, target: Path) -> None:
    """Refuse to write through a symlink anywhere between repo_root and target.

    Scaffold writers create real files inside the repository. A symlinked
    README.md, ``.github/workflows``, or ``.git-signoff`` would otherwise redirect
    the write outside the repository while init reports success. The path is
    never resolved: every component from the target up to (but excluding)
    repo_root is inspected lexically with ``is_symlink``, so a dangling link is
    refused as well.
    """
    target = Path(target)
    try:
        target.relative_to(repo_root)
    except ValueError:
        raise RuntimeError(f"Refusing to write outside the repository: {target} is not under {repo_root}.") from None
    curr = target
    while curr != repo_root and curr != curr.parent:
        if curr.is_symlink():
            rel = curr.relative_to(repo_root)
            raise RuntimeError(
                f"Destination {rel} is a symbolic link. "
                "explain init writes real files inside the repository and "
                "does not write through symlinks. "
                "Remove the symlink or commit a real copy, then re-run."
            )
        curr = curr.parent
# --- end salvaged init.py 349-374 ---


def run_init(repo_root: Path) -> list[Path]:
    """Write .explain/config.json, .mcp.json, the PreToolUse hook and the
    skills; return the paths written."""
    raise NotImplementedError
