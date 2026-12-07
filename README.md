# LocalKBTechniquesEval

Reproducible evaluation of how an AI agent should read a personal knowledge base: which retrieval setup gives measurably better answers from a local Obsidian vault, and at what cost.

The harness runs on any Obsidian vault. Nothing personal is committed in plaintext: questions, gold paths, transcripts and logs are sealed with [age](https://age-encryption.org) and the key stays on the vault owner's machine. Only code, configs and aggregate statistics are readable.

## The experiment

An agent answers a locked set of questions about one frozen vault snapshot. Each setup ("arm") changes either the **content** of the vault or the **tools** the agent gets, so each effect can be attributed.

| Arm | Content | Tools |
| --- | --- | --- |
| A0 | vault stripped of OKF frontmatter | Read, Grep, Glob |
| A1 (baseline) | vault as frozen | Read, Grep, Glob |
| B | as frozen | + Obsidian CLI and obsidian-notes skill |
| C | OKF-complete (generated descriptions, rebuilt indexes) | Read, Grep, Glob + OKF skill |
| D | as frozen | + MCP server with hybrid (semantic + BM25) search |
| E | OKF-complete | + CLI + MCP (all-in) |
| F | scrubbed snapshot uploaded to a claude.ai Project | Project knowledge RAG (run by hand or browser) |

Held constant: one frozen git tag, one model, one turn cap, the same neutral `CLAUDE.md` for the agent, no web, no memory, no other MCP servers.

- **Primary metric:** answer correctness, graded by an LLM judge, calibrated against hand grades.
- **Severity:** every answer gets blocker, major or minor by its worst failure. See [docs/metrics.md](docs/metrics.md).
- **Decision rule:** an arm with more than 2% blockers is out. Arms that pass are ranked by major rate, then minor rate, then cost. Life records are reported first.

The full plan, predictions and open decisions live in the plan doc (private). Decisions that shape this repo are in [docs/adr/](docs/adr/).

## Repository layout

```
.
├── README.md
├── CLAUDE.md               instructions for coding agents working on this repo
├── AGENTS.md -> CLAUDE.md
├── pyproject.toml, uv.lock Python project, managed with uv
├── vault.example.yaml      template for private/vault.yaml
├── .age-recipients         age public key(s); safe to commit
├── src/kbeval/             harness: CLI, sealing, snapshot + scrub, profile + report, (planned) build, run, score
├── scripts/                one-off helpers (e.g. import questions from the plan doc)
├── arms/<arm>/arm.yaml     (planned) variant, allowed tools, MCP config, skills
├── docs/
│   ├── metrics.md          metrics, severity levels, decision rule
│   ├── roadmap.md          optional future work (language detectors, Bases-aware orphans)
│   └── adr/                architecture decision records
├── sealed/                 age-encrypted copies of private/ + manifest.json (hashes)
├── results/                (planned) published aggregates and the vault profile card
├── private/                PLAINTEXT, git-ignored: vault.yaml, questions, runs, logs
└── cache/                  git-ignored: snapshots, variants, indexes, generated text
```

What is plain and what is sealed:

| Artifact | In git |
| --- | --- |
| Harness code, arm configs, judge prompt template, docs | plain |
| Run manifests (tag, hashes, versions, model ids) | plain |
| Question-set card (counts by type, domain, language; sha256) and vault profile card | plain, published |
| Aggregate results (small cells suppressed) | plain, published |
| `vault.yaml`, scrub rules, template patterns | sealed |
| `questions.jsonl`, transcripts, judge outputs, per-question scores, errata | sealed |
| OKF descriptions, embeddings, indexes | never committed; rebuilt from the tag |

## Quickstart (draft)

Commands marked *planned* are not built yet. Requires [uv](https://docs.astral.sh/uv/); age runs through the `pyrage` package, so no separate binary is needed.

```bash
# 0. Install
git clone <this repo> && cd LocalKBTechniquesEval
uv sync

# 1. Keys (first time only). Writes ~/.config/kbeval/identity.txt and adds
#    your public key to .age-recipients. Back the identity up in a password manager.
uv run kbeval keygen

# 2. Point at a vault. The vault must be a git repo; tag the commit to evaluate.
git -C ~/path/to/vault tag eval-v1-freeze
mkdir -p private && cp vault.example.yaml private/vault.yaml   # then edit

# 3. Questions. Either unseal the existing set (needs the key) ...
uv run kbeval unseal
#    ... or bring your own: one JSON object per line in private/questions/questions.jsonl
#    with id, question, type, domain, gold_paths, reference_answer.

# 4. Snapshot: the tag's tree -> cache/snapshot/<tag>/, corpus rules from vault.yaml,
#    secrets redacted; fails if any high-confidence hit is left
uv run kbeval snapshot
uv run kbeval scan ~/path/to/folder   # same secret patterns on any folder; details go to private/
uv run kbeval profile           # numbers-only vault statistics -> results/vault_profile.json
uv run kbeval questions         # question-set statistics -> results/question_stats.json
uv run kbeval report vault      # -> results/vault_profile.html
uv run kbeval report questions  # -> results/question_stats.html
#    Variants                                                       (planned)
uv run kbeval build       # A0, C, D index from the snapshot

# 5. Run and score                                                 (planned)
uv run kbeval run --arms A1,B,C,D --runs 3
uv run kbeval score
uv run kbeval report eval   # (planned) one page: vault, questions and run results

# 6. Seal everything private before committing
uv run kbeval seal
uv run kbeval status      # question count + sha256, sealing state
```

To run on another vault, steps 2 and 3 are the only ones that change: a new `private/vault.yaml` and that vault's own question set.

## Privacy rules

- `private/` and `cache/` are git-ignored. Commit only after `kbeval seal`.
- The age identity never enters the repo, a cloud session or a prompt.
- Console output shows opaque ids (`Q017`, `run-0042`) and counts, not note text.
- Secrets are scrubbed when the snapshot is built; the live vault is never modified.
- **Check attachments yourself.** The scrubber reads text only, so images, PDFs and slides reach the agent as they are. Before the first run, review what `kbeval snapshot` keeps under `attachments/` (only files a note references, minus those used only by folders listed in `drop_if_only_referenced_from`) and add anything you won't share with the model provider to `corpus.attachments.deny` in `vault.yaml`.
- Running the eval sends note text to the model provider, as normal use of the vault with Claude does. Encryption does not cover that boundary.
