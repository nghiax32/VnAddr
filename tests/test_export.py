"""Tests for the helpers of the export step (pipeline.export, pipeline.export_villages).

Names are verbatim from data/interim/parsed/crosswalk.csv and villages-ninh-binh.csv."""

from pipeline.export import DISTRICT_TYPES, WARD_TYPES, clause_order, typed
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
