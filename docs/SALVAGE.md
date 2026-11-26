# Code taken from git-signoff

Source: [jerrylin96/git-signoff](https://github.com/jerrylin96/git-signoff) @ `c8928804f9cf6eb659e54b7e686fbc4c0faa626f` (MIT). OwnIt was called Explain when these were taken; the names below are the current ones. Every salvaged block is fenced by `# --- salvaged: ... ---` comments. To see upstream changes since:

```bash
git fetch upstream
git diff c892880 upstream/main -- skills/git-signoff/attest.py init.py
```

| OwnIt file | git-signoff source | Change |
| --- | --- | --- |
| `src/ownit/errors.py` | `skills/git-signoff/attest.py 208-217` | AttestError -> OwnItError |
| `src/ownit/gitops.py` | `attest.py 223-252, 1783-1799` | notes ref -> refs/notes/ownit; `git()` takes optional extra `env` |
| `src/ownit/harness.py` | `attest.py 258-423` | GIT_SIGNOFF_TRANSCRIPT_FILE -> OWNIT_TRANSCRIPT_FILE; Antigravity and Codex adapters dropped |
| `src/ownit/profiles.py` | `attest.py 428-520 + profiles/*.md` | .git-signoff -> .ownit; env var renamed |
| `src/ownit/config.py` | `attest.py 777-806` | path -> .ownit/config.json; DEFAULTS new |
| `src/ownit/install.py` | `init.py 349-374` | ensure_no_symlink_in_path copied; rest is new |
| `skills/ownit-review/SKILL.md` | `skills/git-signoff/SKILL.md Explanation section` | verbatim starting point |
| `tests/test_harness.py` | `scripts/tests/test_attest_adapters.py` | imports and env var; Antigravity and Codex tests dropped |
| `tests/test_profiles.py` | `scripts/tests/test_attest_profile.py 1-155` | prepare() and science-signal tests dropped |
| `tests/helpers.py` | `scripts/tests/helpers.py` | unchanged |
