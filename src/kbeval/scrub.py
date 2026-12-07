"""Secret detection and redaction for vault text.

Never stores or prints raw values: a hit is (kind, file, line, sha256[:12], masked preview).
`redact()` replaces high-confidence kinds with [scrubbed:<kind>]; `scan()` finds what is left.
Patterns come from the 2026-12 vault scan (EN + RU labels).
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

TEXT_SUFFIXES = {".md", ".canvas", ".base", ".txt", ".json", ".ipynb", ".py",
                 ".ledger", ".csv", ".yaml", ".yml", ".html"}

# Links and embeds are stripped before matching: URLs and file names look like secrets.
STRIP = re.compile(r"(?:https?|ftp)://(?![^\s/@]+:[^\s/@]+@)\S+|!?\[\[[^\]]*\]\]|\]\([^)]*\)")

PATTERNS: list[tuple[str, str]] = [
    ("password", r"(?i)(?:\bpass(?:word|wd|phrase)\b|\bпарол\w*)\s*[:=\-–—]\s*`?([^\s`]+)|(?:\bpass\b|\bpwd\b|\bpw\b)\s*[:=]\s*`?([^\s`]+)"),
    ("labelled_secret", r"(?i)(?<!\{)\b(?:api[_ -]?key|apikey|secret(?: access key)?|token|access[_ -]?key|client[_ -]?se[cv]ret|private[_ -]?key|recovery (?:code|key|phrase)|seed phrase|мнемони\w*)\b\W{0,4}[:=]\s*[`\"']?([^\s`\"']+)"),
    ("codeword", r"(?i)(?:кодовое слово|code ?word)\s*[:=]\s*(\S+)"),
    ("security_q_heading", r"(?i)(security question|secret question|контрольн\w* вопрос)"),
    ("openai_anthropic", r"\b(sk-(?:ant-)?[A-Za-z0-9_\-]{20,})"),
    ("github", r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("dockerhub", r"\b(dckr_pat_[A-Za-z0-9_\-]{20,})"),
    ("databricks", r"\b((?:dapi|dose)[a-f0-9]{32})\b"),
    ("aws_key_id", r"\b((?:AKIA|ASIA)[0-9A-Z]{16})\b"),
    ("aws_secret_arn", r"(arn:aws:secretsmanager:[\w-]+:\d{12}:secret:\S+)"),
    ("slack", r"\b(xox[abposr]-[A-Za-z0-9-]{10,})"),
    ("google", r"\b(AIza[0-9A-Za-z_\-]{35})\b"),
    ("pem", r"(-----BEGIN [A-Z ]*PRIVATE KEY-----)"),
    ("wireguard", r"(?i)PrivateKey\W+([A-Za-z0-9+/]{42,43}=)"),
    ("url_creds", r"([a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@)"),
    ("card", r"\b((?:\d[ -]?){13,19})\b"),
    ("iban", r"\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?)\b"),
    ("ssn", r"\b(\d{3}-\d{2}-\d{4})\b"),
    ("labelled_number", r"(?i)(?:account|acct|policy|member id|uscis|инн|снилс|паспорт|сч[её]т)\s*(?:no\.?|number|#|№)?\s*[:=#№]?\s*`?([A-Z0-9][A-Z0-9 \-]{4,})"),
    ("crypto_addr", r"\b(T[1-9A-HJ-NP-Za-km-z]{33}|0x[a-fA-F0-9]{40})\b"),
    ("high_entropy", r"(?<![\w/.\-])([A-Za-z0-9+/_\-]{32,})(?![\w/.\-])"),
    ("hex", r"\b([a-f0-9]{32,64})\b"),
]
COMPILED = [(k, re.compile(p)) for k, p in PATTERNS]
KINDS = [k for k, _ in PATTERNS]


@dataclass
class Hit:
    kind: str
    file: str
    line: int
    sha: str
    preview: str


def _luhn(s: str) -> bool:
    d = [int(c) for c in s if c.isdigit()]
    if not 13 <= len(d) <= 19:
        return False
    total = 0
    for i, x in enumerate(reversed(d)):
        if i % 2:
            x = x * 2 - (9 if x * 2 > 9 else 0)
        total += x
    return total % 10 == 0


def _iban_ok(s: str) -> bool:
    s = s.replace(" ", "")
    r = s[4:] + s[:4]
    try:
        return int("".join(str(int(c, 36)) for c in r)) % 97 == 1
    except ValueError:
        return False


def _entropy(s: str) -> float:
    c, n = Counter(s), len(s)
    return -sum(v / n * math.log2(v / n) for v in c.values())


def _keep(kind: str, v: str, line: str) -> bool:
    if v.startswith(("[scrubbed:", "[secret")):
        return False
    if kind == "card":
        return _luhn(v)
    if kind == "iban":
        return _iban_ok(v)
    if kind == "high_entropy":
        return _entropy(v) >= 4.0 and all(re.search(p, v) for p in (r"\d", r"[A-Z]", r"[a-z]"))
    if kind == "hex":
        return _entropy(v) >= 3.3 and "sha256" not in line
    return True


def _mask(kind: str, v: str) -> str:
    d = re.sub(r"\D", "", v)
    if kind in ("card", "iban", "ssn", "labelled_number") and len(d) >= 4:
        return "••••" + d[-4:]
    return v[:2] + "••••" + f" ({len(v)})"


def sha12(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()[:12]


def _matches(line: str, kinds: set[str] | None):
    clean = STRIP.sub(lambda m: " " * len(m.group(0)), line)  # keep offsets aligned
    for kind, rx in COMPILED:
        if kinds is not None and kind not in kinds:
            continue
        for m in rx.finditer(clean):
            g = next(i for i in range(1, (rx.groups or 0) + 1) if m.group(i) is not None)
            v = m.group(g)
            if _keep(kind, v, clean):
                yield kind, m.start(g), m.end(g), v


def scan_text(text: str, file: str = "", kinds: set[str] | None = None) -> list[Hit]:
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        for kind, _, _, v in _matches(line, kinds):
            hits.append(Hit(kind, file, i, sha12(v), _mask(kind, v)))
    return hits


def redact_text(text: str, kinds: set[str], allow: frozenset[str] | set[str] = frozenset()) -> tuple[str, int]:
    out, n = [], 0
    for line in text.splitlines(keepends=True):
        spans = sorted((s, e, k) for k, s, e, v in _matches(line, kinds) if sha12(v) not in allow)
        merged: list[list] = []  # overlapping hits become one span, named by the widest
        for s, e, k in spans:
            if merged and s < merged[-1][1]:
                m = merged[-1]
                if e - s > m[3]:
                    m[2], m[3] = k, e - s
                m[1] = max(m[1], e)
            else:
                merged.append([s, e, k, e - s])
        for s, e, k, _ in reversed(merged):
            line = line[:s] + f"[scrubbed:{k}]" + line[e:]
            n += 1
        out.append(line)
    return "".join(out), n


def is_text(path: Path) -> bool:
    return path.suffix.lower() in TEXT_SUFFIXES


def scan_tree(root: Path, kinds: set[str] | None = None) -> list[Hit]:
    hits: list[Hit] = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and is_text(p):
            text = p.read_text(encoding="utf-8", errors="ignore")
            hits += scan_text(text, p.relative_to(root).as_posix(), kinds)
    return hits


def load_allowlist(path: Path | None) -> set[str]:
    if not path or not path.exists():
        return set()
    return {ln.split()[0] for ln in path.read_text().splitlines() if ln.strip() and not ln.startswith("#")}


def as_dicts(hits: list[Hit]) -> list[dict]:
    return [asdict(h) for h in hits]
