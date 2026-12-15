#!/usr/bin/env python3
"""Download the small parts of the archive that are read many times:
liquidations, ADL, 1-minute candles and the position snapshots (about 2.5 GB).
Resumable: a file of the listed size is skipped.

    python scripts/reservoir/rv_fetch_small.py
"""
from __future__ import annotations

import json
import urllib.request

from rv_common import HF_API, HF_HTTP, RAW

PARTS = ("liquidations", "adl", "candles_1m", "snapshots")


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "client/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def main() -> None:
    for part in PARTS:
        listing = json.loads(get(f"{HF_API}/{part}?limit=1000"))
        for f in listing:
            if f["type"] != "file" or "account_values" in f["path"]:
                continue
            dst = RAW / f["path"]
            if dst.exists() and dst.stat().st_size == f["size"]:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_suffix(".part")
            req = urllib.request.Request(f"{HF_HTTP}/{f['path']}", headers={"User-Agent": "client/1.0"})
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as o:
                while chunk := r.read(1 << 20):
                    o.write(chunk)
            tmp.replace(dst)
            print(f["path"], f["size"], flush=True)


if __name__ == "__main__":
    main()
