# Contributing

Thanks for your interest in improving iCloud-Bitwarden Sync! Contributions of
all kinds are welcome — bug fixes, features, docs, and testing on different
macOS versions and hardware.

## Where changes go

This repository is the **single upstream** for the project. Please contribute
your changes **back here** via a pull request rather than maintaining or
distributing a separate modified copy. That keeps improvements in one place so
everyone benefits and the app stays easy to trust and review.

(The MIT license permits forking and redistribution — this is a request about
how we'd like the project to grow, not a legal restriction.)

## How to contribute

1. Fork the repo (or create a branch if you have write access).
2. Make your change in a focused branch.
3. Keep commits small and clearly described.
4. Open a pull request against `main` describing what changed and why.

## Ground rules

- **No secrets or personal data** in commits, issues, or PRs — no exported
  password files, no `baseline.json`/`salt`, no real vault contents. The
  `.gitignore` already blocks the data paths; please keep it that way.
- Match the existing style: standard-library Python, clear names, comments that
  explain *why*.
- Test on your Mac before submitting. Note your macOS version and whether you're
  on Apple Silicon or Intel in the PR.
- By contributing, you agree your contributions are licensed under the project's
  MIT license.

## Reporting issues

Open an issue describing the problem, your macOS version and CPU (Apple Silicon
or Intel), and the exact steps to reproduce. Never paste real passwords, exports,
or vault data into an issue.
