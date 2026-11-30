"""Measure the accuracy of vn-addr and other libraries on eval/dataset.csv.

Run with: uv run --group eval python eval/run_eval.py

Libraries compared (each only if installed):
- vn-addr (this repository)
- vietnamadminunits (dev dependency)
- onflow-location-platform (dependency group "eval")

Both other libraries choose a ward for a split commune by geocoding the address with an online
service (geopy ArcGIS) when the address has a street. That lookup is turned off here: the run
sends no address to an outside service and gives the same result each time; they then fall
back to their default ward.

A row counts as correct when the predicted new ward code equals the expected one. vn-addr
returns no ward for a commune it finds split (AMBIGUOUS); on the split rows the score is
whether the answer is one of the parts ("one part"), and for vn-addr also whether all the parts
were returned as candidates ("all parts"). On the not_in_district rows (a commune name under a
district without it) the right answer is no commune at all.

Output: eval/results.md
"""

from __future__ import annotations

import csv
import time
from collections import defaultdict
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATASET = HERE / "dataset.csv"
REPORT = HERE / "results.md"

Prediction = tuple[str | None, frozenset[str]]  # (best ward, all wards returned)


def vn_addr() -> Callable[[str], Prediction]:
    from vn_addr import convert

    def predict(text: str) -> Prediction:
        result = convert(text)
        best = result.best.ward_code if result.best else None
        return best, frozenset(c.unit.ward_code for c in result.candidates if c.unit.ward_code)

    return predict


def _code(value: Any) -> str | None:
    return str(value).zfill(5) if value not in (None, "") else None


def vietnamadminunits() -> Callable[[str], Prediction]:
    import vietnamadminunits as vau
    from vietnamadminunits.converter import converter_2025

    converter_2025.get_geo_location = lambda address: None  # no online geocoding

    def predict(text: str) -> Prediction:
        try:
            code = _code(vau.convert_address(text).ward_code)
        except Exception:
            return None, frozenset()
        return code, frozenset([code] if code else [])

    return predict


def onflow() -> Callable[[str], Prediction]:
    import onflow_location_platform as olp
    from onflow_location_platform.converter import converter_new, converter_old

    converter_new.get_geo_location = lambda address: None  # no online geocoding
    converter_old.get_geo_location = lambda address: None

    def predict(text: str) -> Prediction:
        try:
            code = _code(olp.convert_address_old_to_new(text).ward_code)
        except Exception:
            return None, frozenset()
        return code, frozenset([code] if code else [])

    return predict


LIBRARIES = {
    "vn-addr": ("vn-addr", vn_addr),
    "vietnamadminunits": ("vietnamadminunits", vietnamadminunits),
    "onflow": ("onflow-location-platform", onflow),
}


def main() -> int:
    with DATASET.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    categories = list(dict.fromkeys(r["category"] for r in rows))
    scores: dict[str, dict[str, list[int]]] = {}
    all_parts: dict[str, int] = {}
    speed: dict[str, float] = {}
    versions: dict[str, str] = {}
    for name, (dist, make) in LIBRARIES.items():
        try:
            versions[name] = version(dist)
            predict = make()
        except (PackageNotFoundError, ImportError):
            print(f"{name}: not installed, skipped")
            continue
        predict(rows[0]["input"])  # load the data before timing
        right: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        complete = 0
        start = time.perf_counter()
        for r in rows:
            best, returned = predict(r["input"])
            expected = set(r["expected_ward_code"].split(";"))
            score = right[r["category"]]
            score[1] += 1
            if r["category"] == "not_in_district":
                score[0] += not returned  # no commune is the right answer
            elif r["category"] == "split":
                score[0] += best in expected or (name == "vn-addr" and bool(returned & expected))
                complete += returned == expected
            else:
                score[0] += best in expected
        speed[name] = len(rows) / (time.perf_counter() - start)
        scores[name] = dict(right)
        all_parts[name] = complete
        print(f"{name}: {speed[name]:.0f} addresses/s")
    write_report(categories, scores, all_parts, speed, versions, len(rows))
    return 0


def write_report(
    categories: list[str],
    scores: dict[str, dict[str, list[int]]],
    all_parts: dict[str, int],
    speed: dict[str, float],
    versions: dict[str, str],
    total: int,
) -> None:
    names = list(scores)
    lines = [
        "# Accuracy on eval/dataset.csv",
        "",
        f"{total} synthetic addresses (`eval/make_dataset.py`), written by `eval/run_eval.py`.",
        "Versions: " + ", ".join(f"{n} {versions[n]}" for n in names) + ".",
        "Online geocoding of the other libraries is turned off (see `eval/run_eval.py`).",
        "",
        "| Category | " + " | ".join(names) + " |",
        "|---|" + "---:|" * len(names),
    ]
    for c in categories:
        if c == "split":
            continue
        cells = [f"{100 * scores[n][c][0] / scores[n][c][1]:.1f}%" for n in names]
        lines.append(f"| {c} | " + " | ".join(cells) + " |")
    overall = []
    for n in names:
        right = sum(v[0] for k, v in scores[n].items() if k != "split")
        count = sum(v[1] for k, v in scores[n].items() if k != "split")
        overall.append(f"**{100 * right / count:.1f}%**")
    lines.append("| **all but split** | " + " | ".join(overall) + " |")
    split_total = scores[names[0]].get("split", [0, 0])[1]
    lines += [
        "",
        f"Split communes ({split_total} rows): the answer is one of the parts, and all the "
        "parts are returned.",
        "",
        "| | " + " | ".join(names) + " |",
        "|---|" + "---:|" * len(names),
        "| one part | "
        + " | ".join(f"{100 * scores[n]['split'][0] / split_total:.1f}%" for n in names)
        + " |",
        "| all parts | "
        + " | ".join(f"{100 * all_parts[n] / split_total:.1f}%" for n in names)
        + " |",
        "",
        "| | " + " | ".join(names) + " |",
        "|---|" + "---:|" * len(names),
        "| addresses per second (one thread) | "
        + " | ".join(f"{speed[n]:.0f}" for n in names)
        + " |",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"-> {REPORT}")


if __name__ == "__main__":
    raise SystemExit(main())
