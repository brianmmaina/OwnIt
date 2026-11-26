# Ponytail

A minimal-change mode for coding agents: the smallest change that fully solves
the task, and a reply a busy person understands in one read. The rules the
agent follows are in `../SKILL.md`.

**In Explain** the coder follows it while implementing each plan step. The
level comes from the repository setting `ponytail` (`explain config --set
ponytail=...`, or the panel's Settings page):

| Level | Meaning |
| --- | --- |
| `lite` | build what was asked; name the smaller option in one line and let the engineer pick |
| `full` (default) | the skill's rules: take the first option that fully works (skip it, reuse what exists, the standard library, an installed dependency, one line, else the minimum code) |
| `ultra` | also question the request: push back before building on any part the need does not justify |
| `off` | the coder ignores Ponytail |

Ponytail decides the approach, never the scope: the plan step's intent,
touches and acceptance line are still done in full. Tests are written for
non-trivial logic (a branch, a loop, a parser, money or security handling, a
new module), not for trivial wiring.

Used on its own (outside Explain), say "ponytail" or `/ponytail lite|full|ultra`
to turn it on, and "stop ponytail" to turn it off.
