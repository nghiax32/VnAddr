"""Write the commune-level tables the library ships to src/vn_addr/data/.

Run with: uv run python -m pipeline.export

Inputs:  data/interim/parsed/province_new.csv, ward_new.csv, entity_changes.csv
                                                    pipeline.build_entities (Decision 19/2025
                                                    and the changes after 1 July 2025)
         data/interim/parsed/crosswalk.csv          pipeline.build_crosswalk (the Statistics
                                                    Office conversion table, corrected)
         data/interim/parsed/crosswalk_sources.csv  pipeline.crosscheck_crosswalk (the clause
                                                    of the 2025 resolution matched to each row)
         data/interim/parsed/commune_history.csv, commune_lookup.csv
                                                    pipeline.commune_history
         data/raw/national/nso_chuyen_doi_moi_cu.manifest.json
Outputs: src/vn_addr/data/<table>.json, one file per table of the data model:
           province_new, ward_new, entity_changes, province_old, district_old, ward_old,
           province_mapping, ward_mapping, district_mapping, clauses, source_conflicts,
           commune_history, commune_lookup,
           village, village_mapping (pipeline.export_villages)
         src/vn_addr/data/VERSION   data date and revision, e.g. 2026.09.20-r1
         src/vn_addr/data/manifest.json
                                    version, source files with sha256, and the row count and
                                    sha256 of each table

Each table is {"columns": [...], "rows": [[...], ...]}, one row per line, codes as strings.
The data date is the latest effective date of entity_changes.csv (1 July 2025 when empty).

ward_mapping keeps every row of the conversion table: mapping_type from its share ("full" ->
merged_full, "part" -> split_partial, "unchanged", "renamed"), its note as table_note, and the
document and clause of the 2025 resolution where pipeline.crosscheck_crosswalk matched the row
(empty where the two sources disagree; see data/reports/crosscheck_crosswalk.csv). The text of
each clause is kept once, in clauses (source_doc, source_clause -> source_text). A row without an
old commune code (an area, not a commune) is left out of ward_old and ward_mapping.

Where the two sources disagree, one rule is applied throughout: where an old commune went, and
whether whole or in part, follows the resolution (the legal act; the conversion table carries it
out), while the codes and names of units follow Decision 19/2025 and the conversion table.
pipeline/source_conflicts.csv lists each decision with what both sources say: "link" gives a row
its clause where only the spelling of a name differs, "set" changes a row's mapping_type, "add"
adds a row the table lacks and "remove" leaves out a row the resolution does not support. The
decision is written in the note column of ward_mapping, and all decisions, the removed rows
included, are shipped as the table source_conflicts.

Five island districts had no communes (Bạch Long Vĩ, Cồn Cỏ, Hoàng Sa, Lý Sơn, Côn Đảo), so the
conversion table has no row for them; pipeline/districts_without_communes.csv lists them with
their code, and district_mapping maps each to the special zone (đặc khu) the 2025 resolution
formed from it, with the clause.

The step stops without writing when a check fails: 34 provinces and 3,321 communes, no code
listed twice, one name per old code, and every code a mapping or the history points to listed.
Village ids must be unique, each village mapping must point to listed villages, and a
village's commune code must be listed in ward_old ("legacy") or ward_new ("2025").
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from pipeline.export_villages import village_tables
from pipeline.parse_resolutions import PARSED_DIR

OUT = Path("src/vn_addr/data")
NSO_MANIFEST = Path("data/raw/national/nso_chuyen_doi_moi_cu.manifest.json")
DISTRICTS_WITHOUT_COMMUNES = Path(__file__).parent / "districts_without_communes.csv"
SOURCE_CONFLICTS = Path(__file__).parent / "source_conflicts.csv"
REVISION = 7
DECISION = "19/2025/QĐ-TTg"
TABLE = "Bảng chuyển đổi ĐVHC mới - cũ (Cục Thống kê)"
PROVINCE_COUNT = 34
WARD_COUNT = 3321

MAPPING_TYPES = {
    "full": "merged_full",
    "part": "split_partial",
    "unchanged": "unchanged",
    "renamed": "renamed",
}
PROVINCE_TYPES = {"tỉnh": "tinh", "thành phố": "thanh_pho"}
DISTRICT_TYPES = {"quận": "quan", "huyện": "huyen", "thị xã": "thi_xa", "thành phố": "thanh_pho"}
WARD_TYPES = {"xã": "xa", "phường": "phuong", "thị trấn": "thi_tran"}

Row = dict[str, str]
Table = tuple[list[str], list[list[object]]]


def read(path: Path) -> list[Row]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def typed(name: str, types: dict[str, str]) -> tuple[str, str]:
    """("Thị Xã Ninh Hòa", DISTRICT_TYPES) -> ("Ninh Hòa", "thi_xa")."""
    words = "|".join(sorted(types, key=len, reverse=True))
    match = re.match(rf"^({words})\s+(.+)$", name.strip(), re.IGNORECASE)
    if not match:
        return name.strip(), ""
    return match.group(2), types[match.group(1).lower()]


def old_units(crosswalk: list[Row]) -> tuple[Table, Table, Table]:
    provinces: dict[str, list[object]] = {}
    districts: dict[str, list[object]] = {}
    wards: dict[str, list[object]] = {}
    for r in crosswalk:
        if not r["old_ward_code"]:
            continue
        province: list[object] = [
            r["old_province_code"],
            *typed(r["old_province_name"], PROVINCE_TYPES),
        ]
        district: list[object] = [
            r["old_district_code"],
            *typed(r["old_district_name"], DISTRICT_TYPES),
            r["old_province_code"],
        ]
        ward: list[object] = [
            r["old_ward_code"],
            *typed(r["old_ward_name"], WARD_TYPES),
            r["old_district_code"],
            r["old_province_code"],
        ]
        for listed, key, row in (
            (provinces, r["old_province_code"], province),
            (districts, r["old_district_code"], district),
            (wards, r["old_ward_code"], ward),
        ):
            if listed.setdefault(key, row) != row:
                raise SystemExit(f"code {key} has two names: {listed[key]} / {row}")
    return (
        (["code", "name", "type"], [provinces[c] for c in sorted(provinces)]),
        (["code", "name", "type", "province_code"], [districts[c] for c in sorted(districts)]),
        (
            ["code", "name", "type", "district_code", "province_code"],
            [wards[c] for c in sorted(wards)],
        ),
    )


def island_districts(
    district_old: Table, ward_new: list[Row], texts: dict[tuple[str, str], str]
) -> Table:
    """Add the districts without communes to district_old; return district_mapping."""
    zones = {(w["name"], w["province_code"]): w["code"] for w in ward_new if w["type"] == "dac_khu"}
    formed: dict[str, Row] = {}  # district name -> row of the 2025 resolution
    for path in sorted(PARSED_DIR.glob("*.csv")):
        if not re.fullmatch(r"[a-z-]+", path.stem) or path.stem.startswith(("villages", "ward")):
            continue
        with path.open(encoding="utf-8") as handle:
            for r in csv.DictReader(handle):
                if r.get("old_type") == "huyen" and r.get("new_type") == "dac_khu":
                    formed[r["old_name"]] = r
    rows: list[list[object]] = []
    for d in read(DISTRICTS_WITHOUT_COMMUNES):
        name, kind = typed(d["district_name"], DISTRICT_TYPES)
        district_old[1].append([d["district_code"], name, kind, d["province_code"]])
        r = formed[name]
        code = next(c for (n, _), c in zones.items() if n == r["new_name"])
        clause = f"Điều 1, khoản {r['clause']}"
        texts[(r["doc_id"], clause)] = r["source_text"]
        rows.append([d["district_code"], code, r["mapping_type"], r["doc_id"], clause])
    district_old[1].sort(key=lambda row: str(row[0]))
    return (
        ["old_district_code", "new_ward_code", "mapping_type", "source_doc", "source_clause"],
        rows,
    )


def mappings(
    crosswalk: list[Row], sources: list[Row], conflicts: list[Row]
) -> tuple[Table, Table, dict[tuple[str, str], str]]:
    """province_mapping, ward_mapping and the text of each clause cited, with the decisions of
    pipeline/source_conflicts.csv applied."""
    clause = {(s["new_ward_code"], s["old_ward_code"], s["old_ward_name"]): s for s in sources}
    provinces: dict[str, str] = {}
    rows: list[list[object]] = []
    texts: dict[tuple[str, str], str] = {}
    for r in crosswalk:
        if not r["old_ward_code"]:
            continue
        new = provinces.setdefault(r["old_province_code"], r["new_province_code"])
        if new != r["new_province_code"]:
            raise SystemExit(f"old province {r['old_province_code']} goes to {new} and more")
        s = clause.get((r["new_ward_code"], r["old_ward_code"], r["old_ward_name"]), {})
        if (
            s
            and texts.setdefault((s["source_doc"], s["source_clause"]), s["source_text"])
            != (s["source_text"])
        ):
            raise SystemExit(f"{s['source_doc']} {s['source_clause']} has two texts")
        rows.append(
            [
                r["old_ward_code"],
                r["new_ward_code"],
                MAPPING_TYPES[r["share"]],
                r["note"],
                s.get("source_doc", ""),
                s.get("source_clause", ""),
                "",
            ]
        )
    resolve_conflicts(rows, conflicts, texts)
    columns = ["old_ward_code", "new_ward_code", "mapping_type", "table_note"]
    return (
        (
            ["old_province_code", "new_province_code", "source_doc"],
            [[old, provinces[old], TABLE] for old in sorted(provinces)],
        ),
        ([*columns, "source_doc", "source_clause", "note"], sorted(rows, key=str)),
        texts,
    )


def resolve_conflicts(
    rows: list[list[object]], conflicts: list[Row], texts: dict[tuple[str, str], str]
) -> None:
    """Apply the decisions of SOURCE_CONFLICTS to the ward_mapping rows in place. A decision
    that finds no row to change (or, for "add", finds one already there) stops the step, as does
    a clause whose text is not known."""
    for c in conflicts:
        key = (c["old_ward_code"], c["new_ward_code"])
        found = [r for r in rows if (r[0], r[1]) == key]
        if (c["action"] == "add") == bool(found):
            raise SystemExit(f"source_conflicts.csv: {c['action']} {key}: row found {len(found)}")
        if c["action"] == "remove":
            rows.remove(found[0])
            continue
        if (c["source_doc"], c["source_clause"]) not in texts:
            raise SystemExit(
                f"source_conflicts.csv: no text for {c['source_doc']} {c['source_clause']}"
            )
        if c["action"] == "add":
            found = [[*key, c["mapping_type"], "", "", "", ""]]
            rows.append(found[0])
        row = found[0]
        if c["action"] == "link" and row[4]:
            raise SystemExit(f"source_conflicts.csv: link {key}: row already has a clause")
        row[2] = c["mapping_type"]
        row[4], row[5], row[6] = c["source_doc"], c["source_clause"], c["note"]


def conflict_table(conflicts: list[Row]) -> Table:
    columns = [
        "old_ward_code",
        "new_ward_code",
        "action",
        "mapping_type",
        "source_doc",
        "source_clause",
        "conversion_table",
        "resolution",
        "note",
    ]
    return columns, [[c[k] for k in columns] for c in conflicts]


def clause_table(texts: dict[tuple[str, str], str]) -> Table:
    return (
        ["source_doc", "source_clause", "source_text"],
        [[*key, texts[key]] for key in sorted(texts, key=clause_order)],
    )


def clause_order(key: tuple[str, str]) -> tuple[str, int]:
    """("1656/NQ-UBTVQH15", "Điều 1, khoản 14") -> ("1656/NQ-UBTVQH15", 14)."""
    number = re.search(r"khoản (\d+)", key[1])
    return key[0], int(number.group(1)) if number else 0


def from_csv(rows: list[Row], columns: list[str], **convert: object) -> Table:
    out: list[list[object]] = []
    for r in rows:
        line: list[object] = []
        for c in columns:
            value: object = r[c]
            if c in convert:
                value = convert[c](value)  # type: ignore[operator]
            line.append(value)
        out.append(line)
    return columns, out


def check(tables: dict[str, Table]) -> list[str]:
    def column(name: str, col: str) -> list[object]:
        columns, rows = tables[name]
        i = columns.index(col)
        return [r[i] for r in rows]

    problems = []
    if len(tables["province_new"][1]) != PROVINCE_COUNT:
        problems.append(f"{len(tables['province_new'][1])} provinces, not {PROVINCE_COUNT}")
    if len(tables["ward_new"][1]) != WARD_COUNT:
        problems.append(f"{len(tables['ward_new'][1])} communes, not {WARD_COUNT}")
    for name in ("province_new", "ward_new", "province_old", "district_old", "ward_old"):
        twice = [c for c, n in Counter(column(name, "code")).items() if n > 1]
        if twice:
            problems.append(f"{name}: codes listed twice: {twice[:5]}")
    listed = {
        "province_new": set(column("province_new", "code")),
        "ward_new": set(column("ward_new", "code")),
        "province_old": set(column("province_old", "code")),
        "district_old": set(column("district_old", "code")),
        "ward_old": set(column("ward_old", "code")),
    }
    pointers = [
        ("ward_new", "province_code", "province_new"),
        ("district_old", "province_code", "province_old"),
        ("ward_old", "district_code", "district_old"),
        ("ward_old", "province_code", "province_old"),
        ("province_mapping", "old_province_code", "province_old"),
        ("province_mapping", "new_province_code", "province_new"),
        ("ward_mapping", "old_ward_code", "ward_old"),
        ("ward_mapping", "new_ward_code", "ward_new"),
        ("district_mapping", "old_district_code", "district_old"),
        ("district_mapping", "new_ward_code", "ward_new"),
        ("commune_history", "old_province_code", "province_old"),
        ("commune_history", "new_ward_code", "ward_new"),
        ("commune_lookup", "old_province_code", "province_old"),
        ("commune_lookup", "new_ward_code", "ward_new"),
    ]
    for name, col, target in pointers:
        missing = sorted({str(v) for v in column(name, col)} - {str(v) for v in listed[target]})
        if missing:
            problems.append(f"{name}.{col}: not in {target}: {missing[:5]}")
    cited = set(
        zip(
            column("ward_mapping", "source_doc"),
            column("ward_mapping", "source_clause"),
            strict=True,
        )
    )
    kept = set(
        zip(column("clauses", "source_doc"), column("clauses", "source_clause"), strict=True)
    )
    if cited - kept - {("", "")}:
        problems.append(f"ward_mapping: clauses without a text: {sorted(cited - kept)[:5]}")
    ids = column("village", "id")
    if len(ids) != len(set(ids)):
        problems.append("village: ids listed twice")
    for col in ("old_village_id", "new_village_id"):
        missing = sorted({str(v) for v in column("village_mapping", col)} - {str(v) for v in ids})
        if missing:
            problems.append(f"village_mapping.{col}: not in village: {missing[:5]}")
    for system, target in (("legacy", "ward_old"), ("2025", "ward_new")):
        columns, rows = tables["village"]
        s, c = columns.index("ward_system"), columns.index("ward_code")
        unknown = sorted(
            {str(r[c]) for r in rows if r[s] == system and r[c]} - {str(v) for v in listed[target]}
        )
        if unknown:
            problems.append(f"village: {system} commune codes not in {target}: {unknown[:5]}")
    return problems


def dump(table: Table) -> str:
    columns, rows = table
    lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows]
    head = json.dumps(columns, ensure_ascii=False, separators=(",", ":"))
    return '{"columns":' + head + ',"rows":[\n' + ",\n".join(lines) + "\n]}\n"


def main() -> int:
    crosswalk = read(PARSED_DIR / "crosswalk.csv")
    changes = read(PARSED_DIR / "entity_changes.csv")
    province_old, district_old, ward_old = old_units(crosswalk)
    conflicts = read(SOURCE_CONFLICTS)
    province_mapping, ward_mapping, texts = mappings(
        crosswalk, read(PARSED_DIR / "crosswalk_sources.csv"), conflicts
    )
    ward_new = read(PARSED_DIR / "ward_new.csv")
    district_mapping = island_districts(district_old, ward_new, texts)
    village, village_mapping, village_stats = village_tables(ward_old, district_old, ward_mapping)
    tables: dict[str, Table] = {
        "province_new": from_csv(read(PARSED_DIR / "province_new.csv"), ["code", "name", "type"]),
        "ward_new": from_csv(ward_new, ["code", "name", "type", "province_code"]),
        "entity_changes": from_csv(changes, list(changes[0])),
        "province_old": province_old,
        "district_old": district_old,
        "ward_old": ward_old,
        "province_mapping": province_mapping,
        "ward_mapping": ward_mapping,
        "district_mapping": district_mapping,
        "clauses": clause_table(texts),
        "source_conflicts": conflict_table(conflicts),
        "commune_history": from_csv(
            read(PARSED_DIR / "commune_history.csv"),
            [
                "old_province_code",
                "old_district",
                "old_commune_type",
                "old_commune",
                "new_ward_code",
                "partial",
                "steps",
            ],
            partial=lambda v: v == "True",
            steps=json.loads,
        ),
        "village": village,
        "village_mapping": village_mapping,
        "commune_lookup": from_csv(
            read(PARSED_DIR / "commune_lookup.csv"),
            [
                "as_of",
                "old_province_code",
                "district",
                "district_type",
                "commune_type",
                "commune",
                "new_ward_code",
                "partial",
            ],
            partial=lambda v: v == "True",
        ),
    }
    problems = check(tables)
    if problems:
        for p in problems:
            print(f"check failed: {p}")
        return 1
    effective = [c["effective"] for c in changes] or ["2025-07-01"]
    version = f"{max(effective).replace('-', '.')}-r{REVISION}"
    nso = json.loads(NSO_MANIFEST.read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, table in tables.items():
        text = dump(table)
        (OUT / f"{name}.json").write_text(text, encoding="utf-8")
        files[name] = {
            "rows": len(table[1]),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
    (OUT / "VERSION").write_text(version + "\n", encoding="utf-8")
    manifest = {
        "version": version,
        "sources": {
            "new_units": f"{DECISION}, with the changes listed in entity_changes",
            "mapping": {"title": TABLE, "url": nso["url"], "sha256": nso["sha256"]},
            "clauses": "the Standing Committee resolutions of 2025 and the earlier rounds",
        },
        "skipped": {
            "crosswalk rows without an old commune code": sum(
                1 for r in crosswalk if not r["old_ward_code"]
            )
        },
        "villages": village_stats,
        "files": files,
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name, f in files.items():
        print(f"{name:<17} {f['rows']:>6} rows")
    print(f"version {version} -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
