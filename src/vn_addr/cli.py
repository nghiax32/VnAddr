"""Command line: vn-addr convert | batch | info."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from vn_addr import _data
from vn_addr.batch import NEW_COLUMNS, convert_batch, convert_values
from vn_addr.converter import convert
from vn_addr.models import ConversionResult


def _as_dict(result: ConversionResult) -> dict[str, Any]:
    data = asdict(result)
    data["status"] = result.status.value
    data["formatted"] = result.formatted()
    return data


def _convert(args: argparse.Namespace) -> int:
    result = convert(args.address)
    if args.json:
        print(json.dumps(_as_dict(result), ensure_ascii=False, indent=2))
        return 0
    print(f"{result.status.value}: {result.formatted() or '-'}")
    if result.best is None:
        for c in result.candidates:
            print(f"  candidate: {c.unit.formatted()} ({c.reason}; {c.source or 'no source'})")
    if result.source:
        print(f"  source: {result.source}")
    for step in result.village_history:
        print(f"  village: {step}")
    units = [result.best] if result.best else [c.unit for c in result.candidates]
    street = next((u.street for u in units if u.street), None)
    if street:
        print(f"  kept as written, not checked: {street}")
    for note in result.notes:
        print(f"  note: {note}")
    return 0


def _batch(args: argparse.Namespace) -> int:
    suffix = Path(args.output).suffix.lower()
    if suffix == ".parquet" or Path(args.input).suffix.lower() == ".parquet":
        return _batch_polars(args)
    if suffix != ".csv":
        print("the output must be a .csv or .parquet file", file=sys.stderr)
        return 2
    with open(args.input, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fields = list(reader.fieldnames or [])
    if args.column not in fields:
        print(f"no column {args.column!r} in {args.input}", file=sys.stderr)
        return 2
    new = convert_values([r[args.column] for r in rows])
    for r, columns in zip(rows, new, strict=True):
        r.update({k: v or "" for k, v in columns.items()})
    with open(args.output, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[*fields, *NEW_COLUMNS])
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} rows -> {args.output}")
    return 0


def _batch_polars(args: argparse.Namespace) -> int:
    """Parquet in or out: needs Polars (pip install vn-addr[polars])."""
    try:
        import polars as pl
    except ImportError:
        print("Parquet files need Polars: pip install vn-addr[polars]", file=sys.stderr)
        return 2
    source = Path(args.input)
    if source.suffix.lower() == ".parquet":
        df = pl.read_parquet(source)
    else:  # every column as text: codes keep their leading zeros
        df = pl.read_csv(source, infer_schema=False)
    if args.column not in df.columns:
        print(f"no column {args.column!r} in {args.input}", file=sys.stderr)
        return 2
    out = convert_batch(df, args.column)
    if Path(args.output).suffix.lower() == ".parquet":
        out.write_parquet(args.output)
    else:
        out.write_csv(args.output)
    print(f"{out.height} rows -> {args.output}")
    return 0


def _info(args: argparse.Namespace) -> int:
    manifest = _data.manifest()
    print(f"data version: {_data.version()}")
    for name, entry in manifest["files"].items():
        print(f"  {name}: {entry['rows']} rows")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vn-addr", description="Convert Vietnamese addresses to the units in force."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("convert", help="convert one address")
    one.add_argument("address")
    one.add_argument("--json", action="store_true", help="print the full result as JSON")
    one.set_defaults(run=_convert)
    many = commands.add_parser("batch", help="convert a column of a CSV file")
    many.add_argument("input")
    many.add_argument("--column", required=True)
    many.add_argument("-o", "--output", required=True)
    many.set_defaults(run=_batch)
    info = commands.add_parser("info", help="data version and table sizes")
    info.set_defaults(run=_info)
    args = parser.parse_args(argv)
    code: int = args.run(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
