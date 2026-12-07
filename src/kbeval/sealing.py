"""Seal private/ into sealed/ with age (via pyrage), and back.

- Recipients (public keys) live in .age-recipients, committed.
- The identity (private key) lives outside the repo: $KBEVAL_IDENTITY or
  ~/.config/kbeval/identity.txt. It never enters git, a cloud session or a prompt.
- sealed/manifest.json records the sha256 of each plaintext file, so an
  unchanged file is not re-encrypted (age output is randomized) and the
  question-set hash can be published.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pyrage

ROOT = Path.cwd()
PRIVATE = ROOT / "private"
SEALED = ROOT / "sealed"
RECIPIENTS = ROOT / ".age-recipients"
MANIFEST = SEALED / "manifest.json"


def identity_path() -> Path:
    default = Path.home() / ".config" / "kbeval" / "identity.txt"
    return Path(os.environ.get("KBEVAL_IDENTITY", default)).expanduser()


def keygen() -> None:
    path = identity_path()
    if path.exists():
        raise SystemExit(f"identity already exists at {path}; not overwriting")
    ident = pyrage.x25519.Identity.generate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(ident) + "\n")
    path.chmod(0o600)
    pub = str(ident.to_public())
    with RECIPIENTS.open("a") as f:
        f.write(pub + "\n")
    print(f"identity written to {path} (back it up in your password manager)")
    print(f"public key added to {RECIPIENTS.name}: {pub}")


def _recipients() -> list:
    if not RECIPIENTS.exists():
        raise SystemExit("no .age-recipients; run `uv run kbeval keygen` first")
    keys = [ln.strip() for ln in RECIPIENTS.read_text().splitlines()]
    return [pyrage.x25519.Recipient.from_str(k) for k in keys if k and not k.startswith("#")]


def _identity():
    path = identity_path()
    if not path.exists():
        raise SystemExit(f"no identity at {path}; set KBEVAL_IDENTITY or run keygen")
    line = next(ln for ln in path.read_text().splitlines() if ln.startswith("AGE-SECRET-KEY-"))
    return pyrage.x25519.Identity.from_str(line)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_manifest() -> dict:
    return json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}


def seal() -> None:
    recips = _recipients()
    manifest = _load_manifest()
    changed = 0
    for src in sorted(p for p in PRIVATE.rglob("*") if p.is_file()):
        rel = src.relative_to(PRIVATE).as_posix()
        data = src.read_bytes()
        digest = _sha256(data)
        dst = SEALED / f"{rel}.age"
        if manifest.get(rel) == digest and dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(pyrage.encrypt(data, recips))
        manifest[rel] = digest
        changed += 1
    MANIFEST.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"sealed {changed} changed file(s); {len(manifest)} tracked")


def unseal(force: bool = False) -> None:
    ident = _identity()
    restored = 0
    for src in sorted(SEALED.rglob("*.age")):
        rel = src.relative_to(SEALED).as_posix()[: -len(".age")]
        data = pyrage.decrypt(src.read_bytes(), [ident])
        dst = PRIVATE / rel
        if dst.exists() and dst.read_bytes() != data and not force:
            print(f"skip {rel}: plaintext differs (use --force to overwrite)")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        restored += 1
    print(f"unsealed {restored} file(s) into private/")
