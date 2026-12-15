"""Shared settings for the scripts that read the public Reservoir archive.

Dataset: Hydromancer, "Reservoir: Hyperliquid historical market data", the
frozen copy on Hugging Face (``Hydromancer/hyperliquid-reservoir``, CC BY 4.0,
https://hydromancer.xyz). The files are data: they are queried with DuckDB
and nothing in them is executed.

The work directory (``RV_WORK``, default ``data/raw/reservoir`` in the
repository, which is git-ignored) receives downloaded small parts under
``raw/`` and intermediate tables under ``out/``. Every step is resumable:
a finished piece is a file and is skipped the next time.

Needs the ``duckdb`` Python package (2.0 or later for remote reads).
"""
from __future__ import annotations

import os
from pathlib import Path

HF = "hf://datasets/Hydromancer/hyperliquid-reservoir"
HF_HTTP = "https://huggingface.co/datasets/Hydromancer/hyperliquid-reservoir/resolve/main"
HF_API = "https://huggingface.co/api/datasets/Hydromancer/hyperliquid-reservoir/tree/main"
WORK = Path(os.environ.get("RV_WORK", Path(__file__).resolve().parents[2] / "data" / "raw" / "reservoir"))
RAW, OUT, TMP = WORK / "raw", WORK / "out", WORK / "tmp"
FILLS_FIRST, FILLS_LAST = "2025-11-18", "2026-11-17"     # coverage of fills_perp and candles_1m
BOOKS_FIRST = "2025-12-15"                               # coverage of orderbooks_perps
MAIN = "hyperliquid"                                     # the validator-operated venue


def connect(remote: bool = False):
    import duckdb
    for d in (RAW, OUT, TMP):
        d.mkdir(parents=True, exist_ok=True)
    c = duckdb.connect()
    c.execute(f"SET memory_limit='{os.environ.get('RV_MEM', '700MB')}'")
    c.execute(f"SET temp_directory='{TMP.as_posix()}'")
    c.execute(f"SET threads={int(os.environ.get('RV_THREADS', '1'))}")
    c.execute("SET preserve_insertion_order=false")
    c.execute("SET TimeZone='UTC'")
    if remote:
        c.execute(f"SET extension_directory='{(WORK / 'ext').as_posix()}'")
        c.execute("INSTALL httpfs")
        c.execute("LOAD httpfs")
    return c


def liq_sql() -> str:
    return f"read_parquet('{(RAW / 'liquidations').as_posix()}/*.parquet', union_by_name=true)"


def write_atomic(c, sql: str, path: Path) -> None:
    """COPY (sql) to a parquet file, visible only when complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    c.execute(f"COPY ({sql}) TO '{part.as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
    part.replace(path)
