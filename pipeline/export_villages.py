"""The village tables written by pipeline.export: village and village_mapping.

Inputs:  data/interim/parsed/villages-nam-dinh-2021.csv   2021 round of Nam Định (Resolution
                                                          63/2021/NQ-HĐND, read by OCR)
         data/interim/parsed/villages-<province>.csv       2026 round, resolutions of the
                                                          commune People's Councils
         data/interim/parsed/ward_new.csv                  province of each 2025 commune
         data/interim/parsed/commune_lookup.csv            2020 commune -> 2025 commune
         data/interim/parsed/*-2024.csv                    districts merged in 2023-2025

Villages have no official code. Each one gets an id made from what identifies it: the commune
system ("legacy" for the communes before 1 July 2025, "2025" after), the commune, the type and
normalised name of the village, and the date it was formed ("" when it is older than the data).
The same village read twice gets the same id.

- 2021 round: the commune is the one of 2020, under its district; its legacy code is given
  where the commune was still listed in the 2025 conversion table (ward_old). Old villages end
  on 11 December 2021, new ones start on 12 December 2021.
- 2026 round: only rows read from a resolution (evidence "resolution" or "resolution_ocr")
  are kept; plans and notices are not. The commune is the 2025 commune, by code.
- A village formed in 2021 whose commune went to a 2025 commune with a 2026 resolution, and
  whose name is among the old villages of that resolution, is linked to it by an "unchanged"
  mapping on 1 July 2025, when the communes were rearranged.

mapping_type: "merged" -> merged_full; "split" (an old village divided between new ones) and
"split_partial" (part of an old village) -> split_partial; "unchanged" and "renamed" as is.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import date, timedelta

from rapidfuzz import fuzz, process

from pipeline.parse_resolutions import PARSED_DIR
from pipeline.validate_villages import (
    OLD_PROVINCE,
    VILLAGE_ROUND_AS_OF,
    key,
    province_of,
    read,
    rounds_2026,
)

ROUND_2021 = PARSED_DIR / "villages-nam-dinh-2021.csv"
REARRANGED = "2025-07-01"
# Villages formed in the 2026 round without a known date are told from the older villages of the
# same name by the round; one resolution posted as two files gives the same village.
ROUND_2026_NAME = "the 2026 round"
TABLE = "Bảng chuyển đổi ĐVHC mới - cũ (Cục Thống kê)"

Row = dict[str, str]
Table = tuple[list[str], list[list[object]]]

VILLAGE_TYPES = {
    "thôn": "thon",
    "xóm": "xom",
    "làng": "lang",
    "ấp": "ap",
    "bản": "ban",
    "tdp": "to_dan_pho",
    "tổ dân phố": "to_dan_pho",
    "khu phố": "khu_pho",
    "khu dân cư": "khu_dan_cu",
    "khu vực": "khu_vuc",
    "tiểu khu": "tieu_khu",
    "khu": "khu",
    "đội": "doi",
    "tổ": "to",
    "tổ dân cư": "to_dan_cu",
    "khóm": "khom",
    "khối": "khoi",
    "buôn": "buon",
    "plei": "plei",
    "": "",
}
MAPPING_TYPES = {
    "merged": "merged_full",
    "split": "split_partial",
    "split_partial": "split_partial",
    "unchanged": "unchanged",
    "renamed": "renamed",
}
VILLAGE_COLUMNS = [
    "id",
    "type",
    "name",
    "ward_system",
    "ward_code",
    "province_code",
    "district",
    "commune",
    "valid_from",
    "valid_to",
]
MAPPING_COLUMNS = [
    "old_village_id",
    "new_village_id",
    "mapping_type",
    "effective_date",
    "source_doc",
    "source_url",
    "source_clause",
    "source_text",
    "evidence",
]


def village_id(system: str, commune: str, kind: str, name: str, valid_from: str) -> str:
    text = "|".join([system, commune, kind, key(name), valid_from])
    return "v" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def day_before(iso: str) -> str:
    return (date.fromisoformat(iso) - timedelta(days=1)).isoformat() if iso else ""


class Villages:
    def __init__(self) -> None:
        self.rows: dict[str, list[object]] = {}
        self.mappings: list[list[object]] = []

    def add(
        self,
        system: str,
        ward: tuple[str, str, str, str],
        kind: str,
        name: str,
        valid_from: str,
        valid_to: str,
        formed_by: str = "",
    ) -> str:
        """ward: (code, province, district, commune); returns the village id. formed_by: the
        round that formed the village, which tells it from an older village of the same name
        when the date it was formed is not known ("thôn 7" renamed "thôn 2" while "thôn 2"
        becomes "thôn 1")."""
        code, province, district, commune = ward
        commune_ref = code or f"{province}/{key(district)}/{key(commune)}"
        kind = VILLAGE_TYPES[kind.lower()]
        formed = valid_from or (f"formed by {formed_by}" if formed_by else "")
        vid = village_id(system, commune_ref, kind, name, formed)
        row: list[object] = [vid, kind, name, system, code, province, district, commune]
        old = self.rows.get(vid)
        if old is None:
            self.rows[vid] = [*row, valid_from, valid_to]
        elif valid_to and not old[-1]:
            old[-1] = valid_to
        return vid

    def tables(self) -> tuple[Table, Table]:
        return (
            (VILLAGE_COLUMNS, [self.rows[v] for v in sorted(self.rows)]),
            (MAPPING_COLUMNS, sorted(self.mappings, key=str)),
        )


def legacy_codes(ward_old: Table) -> dict[tuple[str, str], str]:
    """(district, commune) of the old province of the 2021 round -> legacy commune code."""
    columns, rows = ward_old
    i = {c: columns.index(c) for c in ("code", "name", "type", "district_code", "province_code")}
    return {
        (str(r[i["district_code"]]), key(str(r[i["name"]]))): str(r[i["code"]])
        for r in rows
        if r[i["province_code"]] == OLD_PROVINCE
    }


def unique_rows(rows: list[Row]) -> list[Row]:
    """One row per change of a commune: a resolution posted twice (a PDF and a Word file, or
    again under another title) gives the same rows. The row kept is the one with an effective
    date, then read from a text layer rather than OCR, then from a document titled as a
    resolution."""

    def rank(r: Row) -> tuple[bool, bool, bool, str]:
        titled = key(r["document"]).startswith("nghị quyết")
        return (not r["effective"], r["evidence"] != "resolution", not titled, r["document_url"])

    seen: set[tuple[str, ...]] = set()
    out: list[Row] = []
    for r in sorted(rows, key=rank):
        change = (
            r["commune_code"],
            r["clause"],
            r["action"],
            r["old_type"].lower(),
            key(r["old_name"]),
            r["new_type"].lower(),
            key(r["new_name"]),
        )
        if change not in seen:
            seen.add(change)
            out.append(r)
    return out


def former_communes(
    ward_old: Table, district_old: Table, ward_mapping: Table
) -> dict[tuple[str, str], tuple[str, str, str, str]]:
    """(2025 commune code, name of an old commune merged into it) -> (old code, old province,
    district, commune): the commune a 2026 resolution writes after an old village ("thôn 2,
    Xuân Du cũ")."""
    columns, rows = district_old
    district = {str(d[columns.index("code")]): str(d[columns.index("name")]) for d in rows}
    columns, rows = ward_old
    old = {str(w[columns.index("code")]): w for w in rows}
    i = {c: columns.index(c) for c in ("name", "district_code", "province_code")}
    m_columns, m_rows = ward_mapping
    out: dict[tuple[str, str], tuple[str, str, str, str]] = {}
    for m in m_rows:
        code, new = (
            str(m[m_columns.index("old_ward_code")]),
            str(m[m_columns.index("new_ward_code")]),
        )
        if w := old.get(code):
            name = str(w[i["name"]])
            ward = (code, str(w[i["province_code"]]), district[str(w[i["district_code"]])], name)
            out[(new, key(name))] = ward
    return out


def village_tables(
    ward_old: Table, district_old: Table, ward_mapping: Table
) -> tuple[Table, Table, dict[str, int]]:
    villages = Villages()
    rows21 = read(ROUND_2021)
    read_26 = [r for path in rounds_2026() for r in read(path)]
    rows26 = unique_rows([r for r in read_26 if r["evidence"].startswith("resolution")])
    province = province_of()

    columns, districts = district_old
    district_code = {
        key(str(d[columns.index("name")])): str(d[columns.index("code")])
        for d in districts
        if d[columns.index("province_code")] == OLD_PROVINCE
    }
    codes = legacy_codes(ward_old)

    def legacy(district: str, commune: str) -> tuple[str, str, str, str]:
        code = codes.get((district_code.get(key(district), ""), key(commune)), "")
        return code, OLD_PROVINCE, district, commune

    formed: dict[str, Row] = {}  # id of each village formed in 2021 -> one of its rows
    for r in rows21:
        ward = legacy(r["district"], r["commune"])
        old = villages.add(
            "legacy", ward, r["old_type"], r["old_name"], "", day_before(r["effective"])
        )
        new = villages.add("legacy", ward, r["new_type"], r["new_name"], r["effective"], "")
        formed.setdefault(new, r)
        villages.mappings.append(
            [
                old,
                new,
                MAPPING_TYPES[r["action"]],
                r["effective"],
                r["document"],
                "",
                f"Phụ lục, trang {r['page']} của PDF",
                r["source_text"],
                r["evidence"],
            ]
        )

    former = former_communes(ward_old, district_old, ward_mapping)
    unresolved = 0
    olds_2026: dict[str, dict[str, str]] = defaultdict(dict)  # commune code -> name -> id
    for r in rows26:
        ward = (r["commune_code"], province[r["commune_code"]], "", r["commune_name"])
        if r.get("old_commune"):
            # "thôn 2, Xuân Du cũ": a village of the old commune, told from "thôn 2" of another
            # old commune merged into the same 2025 commune
            old_ward = former.get((r["commune_code"], key(r["old_commune"])))
            if old_ward is None:
                unresolved += 1
                continue
            old = villages.add(
                "legacy", old_ward, r["old_type"], r["old_name"], "", day_before(r["effective"])
            )
        else:
            old = villages.add(
                "2025", ward, r["old_type"], r["old_name"], "", day_before(r["effective"])
            )
            olds_2026[r["commune_code"]][key(r["old_name"])] = old
        new = villages.add(
            "2025", ward, r["new_type"], r["new_name"], r["effective"], "", ROUND_2026_NAME
        )
        villages.mappings.append(
            [
                old,
                new,
                MAPPING_TYPES[r["action"]],
                r["effective"],
                r["document"],
                r["document_url"],
                f"Điều 1, khoản {r['clause']}"
                if r["clause"][:1].isdigit()
                else r["clause"].replace("phụ lục", "Phụ lục", 1)
                if r["clause"].startswith("phụ lục")
                else r["clause"]
                if r["clause"].startswith("Điều")
                else f"Điều 1, {r['clause']}",
                r["source_text"],
                r["evidence"],
            ]
        )

    linked = link_rounds(villages, formed, olds_2026)
    village, mapping = villages.tables()
    stats = {
        "villages": len(village[1]),
        "mappings": len(mapping[1]),
        "linked_2021_2026": linked,
        "communes_2026": len(olds_2026),
        "rows_2026_left_out": len(read_26) - len(rows26),
        "rows_2026_former_commune_not_found": unresolved,
    }
    return village, mapping, stats


def link_rounds(
    villages: Villages, formed: dict[str, Row], olds_2026: dict[str, dict[str, str]]
) -> int:
    """Map each village formed in 2021 to the same village in the 2026 resolution of the 2025
    commune its 2020 commune went to, matched as pipeline.validate_villages does: the commune
    by name within its district (or the district it merged into later), the village by its
    normalised name. Returns the number of links."""
    communes: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for c in read(PARSED_DIR / "commune_lookup.csv"):
        if c["as_of"] == VILLAGE_ROUND_AS_OF and c["old_province_code"] == OLD_PROVINCE:
            communes[key(c["district"])][key(c["commune"])].add(c["new_ward_code"])
    merged_into: dict[str, str] = {}
    for path in sorted(PARSED_DIR.glob("*-2024.csv")):
        for r in read(path):
            if r["share"] == "district_merge":
                old = re.sub(r"^(huyện|thành phố|thị xã)\s+", "", r["old_name"])
                merged_into[key(old)] = key(r["new_name"])

    def new_communes(district: str, commune: str) -> set[str]:
        within = dict(communes.get(merged_into.get(key(district), ""), {}))
        within.update(communes.get(key(district), {}))
        name = key(commune)
        if name in within:
            return within[name]
        best = process.extractOne(name, list(within), scorer=fuzz.ratio)
        return within[best[0]] if best and best[1] >= 85 else set()

    linked = 0
    for new_2021, r in sorted(formed.items()):
        for target in sorted(new_communes(r["district"], r["commune"])):
            old_2026 = olds_2026.get(target, {}).get(key(r["new_name"]))
            if old_2026 is None:
                continue
            villages.rows[new_2021][-1] = day_before(REARRANGED)
            villages.mappings.append(
                [
                    new_2021,
                    old_2026,
                    "unchanged",
                    REARRANGED,
                    TABLE,
                    "",
                    "",
                    "",
                    "commune_rearranged",
                ]
            )
            linked += 1
    return linked
