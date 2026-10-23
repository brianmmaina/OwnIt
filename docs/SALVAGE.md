# Code taken from git-signoff

Source: [jerrylin96/git-signoff](https://github.com/jerrylin96/git-signoff) @ `c8928804f9cf6eb659e54b7e686fbc4c0faa626f` (MIT). Every salvaged block is fenced by `# --- salvaged: ... ---` comments. To see upstream changes since:

```bash
git fetch upstream
git diff c892880 upstream/main -- skills/git-signoff/attest.py init.py
```

| Explain file | git-signoff source | Change |
| --- | --- | --- |
| `src/explain/errors.py` | `skills/git-signoff/attest.py 208-217` | AttestError -> ExplainError; EXIT_MODEL added |
| `src/explain/gitops.py` | `attest.py 223-252, 1740-1757, 1760-1780, 1783-1799` | notes ref -> refs/notes/explain |
| `src/explain/harness.py` | `attest.py 258-423` | GIT_SIGNOFF_TRANSCRIPT_FILE -> EXPLAIN_TRANSCRIPT_FILE |
| `src/explain/profiles.py` | `attest.py 428-520 + profiles/*.md` | .git-signoff -> .explain; env var renamed |
| `src/explain/signals.py` | `attest.py 523-640` | unchanged; grade() and triggers() are new |
| `src/explain/config.py` | `attest.py 777-806` | path -> .explain/config.json; DEFAULTS new |
| `src/explain/snapshot.py` | `attest.py 1086-1163 (pattern)` | rewritten for commit ranges + plan_rev |
| `src/explain/install.py` | `init.py 349-374` | ensure_no_symlink_in_path copied; rest is new |
| `skills/explain-review/SKILL.md` | `skills/git-signoff/SKILL.md Explanation section` | verbatim starting point |
| `tests/test_harness.py` | `scripts/tests/test_attest_adapters.py` | imports and env var |
| `tests/test_profiles.py` | `scripts/tests/test_attest_profile.py 1-155` | prepare() tests dropped |
| `tests/test_signals.py` | `scripts/tests/test_attest.py 340-375` | imports |
| `tests/helpers.py` | `scripts/tests/helpers.py` | unchanged |
