"""Villages (thôn, xóm, tổ dân phố, ...): finding one in a commune and following its changes.

Villages have no official code; the data gives each an id (see pipeline.export_villages).
Only the communes with a published village resolution are covered; elsewhere a village name
is kept as written."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from typing import Any

from vn_addr._data import table
from vn_addr.matcher import VILLAGE_TYPES, WARD_TYPES, key, label, loose, split_type
from vn_addr.normalize import normalize

NUMBERED = re.compile(r"(?:số\s*)?(?:\d+\s*[a-z]?|[ivxl]+)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Village:
    id: str
    name: str  # with its type word, e.g. "Thôn Hào Kiệt"
    ward_system: str
    ward_code: str


@cache
def _by_commune() -> dict[tuple[str, str], list[dict[str, Any]]]:
    """(ward_system, commune reference) -> village rows. The reference is the commune code, or
    "district/commune" (normalised names) for an old commune without a code."""
    out: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in table("village"):
        ref = r["ward_code"] or _name_ref(r["district"], r["commune"])
        out[(r["ward_system"], ref)].append(r)
    return dict(out)


def _name_ref(district: str, commune: str) -> str:
    return f"{key(district)}/{key(split_type(normalize(commune), WARD_TYPES)[1])}"


@cache
def _edges() -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in table("village_mapping"):
        out[m["old_village_id"]].append(m)
    return dict(out)


@cache
def _formed() -> frozenset[str]:
    """Villages formed by a rearrangement (the new side of a mapping). A link to the same
    village after the communes were rearranged in 2025 does not form one."""
    return frozenset(
        m["new_village_id"]
        for m in table("village_mapping")
        if m["evidence"] != "commune_rearranged"
    )


@cache
def _rows() -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in table("village")}


def _village(r: dict[str, Any]) -> Village:
    return Village(r["id"], label(r["type"], r["name"]), r["ward_system"], r["ward_code"])


def find(
    text: str, system: str, commune_code: str, district: str = "", commune: str = ""
) -> list[Village]:
    """Villages of a commune named like text ("Xóm 5", "An Lễ"). An old commune without a
    code in the village data is found by its district and commune names."""
    kind, name = split_type(normalize(text), VILLAGE_TYPES)
    rows = list(_by_commune().get((system, commune_code), []))
    if district and commune:
        rows += _by_commune().get((system, _name_ref(district, commune)), [])
    found = [r for r in rows if key(r["name"]) == key(name)]
    if not found:
        found = [r for r in rows if loose(r["name"]) == loose(name)]
    if kind:
        # A numbered village ("Thôn 1", "Tổ 5", "Khối II") exists under several types in one
        # commune, so its type must match; a named one is often written with another type word.
        same = [r for r in found if r["type"] == kind]
        found = same if same or NUMBERED.fullmatch(name) else found
    # The oldest reading first: a village of the round's old state, not one formed in it
    # (the date it was formed is not always known: "thôn 7" became "thôn 6" while the old
    # "thôn 6" became "thôn 2").
    found.sort(key=lambda r: (r["id"] in _formed(), r["valid_from"] != "", r["valid_from"]))
    return [_village(r) for r in found]


def known(system: str, commune_code: str, district: str = "", commune: str = "") -> bool:
    """Whether the data lists villages of the commune."""
    rows = _by_commune()
    if (system, commune_code) in rows:
        return True
    return bool(district and commune) and (system, _name_ref(district, commune)) in rows


def follow(village: Village) -> tuple[list[Village], tuple[str, ...]]:
    """Follow a village through its mappings to the villages in force. Returns the villages
    reached (more than one when it was split) and the steps, old -> new, with their source."""
    steps: list[str] = []
    current = [village.id]
    seen: set[str] = set()
    while True:
        nxt: list[str] = []
        for vid in current:
            edges = [e for e in _edges().get(vid, []) if e["new_village_id"] not in seen]
            if not edges:
                nxt.append(vid)
                continue
            for e in edges:
                old, new = _rows()[vid], _rows()[e["new_village_id"]]
                if e["evidence"] != "commune_rearranged":
                    clause = f", {e['source_clause']}" if e["source_clause"] else ""
                    steps.append(
                        f"{label(old['type'], old['name'])} -> {label(new['type'], new['name'])}"
                        f" ({e['source_doc']}{clause}, {e['effective_date'] or 'ngày chưa rõ'})"
                    )
                nxt.append(e["new_village_id"])
            seen.add(vid)
        if nxt == current:
            break
        current = list(dict.fromkeys(nxt))
    return [_village(_rows()[v]) for v in current], tuple(dict.fromkeys(steps))
