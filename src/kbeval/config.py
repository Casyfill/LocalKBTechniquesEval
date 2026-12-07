"""Load private/vault.yaml: the only place vault specifics live."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_PATH = Path("private/vault.yaml")


@dataclass
class VaultConfig:
    vault_path: Path
    freeze_tag: str
    include: list[str]
    exclude: list[str] = field(default_factory=list)
    note_globs: list[str] = field(default_factory=lambda: ["*.md"])
    stub_max_bytes: int = 200
    redact: list[str] = field(default_factory=list)
    report_only: list[str] = field(default_factory=list)
    allowlist: Path | None = None
    attachments_dir: str | None = None
    attachments_only_referenced: bool = True
    attachments_drop_if_only_from: list[str] = field(default_factory=list)
    attachments_deny: list[str] = field(default_factory=list)


def load(path: Path = DEFAULT_PATH) -> VaultConfig:
    if not path.exists():
        raise SystemExit(f"{path} not found: copy vault.example.yaml there and fill it in")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    corpus, scrub = raw.get("corpus", {}), raw.get("scrub", {})
    att = corpus.get("attachments", {}) or {}
    return VaultConfig(
        vault_path=Path(raw["vault_path"]).expanduser(),
        freeze_tag=raw["freeze_tag"],
        include=corpus.get("include", ["*"]),
        exclude=corpus.get("exclude", []),
        note_globs=corpus.get("note_globs", ["*.md"]),
        stub_max_bytes=int(corpus.get("stub_max_bytes", 200)),
        redact=scrub.get("redact", []),
        report_only=scrub.get("report_only", []),
        allowlist=Path(scrub["allowlist"]) if scrub.get("allowlist") else None,
        attachments_dir=att.get("dir"),
        attachments_only_referenced=bool(att.get("only_referenced", True)),
        attachments_drop_if_only_from=att.get("drop_if_only_referenced_from", []),
        attachments_deny=att.get("deny", []),
    )
