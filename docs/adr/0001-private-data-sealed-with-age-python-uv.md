# 0001. Vault-agnostic harness; private data sealed with age; Python and uv

- Status: Accepted
- Date: 2026-12-06

## Context

The eval measures retrieval over a personal Obsidian vault (about 4,700 notes, English and Russian). The question set, gold note paths, reference answers, agent transcripts and logs all quote or reveal personal content. The work must still be versioned, reproducible by its owner, and rerunnable by others on their own vaults. Results should be publishable, and two vaults should be comparable without anyone reading either.

## Decision

1. **Vault-agnostic code.** The harness takes one config, `private/vault.yaml` (path, freeze tag, include/exclude globs, scrub rules, template patterns, languages). Code contains no folder, note or template names. Question type, domain and language are free-form fields.
2. **Plaintext stays local.** Everything derived from vault text goes in `private/` (git-ignored) or `cache/` (git-ignored, rebuildable).
3. **Sealed with age.** `kbeval seal` encrypts `private/` file by file into `sealed/*.age` for the public keys in `.age-recipients`. The identity lives at `~/.config/kbeval/identity.txt` (or `$KBEVAL_IDENTITY`), backed up in a password manager, never in the repo or a cloud session. `sealed/manifest.json` records the sha256 of each plaintext file; unchanged files are not re-encrypted.
4. **Never committed, even sealed:** OKF descriptions, embeddings and indexes. They are rebuilt from the freeze tag; only their hashes go in run manifests.
5. **Published:** code, configs, docs, run manifests, a question-set card (counts and sha256), a numbers-only vault profile card, and aggregate results with cells under 5 questions suppressed.
6. **Python and uv.** The harness is a Python package (`kbeval`) managed with uv. age is used through `pyrage` (Python bindings to rage, an age implementation), so the toolchain is Python only and the files stay readable by the standard `age` CLI.

## Consequences

- A fresh clone without the key can run the pipeline on its own vault and question set, but cannot read ours.
- Losing the identity makes sealed data unrecoverable; the password-manager backup is required.
- Diffs of sealed files are meaningless in git; review happens on the plaintext before sealing.
- age ciphertext is randomized, so the manifest is what keeps unchanged files from churning.
- Model providers still see vault text during runs. Encryption covers storage, not inference.

## Alternatives considered

- **git-crypt:** transparent encryption with local diffs, but a missed `.gitattributes` line commits plaintext silently, and keys can't be rotated without rewriting history. Needs a non-Python binary.
- **sops:** good for structured secrets files, heavier than needed for whole-file blobs, and a Go binary.
- **Private repo only, no encryption:** simplest, but makes the code unpublishable and trusts the host with personal content.
- **age binary:** equivalent format, but adds a non-Python install step; `pyrage` keeps `uv sync` sufficient.
