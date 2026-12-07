"""Resolve the gold paths in questions.jsonl against the vault's freeze tag.

Usage:
  python3 scripts/resolve_gold_paths.py VAULT_DIR TAG QUESTIONS_JSONL [--root notes] [--write]

Reads the file list with `git ls-tree` at TAG (read-only; the vault is not
touched). Each gold path written in the doc (relative to --root, possibly
shortened with "SE/", "…/" or a trailing "…") is matched to exactly one .md
file at the tag:
  0. aliases from private/questions/path_aliases.json ({"PF Part 1": "Project Future — Part 1*"})
  1. exact path under the root
  2. glob ("*") on the path suffix: every match is gold
  3. a segment starting with "-" swaps the trailing number of the previous path (DPSE-4217, -4359)
  4. file whose path ends with the written path; then whose name equals, then starts with,
     the last segment (text before "…" when shortened)
Gold notes under --stub-max-bytes (default 200) are reported: stubs are never gold.
Several hits that are copies of one note (same file name) are all kept as gold.
Prints ids and counts only. With --write, rewrites QUESTIONS_JSONL with
vault-relative "gold_paths", keeps the originals as "gold_paths_doc", and
sets "paths_resolved". Ambiguous or missing paths are left as written.
"""

from __future__ import annotations

import fnmatch
import json
import re
import subprocess
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path, PurePosixPath

ELLIPSIS = ("…", "...")


def norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).strip().casefold()


def list_files(vault: str, tag: str) -> dict[str, int]:
    """Path -> size in bytes for every .md file at the tag."""
    out = subprocess.run(
        ["git", "-C", vault, "ls-tree", "-r", "-l", "-z", tag],
        check=True, capture_output=True,
    ).stdout.decode("utf-8")
    sizes = {}
    for entry in filter(None, out.split("\0")):
        meta, path = entry.split("\t", 1)
        if path.endswith(".md"):
            sizes[path] = int(meta.split()[3])
    return sizes


def list_all(vault: str, tag: str) -> list[str]:
    out = subprocess.run(
        ["git", "-C", vault, "ls-tree", "-r", "-z", "--name-only", tag],
        check=True, capture_output=True,
    ).stdout.decode("utf-8")
    return [p for p in out.split("\0") if p]


def resolve(p: str, files: set[str], by_name: dict[str, list[str]], root: str) -> list[str]:
    p = p.strip().removesuffix(".md")
    exact = f"{root}/{p}.md" if root else f"{p}.md"
    if exact in files:
        return [exact]
    if "*" in p:
        pat = "*" + p.lstrip("*") + ".md"
        hits = sorted(f for f in files if fnmatch.fnmatchcase(f, pat))
        if not hits:  # folders written loosely: match the file name only
            npat = PurePosixPath(p).name + ".md"
            hits = sorted(f for f in files if fnmatch.fnmatchcase(PurePosixPath(f).name, npat))
        return hits
    if not any(e in p for e in ELLIPSIS):
        tail = [f for f in files if f.endswith("/" + p + ".md")]
        if tail:
            return tail
    name = PurePosixPath(p).name
    for e in ELLIPSIS:
        if e in name:
            name = name.split(e)[0].rstrip(" —-")
    key = norm(name)
    if not key:
        return []
    hits = by_name.get(key, [])
    if hits:
        return hits
    return [f for n, fs in by_name.items() if n.startswith(key) for f in fs]


def copies_of_one_note(hits: list[str]) -> bool:
    return len({PurePosixPath(h).name for h in hits}) == 1


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    vault, tag, qpath = args[:3]
    root = "notes"
    if "--root" in sys.argv:
        root = sys.argv[sys.argv.index("--root") + 1]
        args = [a for a in args if a != root]
    write = "--write" in sys.argv

    sizes = list_files(vault, tag)
    all_files = set(sizes) | set(list_all(vault, tag))  # full vault paths, e.g. attachments/
    files = [f for f in sizes if not root or f.startswith(root + "/")]
    stub_max = 200
    if "--stub-max-bytes" in sys.argv:
        stub_max = int(sys.argv[sys.argv.index("--stub-max-bytes") + 1])
    fileset = set(files)
    by_name: dict[str, list[str]] = defaultdict(list)
    for f in files:
        by_name[norm(PurePosixPath(f).stem)].append(f)

    aliases: dict[str, str] = {}
    apath = PurePosixPath(qpath).parent / "path_aliases.json"
    try:
        aliases = json.loads(Path(apath).read_text(encoding="utf-8"))
    except FileNotFoundError:
        pass

    lines = Path(qpath).read_text(encoding="utf-8").splitlines()
    rows = [json.loads(ln) for ln in lines if ln.strip()]
    stats = defaultdict(list)
    for r in rows:
        doc_paths = r.get("gold_paths_doc", r.get("gold_paths", []))
        resolved, ok, prev = [], True, None
        for p in doc_paths:
            q = aliases.get(p.strip(), p)
            if q.startswith("-") and prev:
                q = re.sub(r"-\d+(?=[^/]*$)", q, prev, count=1)
                q = PurePosixPath(q).with_suffix("").as_posix().split(" — ")[0]
                q = q.removeprefix(root + "/") if root else q
            hits = [q] if q in all_files else resolve(q, fileset, by_name, root)
            if hits and ("*" in q or copies_of_one_note(hits) or len(hits) == 1):
                resolved.extend(hits)
                prev = hits[0]
            else:
                ok = False
                stats["missing" if not hits else "ambiguous"].append(r["id"])
                resolved.append(p)
                prev = None
        if not doc_paths and r.get("type") != "negative":
            stats["no_gold"].append(r["id"])
        r["gold_paths_doc"] = doc_paths
        if r.get("type") == "negative":
            # a negative has no gold note; what it names is the near-miss
            r["near_miss_paths"], r["gold_paths"] = resolved, []
        else:
            r["gold_paths"] = resolved
            if any(g.endswith(".md") and sizes.get(g, stub_max) < stub_max for g in resolved):
                stats["stub_gold"].append(r["id"])
        r["paths_resolved"] = ok
        r["freeze_tag"] = tag

    total = sum(len(r["gold_paths_doc"]) for r in rows)
    print(f"{len(files)} notes at {tag}; {len(rows)} questions; {total} gold paths")
    print(f"questions fully resolved: {sum(r['paths_resolved'] for r in rows)}")
    for k, ids in stats.items():
        print(f"{k}: {len(ids)} -> {' '.join(sorted(set(ids)))}")
    if write:
        with open(qpath, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"wrote {qpath}")


if __name__ == "__main__":
    main()
