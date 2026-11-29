"""Integrity of the data shipped in src/vn_addr/data/ (written by pipeline.export).

The tables are read from the installed package, as the library will read them."""

import hashlib
import json
import re
from functools import cache
from importlib.resources import files

import pytest

DATA = files("vn_addr") / "data"


@cache
def table(name: str) -> list[dict[str, object]]:
    data = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    return [dict(zip(data["columns"], row, strict=True)) for row in data["rows"]]


def codes(name: str, column: str = "code") -> set[object]:
    return {r[column] for r in table(name)}


def test_the_2025_units_are_complete() -> None:
    assert len(table("province_new")) == 34
    assert len(table("ward_new")) == 3321


@pytest.mark.parametrize(
    ("name", "width"),
    [
        ("province_new", 2),
        ("ward_new", 5),
        ("province_old", 2),
        ("district_old", 3),
        ("ward_old", 5),
    ],
)
def test_codes_are_strings_of_fixed_width_listed_once(name: str, width: int) -> None:
    listed = [r["code"] for r in table(name)]
    assert all(isinstance(c, str) and re.fullmatch(rf"\d{{{width}}}", c) for c in listed)
    assert len(listed) == len(set(listed))


@pytest.mark.parametrize(
    ("name", "column", "target"),
    [
        ("ward_new", "province_code", "province_new"),
        ("district_old", "province_code", "province_old"),
        ("ward_old", "district_code", "district_old"),
        ("province_mapping", "old_province_code", "province_old"),
        ("province_mapping", "new_province_code", "province_new"),
        ("ward_mapping", "old_ward_code", "ward_old"),
        ("ward_mapping", "new_ward_code", "ward_new"),
        ("entity_changes", "code", "ward_new"),
        ("commune_history", "new_ward_code", "ward_new"),
        ("commune_lookup", "new_ward_code", "ward_new"),
    ],
)
def test_every_mapping_points_to_a_listed_unit(name: str, column: str, target: str) -> None:
    rows = table(name)
    if name == "entity_changes":
        rows = [r for r in rows if r["level"] == "commune"]
    assert {r[column] for r in rows} <= codes(target)


def test_every_old_commune_is_mapped() -> None:
    assert codes("ward_old") == codes("ward_mapping", "old_ward_code")


def test_the_files_match_the_manifest() -> None:
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    assert (DATA / "VERSION").read_text(encoding="utf-8").strip() == manifest["version"]
    for name, entry in manifest["files"].items():
        text = (DATA / f"{name}.json").read_text(encoding="utf-8")
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == entry["sha256"]
        assert len(table(name)) == entry["rows"]


def test_village_ids_are_unique_and_mappings_point_to_villages() -> None:
    ids = [r["id"] for r in table("village")]
    assert len(ids) == len(set(ids))
    mapped = {r["old_village_id"] for r in table("village_mapping")}
    mapped |= {r["new_village_id"] for r in table("village_mapping")}
    assert mapped <= set(ids)


def test_village_communes_are_listed() -> None:
    for system, target in (("legacy", "ward_old"), ("2025", "ward_new")):
        listed = {r["ward_code"] for r in table("village") if r["ward_system"] == system}
        assert listed - {""} <= codes(target)
