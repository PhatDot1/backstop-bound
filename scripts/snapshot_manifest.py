#!/usr/bin/env python3
"""Write or verify the hash manifest of a raw snapshot.

The raw API responses under ``data/raw/<snapshot-id>/`` are not redistributed
(see ``DATA.md``). What is published instead is a manifest that identifies the
snapshot the paper used: one line per file with its path relative to the
snapshot folder, its size in bytes and its SHA-256.

    python scripts/snapshot_manifest.py                 # write data/manifests/<id>.sha256.csv
    python scripts/snapshot_manifest.py --verify        # compare a local copy against the manifest
    python scripts/snapshot_manifest.py --snapshot ID   # a snapshot other than the newest

A snapshot collected again with ``pull_snapshot.py`` holds different books and
will not match; ``--verify`` is for whoever holds a copy of the original files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from pull_snapshot import snapshots  # noqa: E402
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "manifests"


def entries(snap: Path):
    for p in sorted(q for q in snap.rglob("*") if q.is_file()):
        yield p.relative_to(snap).as_posix(), p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", default=None)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if args.snapshot:
        snap = RAW / args.snapshot
    else:
        snaps = snapshots(RAW)
        if not snaps:
            print("no raw snapshot under data/raw/ (see DATA.md)")
            return 2
        snap = snaps[-1]
    path = OUT / f"{snap.name}.sha256.csv"
    if not snap.is_dir():
        print(f"{snap} not found (see DATA.md)")
        return 2
    have = list(entries(snap))
    if args.verify:
        with open(path, newline="", encoding="utf-8") as f:
            want = [(r["path"], int(r["size_bytes"]), r["sha256"]) for r in csv.DictReader(f)]
        missing = sorted({w[0] for w in want} - {h[0] for h in have})
        extra = sorted({h[0] for h in have} - {w[0] for w in want})
        changed = sorted(p for p, *_ in set(have) - set(want) if p not in extra)
        print(f"{snap.name}: {len(want)} in manifest, {len(have)} on disk, "
              f"{len(missing)} missing, {len(extra)} extra, {len(changed)} changed")
        return 0 if not (missing or extra or changed) else 1
    OUT.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(["path", "size_bytes", "sha256"])
        wr.writerows(have)
    print(f"{path.relative_to(ROOT).as_posix()}: {len(have)} files, {sum(h[1] for h in have)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
