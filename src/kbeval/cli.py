"""Command line entry point: `uv run kbeval <command>`.

Implemented: keygen, seal, unseal, status, snapshot, scan, profile, questions, report.
Planned (stubs): build, run, score.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from kbeval import sealing

PLANNED = {
    "build": "build variants (A0 stripped, C OKF-complete, D index) from the snapshot",
    "run": "run arms over the locked question set; transcripts go to private/runs/",
    "score": "judge answers, assign blocker / major / minor, bootstrap CIs",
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
    pr = sub.add_parser("profile", help="numbers-only vault statistics -> results/vault_profile.json")
    pr.add_argument("--config", default="private/vault.yaml")
    pr.add_argument("--snapshot", help="snapshot folder (default cache/snapshot/<freeze_tag>)")
    pr.add_argument("--out", default="results/vault_profile.json")
    qs = sub.add_parser("questions", help="question-set statistics -> results/question_stats.json")
    qs.add_argument("--questions", default="private/questions/questions.jsonl")
    qs.add_argument("--features", default="cache/note_features.json")
    qs.add_argument("--lock", default="results/questions.lock.json")
    qs.add_argument("--out", default="results/question_stats.json")
    rp = sub.add_parser("report", help="render a stats file as one self-contained HTML page")
    rp.add_argument("which", choices=["vault", "questions"], help="eval report will join these later")
    rp.add_argument("--src", help="input JSON (default results/vault_profile.json or results/question_stats.json)")
    rp.add_argument("--out", help="output HTML (default next to the input)")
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
    elif args.cmd == "profile":
        from kbeval import config, profile

        cfg = config.load(Path(args.config))
        snap = Path(args.snapshot) if args.snapshot else Path("cache/snapshot") / cfg.freeze_tag
        if not snap.exists():
            raise SystemExit(f"{snap} not found: run `uv run kbeval snapshot` first")
        data, features = profile.build(snap, cfg)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        feats = Path("cache/note_features.json")
        feats.parent.mkdir(parents=True, exist_ok=True)
        feats.write_text(json.dumps(features, ensure_ascii=False))
        print(f"wrote {out}: {data['size']['notes']} notes (per-note features in {feats}, git-ignored)")
    elif args.cmd == "questions":
        from kbeval import questions

        data = questions.build(Path(args.questions), Path(args.features), Path(args.lock))
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {out}: {data['questions']} questions")
    elif args.cmd == "report":
        from kbeval import report

        default = {"vault": "results/vault_profile.json", "questions": "results/question_stats.json"}[args.which]
        src = Path(args.src or default)
        report.write(args.which, src, Path(args.out) if args.out else src.with_suffix(".html"))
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
