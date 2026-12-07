"""Convert the plan doc's Questions tab (exported as Markdown) into questions.jsonl.

Usage:  uv run scripts/import_questions_md.py private/questions/Questions.md private/questions/questions.jsonl

The output stays in private/ (git-ignored). Seal it with `uv run kbeval seal`.
Gold paths are kept as written in the doc; shortened ones (SE/..., …/...) are
flagged with "paths_resolved": false until checked against the frozen tag.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DOMAINS = {
    "L": "life_records",
    "W": "work",
    "P": "project_future",
    "G": "goals_stories",
    "A": "personal_projects",
    "C": "career",
    "K": "concepts_resources",
    "J": "journal",
    "R": "russian_mixed",
    "N": "negative",
}
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
LATIN = re.compile(r"[A-Za-z]")


def split_row(line: str) -> list[str]:
    cells = line.strip().strip("|").split("|")
    return [c.strip() for c in cells]


def gold_paths(cell: str) -> list[str]:
    paths = re.findall(r"`([^`]+)`", cell)
    return [p.strip() for p in paths]


def question_language(text: str) -> str:
    ru, en = bool(CYRILLIC.search(text)), bool(LATIN.search(text))
    return "mixed" if ru and en else "ru" if ru else "en"


def parse(md: str) -> list[dict]:
    rows: list[dict] = []
    header: list[str] | None = None
    for line in md.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = split_row(line)
        if cells and set("".join(cells)) <= set("-: "):
            continue
        if cells[0] == "ID":
            header = [c.lower() for c in cells]
            continue
        if header is None or not re.fullmatch(r"[A-Z]\d{2}", cells[0]):
            continue
        rec = dict(zip(header, cells))
        qid = rec["id"]
        out: dict = {
            "id": qid,
            "domain": DOMAINS.get(qid[0], "unknown"),
            "question": rec["question"],
            "question_language": question_language(rec["question"]),
            "reference_answer": rec.get("reference answer", ""),
        }
        if "near-miss in the vault" in rec:
            out["type"] = "negative"
            out["trap"] = rec.get("kind of trap", "")
            out["near_miss"] = rec["near-miss in the vault"]
            out["gold_paths"] = gold_paths(rec["near-miss in the vault"])
            out["answerable"] = "partly" if "partly" in out["trap"] else False
        else:
            out["type"] = rec.get("type", "")
            out["gold_paths"] = gold_paths(rec.get("gold note(s)", ""))
            out["answerable"] = "partly" if "partly" in out["type"] else True
        if "language cell" in rec:
            out["language_cell"] = rec["language cell"]
            out["twin_of"] = rec.get("twin of") or None
            if not out["type"]:
                cell = out["language_cell"].replace(" ", "")
                out["type"] = "cross-language" if cell in ("EN→RU", "RU→EN") else "language"
        out["paths_resolved"] = all(
            not p.startswith(("SE/", "…", "...", "products/", "goals/", "stories/"))
            and "…" not in p
            for p in out["gold_paths"]
        )
        rows.append(out)
    return rows


def main() -> None:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    rows = parse(src.read_text(encoding="utf-8"))
    ids = [r["id"] for r in rows]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        sys.exit(f"duplicate ids: {sorted(dupes)}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    by_domain: dict[str, int] = {}
    for r in rows:
        by_domain[r["domain"]] = by_domain.get(r["domain"], 0) + 1
    unresolved = sum(not r["paths_resolved"] for r in rows)
    print(f"{len(rows)} questions -> {dst}")
    print("by domain:", json.dumps(by_domain))
    print(f"rows with shortened gold paths to resolve: {unresolved}")


if __name__ == "__main__":
    main()
