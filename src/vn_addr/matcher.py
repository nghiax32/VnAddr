"""Matching of address components to units, in tiers from cheap to costly:

1. the normalised name;
2. the name without diacritics;
3. fuzzy matching (rapidfuzz), only within the province or district already found.

A type word in the input ("phường", "huyện") narrows the units to that type when some of them
have it; units of another type are kept otherwise, since a unit's type can change (a commune
made a ward keeps its code)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cache, lru_cache

from rapidfuzz import fuzz, process

from vn_addr._data import table
from vn_addr.normalize import normalize, strip_accents

FUZZY_CUTOFF = 88.0
DISTRICT_RELAX = 5.0  # fuzzy cutoff lowered by this much within a known district (see eval/)
TYPE_MISMATCH = 0.9  # score factor for a unit whose type differs from the type word written

PROVINCE_TYPES = {"tỉnh": "tinh", "thành phố": "thanh_pho"}
DISTRICT_TYPES = {"quận": "quan", "huyện": "huyen", "thị xã": "thi_xa", "thành phố": "thanh_pho"}
WARD_TYPES = {"phường": "phuong", "xã": "xa", "thị trấn": "thi_tran", "đặc khu": "dac_khu"}
VILLAGE_TYPES = {
    "tổ dân phố": "to_dan_pho",
    "khu phố": "khu_pho",
    "khu dân cư": "khu_dan_cu",
    "khu vực": "khu_vuc",
    "tiểu khu": "tieu_khu",
    "tổ dân cư": "to_dan_cu",
    "thôn": "thon",
    "xóm": "xom",
    "làng": "lang",
    "ấp": "ap",
    "bản": "ban",
    "đội": "doi",
    "khóm": "khom",
    "khối": "khoi",
    "buôn": "buon",
    "plei": "plei",
    "khu": "khu",
    "tổ": "to",
}
TYPE_LABELS = {
    "tinh": "Tỉnh",
    "thanh_pho": "Thành phố",
    "quan": "Quận",
    "huyen": "Huyện",
    "thi_xa": "Thị xã",
    "phuong": "Phường",
    "xa": "Xã",
    "thi_tran": "Thị trấn",
    "dac_khu": "Đặc khu",
    "thon": "Thôn",
    "xom": "Xóm",
    "lang": "Làng",
    "ap": "Ấp",
    "ban": "Bản",
    "to_dan_pho": "Tổ dân phố",
    "khu_pho": "Khu phố",
    "khu_dan_cu": "Khu dân cư",
    "khu_vuc": "Khu vực",
    "tieu_khu": "Tiểu khu",
    "to_dan_cu": "Tổ dân cư",
    "khom": "Khóm",
    "khoi": "Khối",
    "buon": "Buôn",
    "plei": "Plei",
    "doi": "Đội",
    "khu": "Khu",
    "to": "Tổ",
}
# Province names written without their usual form, matched only as a province.
PROVINCE_ALIASES = {
    "hcm": "hồ chí minh",
    "tphcm": "hồ chí minh",
    "tp hcm": "hồ chí minh",
    "sg": "hồ chí minh",
    "sài gòn": "hồ chí minh",
    "ho chi minh": "hồ chí minh",
    "hn": "hà nội",
    "brvt": "bà rịa vũng tàu",
    # Tỉnh Thừa Thiên Huế became Thành phố Huế on 1 January 2025 (Resolution 175/2024/QH15);
    # older addresses keep the former name. "tt huế" is normalised as "thị trấn huế".
    "thừa thiên huế": "huế",
    "thua thien hue": "huế",
    "thị trấn huế": "huế",
    "tth": "huế",
}


@lru_cache(maxsize=1 << 16)
def key(name: str) -> str:
    """A name in matching form: normalised, numbers without leading zeros ("01" -> "1")."""
    return re.sub(r"\b0+(\d)", r"\1", normalize(name))


@lru_cache(maxsize=1 << 16)
def loose(name: str) -> str:
    return strip_accents(key(name))


def label(kind: str, name: str) -> str:
    """("phuong", "Tân Sơn") -> "Phường Tân Sơn"."""
    word = TYPE_LABELS.get(kind, "")
    return f"{word} {name}" if word else name


def split_type(text: str, types: dict[str, str]) -> tuple[str | None, str]:
    """A normalised component and a type table -> (type code or None, name). A type word
    written without diacritics ("phuong 15") is recognised too."""
    words = sorted(types, key=len, reverse=True)
    for word in words:
        if text.startswith(word + " "):
            return types[word], text[len(word) + 1 :]
    plain = strip_accents(text)
    for word in words:
        if plain.startswith(strip_accents(word) + " "):
            return types[word], text[len(word) + 1 :]
    return None, text


def _find(index: Index | None, text: str, types: dict[str, str], fuzzy: float) -> list[Match]:
    """Find a component in an index: its name after the type word, else the whole text as a
    name ("Xa Dung" is a commune, not "xã Dung")."""
    if index is None:
        return []
    whole = normalize(text)
    kind, name = split_type(whole, types)
    found = index.find(name, kind, fuzzy)
    if not found and name != whole:
        found = index.find(whole, None, 101.0)
    return found


@dataclass(frozen=True, slots=True)
class Match:
    code: str
    score: float  # 1.0 exact, 0.95 without diacritics, fuzzy ratio / 100 otherwise
    how: str  # "exact" | "no_accent" | "fuzzy"


class Index:
    """Names of a set of units -> their codes, with each unit's type."""

    def __init__(self) -> None:
        self.exact: dict[str, list[str]] = defaultdict(list)
        self.plain: dict[str, list[str]] = defaultdict(list)
        self.kind: dict[str, str] = {}
        self._names: list[str] | None = None

    def add(self, code: str, name: str, kind: str) -> None:
        if code not in self.exact[key(name)]:
            self.exact[key(name)].append(code)
        if code not in self.plain[loose(name)]:
            self.plain[loose(name)].append(code)
        self.kind[code] = kind
        self._names = None

    def find(self, name: str, kind: str | None, fuzzy: float = FUZZY_CUTOFF) -> list[Match]:
        found = [Match(c, 1.0, "exact") for c in self.exact.get(key(name), [])]
        if not found:
            found = [Match(c, 0.95, "no_accent") for c in self.plain.get(loose(name), [])]
        if not found and fuzzy <= 100:
            if self._names is None:
                self._names = list(self.exact)
            best = process.extractOne(key(name), self._names, scorer=fuzz.ratio, score_cutoff=fuzzy)
            if best and best[1] >= fuzzy:
                found = [Match(c, best[1] / 100, "fuzzy") for c in self.exact[best[0]]]
        if kind:
            typed = [m for m in found if self.kind[m.code] == kind]
            # Units of another type are kept (a type can change), with a lower score.
            found = typed or [Match(m.code, m.score * TYPE_MISMATCH, m.how) for m in found]
        return found


