"""Question-set statistics: composition of the locked set and how its gold notes compare to the vault.

`kbeval questions` reads private/questions/questions.jsonl and cache/note_features.json
(written by `kbeval profile`) and writes results/question_stats.json: counts and rates only.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path


def _share(n: int, d: int) -> float:
    return round(n / d, 3) if d else 0.0


def _median(values: list[float]) -> float:
    return statistics.median(values) if values else 0


def build(questions: Path, features_path: Path | None = None, lock: Path | None = None) -> dict:
    raw = questions.read_bytes()
    rows = [json.loads(x) for x in raw.splitlines() if x.strip()]
    def count(key: str) -> dict:
        return dict(sorted(Counter(str(r.get(key)) for r in rows).items()))

    stats: dict = {
        "card": "question set",
        "questions": len(rows),
        "sha256_plaintext": hashlib.sha256(raw).hexdigest(),
        "locked": bool(lock and lock.exists() and json.loads(lock.read_text()).get("sha256") == hashlib.sha256(raw).hexdigest()),
        "by_type": count("type"),
        "by_domain": count("domain"),
        "by_question_language": count("question_language"),
        "by_language_cell": count("language_cell") if any("language_cell" in r for r in rows) else {},
        "flags": dict(Counter(f for r in rows for f in r.get("flags", []))),
        "answerable": count("answerable"),
        "gold_paths_per_question": {
            "median": _median([len(r.get("gold_paths", [])) for r in rows if r.get("type") != "negative"]),
            "max": max((len(r.get("gold_paths", [])) for r in rows), default=0),
        },
        "type_by_domain": {
            d: dict(Counter(r["type"] for r in rows if r.get("domain") == d)) for d in sorted({r.get("domain") for r in rows})
        },
    }
    if features_path and features_path.exists():
        feats = json.loads(features_path.read_text(encoding="utf-8"))
        gold = sorted({g for r in rows for g in r.get("gold_paths", []) if g in feats})
        vault = list(feats.values())
        g = [feats[x] for x in gold]
        stats["gold_vs_vault"] = {
            "gold_notes": len(gold),
            "words_median": {"vault": _median([f["words"] for f in vault]), "gold": _median([f["words"] for f in g])},
            "in_degree_median": {"vault": _median([f["in_degree"] for f in vault]), "gold": _median([f["in_degree"] for f in g])},
            "orphan_share": {"vault": _share(sum(f["orphan"] for f in vault), len(vault)),
                             "gold": _share(sum(f["orphan"] for f in g), len(g))},
            "description_share": {"vault": _share(sum(f["description"] for f in vault), len(vault)),
                                  "gold": _share(sum(f["description"] for f in g), len(g))},
            "language_share": {
                "vault": {k: _share(v, len(vault)) for k, v in sorted(Counter(f["language"] for f in vault).items())},
                "gold": {k: _share(v, len(g)) for k, v in sorted(Counter(f["language"] for f in g).items())},
            },
        }
    return stats
