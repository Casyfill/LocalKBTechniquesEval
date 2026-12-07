# Roadmap

Optional work that is not needed for the first eval run. Each item says why it matters and what done looks like.

## Language detection: pluggable detectors

**Now:** `kbeval profile` labels each note ru / en / mixed / unknown by the share of Cyrillic vs Latin letters in its prose (code, URLs, links and HTML stripped). It is fast and dependency-free, but it can't tell English from other Latin-script languages, can't split a note into sections, and calls a short note "unknown".

**Planned:** an optional detector behind a uv extra, e.g. `uv sync --extra lang`, chosen in `vault.yaml`:

```yaml
profile:
  language_detector: script        # default, no dependencies
  # language_detector: lingua      # optional extra
```

Candidates to evaluate (not yet tested here): `lingua-language-detector` (good on short text, pure Python wheels), fastText `lid.176` (fast, large model file), `gcld3`, `langid`. Pick on accuracy for short mixed RU/EN notes and on install weight.

**Done when:** detector is selectable per vault, the profile records which detector produced the language numbers, and per-section detection can mark a note as mixed only when sections differ.

## Orphans reachable through Bases and Dataview

**Now:** orphan = no wikilink or markdown link in or out. Many such notes are surfaced by Bases or Dataview queries.

**Planned:** parse `.base` files and Dataview blocks, resolve which notes their filters select, and report "orphans not reachable by any query" next to the plain orphan share.

## Embedding clusters

Filled in `vault_profile.json` once the D (semantic search) index exists: cluster count and silhouette on note embeddings.

## Combined eval report

`kbeval report eval`: one page joining the vault profile, question stats and run results (per arm × type × domain, severity rates, cost frontier).
