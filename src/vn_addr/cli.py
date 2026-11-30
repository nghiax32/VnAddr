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
from vn_addr.converter import convert
from vn_addr.models import ConversionResult

NEW_COLUMNS = [
    "new_status",
    "new_address",
    "new_province_code",
    "new_ward_code",
    "new_candidates",
    "new_source",
]


def _as_dict(result: ConversionResult) -> dict[str, Any]:
    data = asdict(result)
    data["status"] = result.status.value
    data["formatted"] = result.formatted()
    return data


def _columns(result: ConversionResult) -> dict[str, str]:
    best = result.best
    return {
        "new_status": result.status.value,
        "new_address": result.formatted(),
        "new_province_code": best.province_code if best else "",
        "new_ward_code": (best.ward_code or "") if best else "",
        "new_candidates": "; ".join(
            c.unit.ward_code or c.unit.province_code for c in result.candidates
        ),
        "new_source": result.source or "",
    }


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
    return 0


def _batch(args: argparse.Namespace) -> int:
    if Path(args.output).suffix.lower() != ".csv":
        print("only .csv output is supported", file=sys.stderr)
        return 2
    with open(args.input, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fields = list(reader.fieldnames or [])
    if args.column not in fields:
        print(f"no column {args.column!r} in {args.input}", file=sys.stderr)
        return 2
    cache: dict[str, dict[str, str]] = {}
    for r in rows:
        text = r[args.column] or ""
        if text not in cache:
            cache[text] = _columns(convert(text))
        r.update(cache[text])
    with open(args.output, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields + NEW_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} rows ({len(cache)} distinct addresses) -> {args.output}")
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
