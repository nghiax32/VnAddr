"""Tests for the helpers of the export step (pipeline.export, pipeline.export_villages).

Names are verbatim from data/interim/parsed/crosswalk.csv and villages-ninh-binh.csv."""

import pytest

from pipeline.export import DISTRICT_TYPES, WARD_TYPES, clause_order, resolve_conflicts, typed
from pipeline.export_villages import Villages, day_before, village_id


def test_the_type_word_is_split_from_the_name() -> None:
    assert typed("Thị Xã Ninh Hòa", DISTRICT_TYPES) == ("Ninh Hòa", "thi_xa")
    assert typed("Thành Phố Đồng Hới", DISTRICT_TYPES) == ("Đồng Hới", "thanh_pho")
    assert typed("Thị Trấn Yên Minh", WARD_TYPES) == ("Yên Minh", "thi_tran")
    assert typed("phường Vĩnh Hải", WARD_TYPES) == ("Vĩnh Hải", "phuong")


def test_clauses_are_ordered_by_number() -> None:
    keys = [("1656/NQ-UBTVQH15", "Điều 1, khoản 110"), ("1656/NQ-UBTVQH15", "Điều 1, khoản 14")]
    assert sorted(keys, key=clause_order) == keys[::-1]


def test_a_village_read_twice_gets_one_id() -> None:
    villages = Villages()
    ward = ("13540", "37", "", "Bình An")
    first = villages.add("2025", ward, "thôn", "Vị Thượng", "", "")
    again = villages.add("2025", ward, "Thôn", "Vị Thượng", "", day_before("2026-07-01"))
    assert first == again
    assert villages.rows[first][-1] == "2026-06-30"  # the end date is filled in when known
    assert village_id("2025", "13540", "thon", "Vị Thượng", "") == first
    assert village_id("2025", "13540", "thon", "Vị Thượng", "2026-07-01") != first


def test_decisions_on_conflicting_sources_are_applied_to_the_mapping() -> None:
    # Made-up test data: codes, documents and notes are not real.
    rows: list[list[object]] = [
        ["00001", "00010", "merged_full", "Nhập toàn bộ", "", "", ""],
        ["00002", "00020", "merged_full", "Nhập toàn bộ", "1/NQ", "Điều 1, khoản 2", ""],
        ["00003", "00030", "split_partial", "Nhập một phần", "", "", ""],
    ]
    texts = {("1/NQ", "Điều 1, khoản 1"): "1. ...", ("1/NQ", "Điều 1, khoản 2"): "2. ..."}
    base = {"source_doc": "1/NQ", "note": "decided"}
    conflicts = [
        {
            **base,
            "old_ward_code": "00001",
            "new_ward_code": "00010",
            "action": "link",
            "mapping_type": "merged_full",
            "source_clause": "Điều 1, khoản 1",
        },
        {
            **base,
            "old_ward_code": "00002",
            "new_ward_code": "00020",
            "action": "set",
            "mapping_type": "split_partial",
            "source_clause": "Điều 1, khoản 2",
        },
        {
            **base,
            "old_ward_code": "00002",
            "new_ward_code": "00010",
            "action": "add",
            "mapping_type": "split_partial",
            "source_clause": "Điều 1, khoản 1",
        },
        {
            **base,
            "old_ward_code": "00003",
            "new_ward_code": "00030",
            "action": "remove",
            "mapping_type": "",
            "source_clause": "",
        },
    ]
    resolve_conflicts(rows, conflicts, texts)
    assert sorted(rows, key=str) == [
        ["00001", "00010", "merged_full", "Nhập toàn bộ", "1/NQ", "Điều 1, khoản 1", "decided"],
        ["00002", "00010", "split_partial", "", "1/NQ", "Điều 1, khoản 1", "decided"],
        ["00002", "00020", "split_partial", "Nhập toàn bộ", "1/NQ", "Điều 1, khoản 2", "decided"],
    ]


def test_a_decision_that_finds_nothing_to_change_stops_the_export() -> None:
    # Made-up test data.
    conflict = {"old_ward_code": "00009", "new_ward_code": "00090", "action": "remove"}
    with pytest.raises(SystemExit):
        resolve_conflicts([], [conflict], {})
