# Changelog

## 0.1.1

First version for the VS Code Marketplace (alpha), under the name **OwnIt** (it was called Explain).

- Plan a feature in the chat and approve the plan before any code is written.
- Claude Code builds the plan one small commit at a time and waits when too many commits are unreviewed.
- Each commit is explained, with flowcharts drawn in the chat.
- Pre-flight checks: true-or-false questions next to the code they are about. 80% passes; misses are explained and
  asked again.
- Approve, patch or reject each commit. Only approved commits reach your branch.
- Explain This and Ask About This on any highlighted code.
- Sign-off interview and a signed record (git-signoff compatible) with the pull request.
- Ponytail mode: keeps the coder's changes small (lite, full, ultra or off).

Upgrading a repository set up by Explain: finish or discard its open features, then run **OwnIt: Initialize
Repository**.

## 0.1.0

Private alpha, as Explain, installed from source.
