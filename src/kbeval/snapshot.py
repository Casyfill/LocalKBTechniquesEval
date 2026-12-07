"""Build the scrubbed corpus snapshot from the freeze tag.

1. `git archive <tag>` (the tag's tree only; history never reaches the eval)
2. keep files matching corpus.include and not corpus.exclude; refuse any _private path
3. redact high-confidence secrets in text files
4. re-scan the snapshot; any hit not in the allowlist fails the build
   (report-only kinds such as high_entropy are counted for review but don't fail)
5. write cache/snapshot/<tag>/ and a numbers-only manifest to results/
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
import urllib.parse
from collections import Counter
from pathlib import Path, PurePosixPath

from kbeval import scrub
from kbeval.config import VaultConfig

CACHE = Path("cache/snapshot")
PRIVATE_REPORT = Path("private/scrub_report.jsonl")
MANIFEST = Path("results/snapshot_manifest.json")


def _match(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def selected(path: str, cfg: VaultConfig) -> bool:
    if "_private" in PurePosixPath(path).parts:
        return False
    return _match(path, cfg.include) and not _match(path, cfg.exclude)


_WIKILINK = re.compile(r"!?\[\[([^\]|#^]+)")
_MDLINK = re.compile(r"\]\(([^)\s]+)\)")


def attachment_refs(notes: dict[str, str], attachments: list[str]) -> dict[str, set[str]]:
    """Attachment path -> notes that embed or link it (by full path, or by file name as Obsidian resolves)."""
    by_name: dict[str, list[str]] = {}
    for a in attachments:
        name = PurePosixPath(a).name.lower()
        by_name.setdefault(name, []).append(a)
        by_name.setdefault(PurePosixPath(a).stem.lower(), []).append(a)
    full = set(attachments)
    refs: dict[str, set[str]] = {}
    for note, text in notes.items():
        targets = _WIKILINK.findall(text) + [urllib.parse.unquote(x) for x in _MDLINK.findall(text)]
        for t in targets:
            t = t.strip()
            hits = [t] if t in full else by_name.get(PurePosixPath(t).name.lower(), [])
            for a in hits:
                refs.setdefault(a, set()).add(note)
    return refs


def keep_attachments(cfg: VaultConfig, notes: dict[str, str], attachments: list[str]) -> tuple[set[str], Counter]:
    """Apply the attachment rules: referenced only, drop if only referenced from listed folders, deny list."""
    stats: Counter = Counter()
    refs = attachment_refs(notes, attachments)
    keep = set()
    for a in attachments:
        if _match(a, cfg.attachments_deny):
            stats["attachments_denied"] += 1
            continue
        users = refs.get(a, set())
        if cfg.attachments_only_referenced and not users:
            stats["attachments_unreferenced"] += 1
            continue
        if users and cfg.attachments_drop_if_only_from and all(
            _match(u, cfg.attachments_drop_if_only_from) for u in users
        ):
            stats["attachments_only_from_excluded_topics"] += 1
            continue
        keep.add(a)
    return keep, stats


def tag_commit(cfg: VaultConfig) -> str:
    return subprocess.run(
        ["git", "-C", str(cfg.vault_path), "rev-parse", f"{cfg.freeze_tag}^{{commit}}"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def archive(cfg: VaultConfig) -> tarfile.TarFile:
    data = subprocess.run(
        ["git", "-C", str(cfg.vault_path), "archive", "--format=tar", cfg.freeze_tag],
        check=True, capture_output=True,
    ).stdout
    return tarfile.open(fileobj=io.BytesIO(data))


def build(cfg: VaultConfig, accept_remaining: bool = False) -> int:
    commit = tag_commit(cfg)
    out = CACHE / cfg.freeze_tag
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    allow = scrub.load_allowlist(cfg.allowlist)
    redact_kinds = set(cfg.redact)
    stats: Counter = Counter()
    tree_hash = hashlib.sha256()

    with archive(cfg) as tar:
        members = [m for m in sorted(tar.getmembers(), key=lambda m: m.name) if m.isfile()]
        chosen = [m for m in members if selected(m.name, cfg)]
        stats["excluded"] += len(members) - len(chosen)
        if cfg.attachments_dir:
            prefix = cfg.attachments_dir.rstrip("/") + "/"
            att = [m.name for m in chosen if m.name.startswith(prefix)]
            notes = {
                m.name: tar.extractfile(m).read().decode("utf-8", errors="ignore")
                for m in chosen
                if _match(m.name, cfg.note_globs)
            }
            keep, att_stats = keep_attachments(cfg, notes, att)
            stats.update(att_stats)
            chosen = [m for m in chosen if not m.name.startswith(prefix) or m.name in keep]
            stats["attachments_kept"] = len(keep)
        for m in chosen:
            raw = tar.extractfile(m).read()
            dest = out / m.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if scrub.is_text(dest):
                text, n = scrub.redact_text(raw.decode("utf-8", errors="replace"), redact_kinds, allow)
                stats["redactions"] += n
                stats["files_redacted"] += bool(n)
                raw = text.encode("utf-8")
            dest.write_bytes(raw)
            tree_hash.update(m.name.encode() + b"\0" + hashlib.sha256(raw).digest())
            is_note = _match(m.name, cfg.note_globs)
            stats["notes" if is_note else "other_files"] += 1
            stats["stubs"] += is_note and len(raw) < cfg.stub_max_bytes

    found = [h for h in scrub.scan_tree(out, set(cfg.redact) | set(cfg.report_only)) if h.sha not in allow]
    # Only redact kinds can fail the build; report-only kinds are listed for review.
    remaining = [h for h in found if h.kind in redact_kinds]
    review = Counter(h.kind for h in found if h.kind not in redact_kinds)
    PRIVATE_REPORT.parent.mkdir(parents=True, exist_ok=True)
    PRIVATE_REPORT.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in scrub.as_dicts(found)))

    if remaining and accept_remaining and cfg.allowlist:
        cfg.allowlist.parent.mkdir(parents=True, exist_ok=True)
        with cfg.allowlist.open("a") as f:
            for h in remaining:
                f.write(f"{h.sha} {h.kind}\n")
        print(f"added {len(remaining)} reviewed hit(s) to {cfg.allowlist}")
        remaining = []

    manifest = {
        "freeze_tag": cfg.freeze_tag,
        "commit": commit,
        "snapshot_sha256": tree_hash.hexdigest(),
        "notes": stats["notes"],
        "other_files": stats["other_files"],
        "stubs_below_bytes": {str(cfg.stub_max_bytes): stats["stubs"]},
        "excluded_files": stats["excluded"],
        "attachments": {k.removeprefix("attachments_"): v for k, v in stats.items() if k.startswith("attachments_")},
        "redactions": stats["redactions"],
        "files_redacted": stats["files_redacted"],
        "unresolved_scan_hits": len(remaining),
        "report_only_hits": dict(review),
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    for k, v in manifest.items():
        print(f"{k}: {v}")
    if remaining:
        kinds = Counter(h.kind for h in remaining)
        print(f"FAIL: {len(remaining)} hit(s) left after scrub {dict(kinds)}; details in {PRIVATE_REPORT}")
        print("Fix them in the vault and re-tag, add patterns, or review and rerun with --accept-remaining.")
        return 1
    return 0
