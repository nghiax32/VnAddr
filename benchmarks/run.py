"""Throughput of vn-addr: one address at a time, and a batch of one million rows.

Run with: uv run python benchmarks/run.py [rows]

- single: convert() on each distinct address of eval/dataset.csv, after a first call has loaded
  the data (the first call is timed apart).
- batch: one million rows (or the number given) drawn with a fixed seed from
    a. the 1,800 addresses of eval/dataset.csv (many repeats, as in a customer table), and
    b. 100,000 distinct addresses: those addresses with a different house number each;
  converted with convert_batch on a Polars and a pandas DataFrame, and with the DuckDB
  function. Each distinct address is converted once.

One process, one thread. Output: benchmarks/results.md (with the machine's Python and CPU).
"""

from __future__ import annotations

import csv
import os
import platform
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATASET = HERE.parent / "eval" / "dataset.csv"
REPORT = HERE / "results.md"
SEED = 2025


def timed(fn, *args):  # type: ignore[no-untyped-def]
    start = time.perf_counter()
    out = fn(*args)
    return out, time.perf_counter() - start


def fresh() -> None:
    """Forget every cached conversion, so each run starts from loaded data only."""
    import vn_addr.duckdb
    from vn_addr import matcher

    matcher.key.cache_clear()
    matcher.loose.cache_clear()
    vn_addr.duckdb._convert.cache_clear()
    vn_addr.duckdb._udf.cache_clear()


def cpu() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def main() -> int:
    rows = int(sys.argv[1]) if len(sys.argv) > 1 else 1_000_000
    with DATASET.open(encoding="utf-8") as handle:
        addresses = [r["input"] for r in csv.DictReader(handle)]

    import duckdb
    import pandas as pd
    import polars as pl

    import vn_addr.duckdb
    from vn_addr import convert, convert_batch

    _, load = timed(convert, addresses[0])
    fresh()
    _, single = timed(lambda: [convert(a) for a in addresses])
    rng = random.Random(SEED)
    distinct = [f"Số {i}, {rng.choice(addresses)}" for i in range(100_000)]
    results = []
    for label, pool in (("1,800 distinct", addresses), ("100,000 distinct", distinct)):
        column = [rng.choice(pool) for _ in range(rows)]
        fresh()
        _, polars_time = timed(convert_batch, pl.DataFrame({"address": column}))
        fresh()
        _, pandas_time = timed(convert_batch, pd.DataFrame({"address": column}))
        fresh()
        con = duckdb.connect()
        vn_addr.duckdb.register(con)
        con.register("t", pd.DataFrame({"address": column}))
        _, duck_time = timed(
            lambda c=con: c.sql(
                "SELECT count(vn_addr_convert(address).new_status) FROM t"
            ).fetchall()
        )
        results.append((label, polars_time, pandas_time, duck_time))
        print(f"{label}: polars {rows / polars_time:,.0f} rows/s")

    lines = [
        "# Throughput",
        "",
        "Written by `benchmarks/run.py`: one process, one thread.",
        f"Python {platform.python_version()}, {cpu()}, {os.cpu_count()} logical CPUs.",
        "",
        "| Measure | Result |",
        "|---|---:|",
        f"| first call (reads the data) | {load:.2f} s |",
        f"| one address at a time ({len(addresses):,} distinct) | "
        f"{len(addresses) / single:,.0f} addresses/s |",
        "",
        f"Batch of {rows:,} rows, rows per second:",
        "",
        "| Rows drawn from | Polars | pandas | DuckDB |",
        "|---|---:|---:|---:|",
    ]
    for label, p, d, k in results:
        lines.append(f"| {label} addresses | {rows / p:,.0f} | {rows / d:,.0f} | {rows / k:,.0f} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"-> {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
