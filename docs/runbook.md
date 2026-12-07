# Runbook: from locked questions to results

The order follows the plan doc's "Order of steps". Each step says who does it, the command (✅ exists, 🔨 to be built), and what "done" looks like.
**[P]** = needs Philipp (git, decisions, his Mac/app/accounts, hand review). Everything else Claude can build or run.

## Where we are

- ✅ Vault frozen at `eval-v1-freeze` (commit 93fb5fd5, 4,670 notes).
- ✅ Questions locked: 162, sha256 `6e9dadc2…` (`results/questions.lock.json`).
- ✅ Key generated, `private/` sealed, first commit `7d98f01` made.
- ✅ Vault profile and question stats computed (`results/*.json`, `*.html`).
- ⚠️ Since that commit: `profile.py`, `questions.py`, `report.py`, roadmap and the `results/` stats are uncommitted.
- ⚠️ `cache/snapshot/` is not on disk right now; it is rebuilt from the tag in step 3.

## Stage 1: close the inputs

**1. Commit what exists [P].**
```bash
uv run ruff check . && uv run pytest
uv run kbeval seal && uv run kbeval status
git add -A && git status     # check: nothing under private/ or cache/
git commit -m "profile, question stats, html reports"
```

**2. Pre-register [P decides, Claude writes].** Settle the four open decisions, then Claude writes ADR 0002 (study design) and fills the pinned values into `docs/metrics.md`:

| Decision | Recommendation |
| --- | --- |
| OKF setup | OKF-complete (C = generated descriptions + rebuilt index.md + enforcer). Testing today's hollow OKF would test a broken OKF; A0 already covers "as is" |
| Model | one agent model for v1; judge is a different model. Small-model track later as a new batch |
| Write track | skip for v1; add later as its own arm |
| Project knowledge upload | check limits first; one file per note if it fits, else bundles per folder, recorded in the manifest |

Also pinned here: agent model id, judge model id, turn cap, Claude Code version, and the **OKF description model + prompt** (prompt file committed, its hash in the ADR).
```bash
git commit -m "pre-registration" && git tag prereg-v1     # [P]
```

## Stage 2: build the variants (all from the tag, into `cache/`)

**3. Snapshot = arm A1.** ✅
```bash
uv run kbeval snapshot   # must reproduce snapshot_sha256 f5942b95… in results/snapshot_manifest.json
```
Attachments kept were already OK'd by Philipp (deny list empty). Re-check only if the corpus rules change.

**4. A0 (stripped).** 🔨 `uv run kbeval build A0` → `cache/variants/A0/`: OKF frontmatter keys removed, template scaffolding regexes from `vault.yaml`.

**5. C (OKF-complete). This is where OKF descriptions get added.** 🔨 `uv run kbeval build C`
1. Copy the snapshot to `cache/variants/C/`. Never the live vault.
2. For every non-stub note without a `description:`, generate one with the pinned model and prompt. Cache each by `sha256(note text + prompt + model)` in `cache/okf/descriptions.jsonl`, so a rebuild costs nothing and C never drifts.
3. Fill the empty `index.md` descriptions and fix the root index the same way.
4. Run the OKF Enforcer on the copy; record its version.
5. Write `results/variant_C_manifest.json`: counts, tokens, $, model, prompt hash (numbers only). That is the OKF overhead metric.

Order inside: `--dry-run` prints note count and a cost estimate; `--limit 20` writes 20 descriptions for **[P]** to spot-check (locally, never pasted in chat); then the full run. `cache/okf/` is sealed with the rest of private data, never committed plain.

**6. D index.** 🔨 `uv run kbeval build D` → hybrid BM25 + embeddings index (frontmatter and scaffolding stripped, stubs skipped, chunked by section) + a small MCP search server. Embedding model is pinned in ADR 0002.

**7. B setup [P, on the Mac].** Open `cache/variants/A1/` as its own vault in Obsidian (the CLI needs the app running with that vault open). Never point B at the live vault.

**8. F setup [P, by hand].** Fresh claude.ai Project, upload the snapshot as decided in step 2.

## Stage 3: runs (on the Mac: `claude -p` and the Obsidian CLI live there)

🔨 To build first: `arms/<arm>/arm.yaml` for A0, A1, B, C, D, E; the neutral agent `CLAUDE.md`; `kbeval run` (`claude -p --output-format json`, `--strict-mcp-config`, explicit `--allowedTools`, no web, no memory); per-run manifest (tag, variant hashes, questions hash, model, versions).

**9. Smoke test.** `uv run kbeval run --arms A0,A1,B,C,D,E --sample 3 --runs 1`. Check transcripts land in `private/runs/`, cost and files-opened are captured.

**10. Pilot [P launches].** `uv run kbeval run --arms all --sample 20 --runs 1`, then `kbeval score`. Fix only the harness. A wrong gold answer goes to `private/questions/errata.jsonl`; `questions.jsonl` is never edited.

**11. Full run [P launches].** `uv run kbeval run --arms A0,A1,B,C,D,E --runs 3`, plus F by hand or browser (1 run), plus the staleness test for D. Then `uv run kbeval seal` and commit **[P]**.

## Stage 4: score and decide

**12. Score.** 🔨 `uv run kbeval score`: judge grades, severity (blocker/major/minor), gold recall, bootstrap CIs, paired against A1. **[P]** hand-grades 30 answers to calibrate the judge.

**13. Report.** 🔨 `uv run kbeval report eval` → one page: vault profile + question stats + results; cells under 5 questions suppressed.

**14. Retro and merge [P].** Only now decide whether OKF descriptions go into the live vault. If C wins, 🔨 `kbeval export okf` writes a patch of the cached descriptions against the tag; Philipp reviews and applies it himself.

## When can OKF descriptions touch the live vault?

Not before step 14. The variants are built from the tag, so an edit to the live vault would not change C by itself. But it breaks the rule that A1 equals the vault Philipp uses, tempts pointing B or F at the live vault, and makes the "adopt?" decision moot before the data is in.

## Build order for the 🔨 items

1. ADR 0002 + pinned prompt (after step 2 decisions)
2. `build A0`, `build C` (dry run, 20-note sample, full)
3. arms + `run` + smoke test on A0/A1/C
4. `build D` + MCP server; B arm
5. `score`, then `report eval`; `export okf` last
