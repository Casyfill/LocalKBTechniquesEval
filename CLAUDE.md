# CLAUDE.md

Instructions for coding agents working on this repository. `AGENTS.md` is a symlink to this file.

## What this repo is

A harness that measures how well different retrieval setups let an agent answer questions from a frozen Obsidian vault. See README.md for the experiment and docs/adr/ for decisions.

This file is for agents that develop the harness. It is not the neutral `CLAUDE.md` given to agents under test; that one lives in `arms/` (planned).

## Tooling

- Python 3.11+, managed with uv. Use `uv add`, `uv run`, `uv sync`; never pip.
- Lint and test: `uv run ruff check .` and `uv run pytest`.
- Encryption is age through the `pyrage` package. Do not add a dependency on the `age` binary.
- CLI entry point: `uv run kbeval <command>` (src/kbeval/cli.py).

## Privacy rules (hard)

- Never commit anything under `private/` or `cache/`. Commit vault-derived data only as `sealed/*.age` via `uv run kbeval seal`.
- Never print, log, quote or paste note text, note titles, vault paths, question text or reference answers into commits, PRs, issues, console output or chat. Refer to questions by id.
- Never read, copy or move the age identity (`~/.config/kbeval/identity.txt` or `$KBEVAL_IDENTITY`).
- Never write to the vault itself. Variants are built from the frozen tag into `cache/`.
- Never echo secret values found by the scrubber; report kind, file id and a short hash only.
- Code must stay vault-agnostic: no hard-coded folder, note or template names. Vault specifics belong in `private/vault.yaml` and the files it points to.

## Conventions

- One decision per ADR in docs/adr/, numbered `NNNN-title.md`, using the template in docs/adr/README.md.
- Published numbers suppress any cell with fewer than 5 questions.
- Commit or push only when the repo owner asks.
