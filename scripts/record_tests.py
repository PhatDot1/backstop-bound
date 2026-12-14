#!/usr/bin/env python3
"""Run the test suite and record its result lines.

Writes ``data/processed/pytest_summary.txt`` containing one line per test and
the final summary line. Session header lines (platform, paths, plugin list) are
dropped so that the file is the same on every machine apart from the timing.

    python scripts/record_tests.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    proc = subprocess.run([sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider"],
                          cwd=ROOT, capture_output=True, text=True)
    keep = [ln.rstrip() for ln in proc.stdout.splitlines()
            if ln.startswith("tests/") or re.match(r"^=+ .*(passed|failed|error).* =+$", ln)]
    out = ROOT / "data" / "processed" / "pytest_summary.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(keep) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(keep[-3:]))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
