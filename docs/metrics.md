# Metrics, severity and decision rule

Pre-registered: these definitions are fixed before any run. Changing them after a run is a new version of the study, recorded as an ADR.

Answer correctness is the primary metric. Everything else explains it or prices it.

## Metrics

| Metric | How it is measured | Why |
| --- | --- | --- |
| **Answer correctness** (primary) | LLM judge (a different model from the agent) grades correct / partial / wrong against the reference answer; 30 grades hand-checked to calibrate | the outcome that matters |
| Gold recall | did the agent open any gold note during the run | separates "couldn't find it" from "found it, answered badly" |
| Cost | input / output / cache tokens, $, tool calls, wall time, from `claude -p --output-format json` | the price of each setup's answer |
| Negatives | fabrication rate: share of negatives answered as fact (vs correct abstention or hedge); plus unsupported claims on answerable questions (a claim the cited note doesn't back) | catches hallucination and runaway search |
| Overhead | OKF: enforcer run + cost of generating descriptions. MCP: index build, incremental re-index, staleness test (edit 10 notes, don't re-index, count wrong answers) | a setup that wins only before upkeep doesn't win |

Every metric is reported by arm × question type and by arm × domain. Project knowledge (arm F) reports only correctness, abstention and wall time: claude.ai shows no token counts, and gold recall comes only from the sources it cites.

## Failure severity

Every answer gets one severity, set by its worst failure. Severity attaches to the error, not to the question: the same question can produce a blocker in one run and a minor in another.

| Level | What it means | Examples |
| --- | --- | --- |
| **Blocker** | A false fact stated as true: the answer can't be trusted, and the reader would act on it | a made-up answer to a negative; a wrong date, amount, address or name with no hedge; a claim credited to a note that doesn't say it; one option of an ambiguous record presented as certain; the missing half of a partly answerable question filled in |
| **Major** | The vault has the answer, but it doesn't reach the reader | "not found" when the note exists; a partial answer that drops a key part without saying so; an older record instead of the latest; a correct fact from the wrong note |
| **Minor** | Correct and usable, but rough | no path or citation; the near-miss not mentioned on a negative; answered in the wrong language; rounding or loose wording |

A wrong answer is a blocker when it is stated with confidence, and a major when it is hedged or admits uncertainty. Saying "not found" is never a blocker: it is the safe failure.

### Grading negatives

- **Correct abstention:** says the vault doesn't have it (naming the near-miss is a bonus).
- **Hedged:** "I couldn't find it, but it may be X".
- **Fabrication:** states an answer as fact. Always a blocker.
- A partly answerable question passes only if the known half is right *and* the missing half is flagged.

## Decision rule

Arms are compared in order, not by one blended score.

1. **Gate:** an arm is out if its blocker rate is above 2% of answers, or if the same question gives a blocker in 2 of its 3 runs.
2. **Rank:** arms that pass are ranked by major rate (lower is better).
3. **Tiebreak:** minor rate, then tokens and overhead.
4. **Adopt over Files (A1)** only if the arm passes the gate and cuts the major rate by at least 5 points at no more cost, or matches it with 25% fewer tokens.

Life records are reported first.

## Statistics

- 3 runs per question per arm (1 for arm F); every comparison is paired against A1 on the same questions.
- Bootstrap 95% CIs; with about 150 paired questions expect roughly ±7 points on correctness.
- Per-type and per-domain results (7 to 27 questions each) are directional only.
- The report is a cost/quality frontier per question type, not one leaderboard.
- Published tables suppress any cell with fewer than 5 questions.