def _index(rows: tuple[dict[str, object], ...], group: str | None) -> dict[str, Index]:
    indexes: dict[str, Index] = defaultdict(Index)
    for r in rows:
        indexes[str(r[group]) if group else ""].add(str(r["code"]), str(r["name"]), str(r["type"]))
    return dict(indexes)


@cache
def provinces(system: str) -> Index:
    """system: "legacy" (63 provinces) or "2025" (34)."""
    return _index(table("province_old" if system == "legacy" else "province_new"), None)[""]


@cache
def districts() -> dict[str, Index]:
    """Districts before 1 July 2025, by province code."""
    return _index(table("district_old"), "province_code")


@cache
def wards_by_district() -> dict[str, Index]:
    return _index(table("ward_old"), "district_code")


@cache
def wards_by_province(system: str) -> dict[str, Index]:
    return _index(table("ward_old" if system == "legacy" else "ward_new"), "province_code")


def find_province(text: str, system: str, fuzzy: float = FUZZY_CUTOFF) -> list[Match]:
    kind, name = split_type(normalize(text), PROVINCE_TYPES)
    if name in PROVINCE_ALIASES:
        # The type written with a former name ("tỉnh Thừa Thiên Huế") is not that of the unit.
        kind, name = None, PROVINCE_ALIASES[name]
    elif kind is None and normalize(text) in PROVINCE_ALIASES:
        name = PROVINCE_ALIASES[normalize(text)]
    return provinces(system).find(name, kind, fuzzy)


def find_district(text: str, province: str, fuzzy: float = FUZZY_CUTOFF) -> list[Match]:
    return _find(districts().get(province), text, DISTRICT_TYPES, fuzzy)


def find_ward(
    text: str, system: str, province: str, district: str | None, fuzzy: float = FUZZY_CUTOFF
) -> list[Match]:
    if system == "legacy" and district:
        # Within one district (10 to 30 communes) a looser fuzzy match is safe.
        index = wards_by_district().get(district)
        if fuzzy <= 100:
            fuzzy -= DISTRICT_RELAX
    else:
        index = wards_by_province(system).get(province)
    return _find(index, text, WARD_TYPES, fuzzy)


@cache
def units(name: str) -> dict[str, dict[str, object]]:
    """The rows of a unit table by code."""
    return {str(r["code"]): r for r in table(name)}


def province_label(code: str, system: str) -> str:
    r = units("province_old" if system == "legacy" else "province_new")[code]
    return label(str(r["type"]), str(r["name"]))


def district_label(code: str) -> str:
    r = units("district_old")[code]
    return label(str(r["type"]), str(r["name"]))


def ward_label(code: str, system: str) -> str:
    r = units("ward_old" if system == "legacy" else "ward_new")[code]
    return label(str(r["type"]), str(r["name"]))
