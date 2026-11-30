"""Generate eval/dataset.csv: dirty addresses made from the units in src/vn_addr/data/.

Run with: uv run python eval/make_dataset.py

Every address is synthetic: a unit of the official lists, written in a clean form and then
changed the way addresses are written in practice. No address of a person or company is used.
The sample is drawn with a fixed seed, so the file is the same on every run.

Columns: input, expected_province_code, expected_ward_code, category.

Categories (SAMPLE rows each):
- clean          "Xã A, Huyện B, Tỉnh C"
- no_accent      without diacritics
- abbreviation   type words abbreviated ("p.", "q.", "h.", "tp."), some provinces by alias
- typo           one letter of the commune name changed, dropped or swapped
- no_district    the district left out
- reordered      the components in the other order ("Tỉnh C, Huyện B, Xã A")
- no_commas      lower case, without commas
- with_street    a house number and lane before the commune
- upper_case     all in capitals
- new_system     a commune of 2025 with its 2025 province (expected: the same commune)
- split          a commune split between new communes; expected_ward_code lists all of them,
                 separated by ";", and the scores count it apart
- not_in_district  a real commune name under a district that has no commune of that name;
                 expected_ward_code is empty: the right answer is no commune

The old communes of the other categories are those the conversion table maps to a single new
commune.
"""

from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

from vn_addr.matcher import label
from vn_addr.normalize import strip_accents

DATA = Path(__file__).resolve().parent.parent / "src" / "vn_addr" / "data"
OUT = Path(__file__).resolve().parent / "dataset.csv"
SEED = 2025
SAMPLE = 150

ABBREVIATIONS = {
    "phuong": "P.",
    "xa": "X.",
    "thi_tran": "TT.",
    "quan": "Q.",
    "huyen": "H.",
    "thi_xa": "TX.",
    "thanh_pho": "TP.",
    "tinh": "",
}
ALIASES = {"79": "TP.HCM", "01": "HN"}


def table(name: str) -> list[dict[str, Any]]:
    data = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    return [dict(zip(data["columns"], row, strict=True)) for row in data["rows"]]


def short(kind: str, name: str) -> str:
    word = ABBREVIATIONS.get(kind, "")
    return f"{word} {name}".strip() if word else name


def typo(name: str, rng: random.Random) -> str:
    """One change to one letter of a name: replaced by a neighbour, dropped, or swapped."""
    letters = [i for i, ch in enumerate(name) if ch.isalpha()]
    if len(letters) < 4:
        return name
    i = rng.choice(letters[1:])
    kind = rng.choice(("replace", "drop", "swap"))
    if kind == "drop":
        return name[:i] + name[i + 1 :]
    if kind == "swap" and i + 1 < len(name) and name[i + 1].isalpha():
        return name[:i] + name[i + 1] + name[i] + name[i + 2 :]
    neighbour = "qwertyuiopasdfghjklzxcvbnm"
    plain = strip_accents(name[i]).lower()
    k = neighbour.find(plain)
    replacement = neighbour[(k + 1) % len(neighbour)] if k >= 0 else "a"
    return name[:i] + replacement + name[i + 1 :]


def main() -> int:
    rng = random.Random(SEED)
    wards = {r["code"]: r for r in table("ward_old")}
    districts = {r["code"]: r for r in table("district_old")}
    provinces = {r["code"]: r for r in table("province_old")}
    new_wards = {r["code"]: r for r in table("ward_new")}
    new_provinces = {r["code"]: r for r in table("province_new")}
    targets: dict[str, list[str]] = defaultdict(list)
    for m in table("ward_mapping"):
        targets[m["old_ward_code"]].append(m["new_ward_code"])
    single = sorted(c for c, t in targets.items() if len(set(t)) == 1)
    split = sorted(c for c, t in targets.items() if len(set(t)) > 1)

    def parts(code: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        w = wards[code]
        return w, districts[w["district_code"]], provinces[w["province_code"]]

    def clean(code: str) -> str:
        w, d, p = parts(code)
        return ", ".join(
            [label(w["type"], w["name"]), label(d["type"], d["name"]), label(p["type"], p["name"])]
        )

    def expected(code: str) -> tuple[str, str]:
        new = sorted(set(targets[code]))
        return new_wards[new[0]]["province_code"], ";".join(new)

    rows: list[dict[str, str]] = []

    def add(code: str, text: str, category: str) -> None:
        province, ward = expected(code)
        rows.append(
            {
                "input": text,
                "expected_province_code": province,
                "expected_ward_code": ward,
                "category": category,
            }
        )

    def sample(codes: list[str]) -> list[str]:
        return rng.sample(codes, SAMPLE)

    for code in sample(single):
        add(code, clean(code), "clean")
    for code in sample(single):
        add(code, strip_accents(clean(code)), "no_accent")
    for code in sample(single):
        w, d, p = parts(code)
        province = ALIASES.get(p["code"], short(p["type"], p["name"]))
        add(
            code,
            ", ".join([short(w["type"], w["name"]), short(d["type"], d["name"]), province]),
            "abbreviation",
        )
    for code in sample(single):
        w, d, p = parts(code)
        name = typo(w["name"], rng)
        text = ", ".join(
            [label(w["type"], name), label(d["type"], d["name"]), label(p["type"], p["name"])]
        )
        add(code, text, "typo")
    for code in sample(single):
        w, _, p = parts(code)
        add(code, f"{label(w['type'], w['name'])}, {label(p['type'], p['name'])}", "no_district")
    for code in sample(single):
        add(code, ", ".join(reversed(clean(code).split(", "))), "reordered")
    for code in sample(single):
        add(code, clean(code).replace(",", "").lower(), "no_commas")
    for code in sample(single):
        street = f"Số {rng.randint(1, 300)}, ngõ {rng.randint(1, 60)}"
        add(code, f"{street}, {clean(code)}", "with_street")
    for code in sample(single):
        add(code, clean(code).upper(), "upper_case")
    for code in rng.sample(sorted(new_wards), SAMPLE):
        w = new_wards[code]
        p = new_provinces[w["province_code"]]
        rows.append(
            {
                "input": f"{label(w['type'], w['name'])}, {label(p['type'], p['name'])}",
                "expected_province_code": p["code"],
                "expected_ward_code": code,
                "category": "new_system",
            }
        )
    for code in sample(split):
        add(code, clean(code), "split")
    names_in = defaultdict(set)
    for w in wards.values():
        names_in[w["district_code"]].add(strip_accents(w["name"]).lower())
    district_codes = sorted(districts)
    misplaced = 0
    while misplaced < SAMPLE:
        w = wards[rng.choice(single)]
        d = districts[rng.choice(district_codes)]
        if strip_accents(w["name"]).lower() in names_in[d["code"]]:
            continue
        p = provinces[d["province_code"]]
        rows.append(
            {
                "input": ", ".join(
                    [
                        label(w["type"], w["name"]),
                        label(d["type"], d["name"]),
                        label(p["type"], p["name"]),
                    ]
                ),
                "expected_province_code": "",
                "expected_ward_code": "",
                "category": "not_in_district",
            }
        )
        misplaced += 1

    with OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} rows -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
