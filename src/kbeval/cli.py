"""Command line entry point: `uv run kbeval <command>`.

Implemented: keygen, seal, unseal, status, snapshot, scan.
Planned (stubs): profile, build, run, score, report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from kbeval import sealing

PLANNED = {
    "profile": "compute the numbers-only vault profile card",
    "build": "build variants (A0 stripped, C OKF-complete, D index) from the snapshot",
    "run": "run arms over the locked question set; transcripts go to private/runs/",
    "score": "judge answers, assign blocker / major / minor, bootstrap CIs",
    "report": "write aggregate tables (small cells suppressed) to results/",
}


def status() -> None:
    q = Path("private/questions/questions.jsonl")
    if q.exists():
        data = q.read_bytes()
        n = sum(1 for ln in data.splitlines() if ln.strip())
        print(f"questions.jsonl: {n} questions, sha256 {hashlib.sha256(data).hexdigest()}")
    else:
        print("questions.jsonl: not present in private/ (run `uv run kbeval unseal`)")
    manifest = Path("sealed/manifest.json")
    tracked = len(json.loads(manifest.read_text())) if manifest.exists() else 0
    print(f"sealed files tracked: {tracked}")
    print(f"identity: {sealing.identity_path()} ({'found' if sealing.identity_path().exists() else 'missing'})")


def main() -> None:
    parser = argparse.ArgumentParser(prog="kbeval")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen", help="create an age identity outside the repo")
    sub.add_parser("seal", help="encrypt private/ into sealed/")
    un = sub.add_parser("unseal", help="decrypt sealed/ into private/")
    un.add_argument("--force", action="store_true")
    sub.add_parser("status", help="show question-set hash and sealing state")
    snap = sub.add_parser("snapshot", help="build the scrubbed corpus from the freeze tag into cache/")
    snap.add_argument("--config", default="private/vault.yaml")
    snap.add_argument("--accept-remaining", action="store_true",
                      help="after reviewing private/scrub_report.jsonl, allowlist the hits left")
    sc = sub.add_parser("scan", help="scan a folder for secrets; counts to console, details to private/")
    sc.add_argument("path")
    sc.add_argument("--out", default="private/scan_report.jsonl")
    for name, desc in PLANNED.items():
        sub.add_parser(name, help=f"(planned) {desc}")
    args = parser.parse_args()

    if args.cmd == "keygen":
        sealing.keygen()
    elif args.cmd == "seal":
        sealing.seal()
    elif args.cmd == "unseal":
        sealing.unseal(force=args.force)
    elif args.cmd == "status":
        status()
    elif args.cmd == "snapshot":
        from kbeval import config, snapshot

        raise SystemExit(snapshot.build(config.load(Path(args.config)), args.accept_remaining))
    elif args.cmd == "scan":
        from collections import Counter

        from kbeval import scrub

        hits = scrub.scan_tree(Path(args.path).expanduser())
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in scrub.as_dicts(hits)))
        print(f"{len(hits)} hit(s) {dict(Counter(h.kind for h in hits))}; details in {out}")
    else:
        raise SystemExit(f"`{args.cmd}` is planned, not built yet: {PLANNED[args.cmd]}")


if __name__ == "__main__":
    main()
