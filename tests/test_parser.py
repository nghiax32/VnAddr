"""Tests for vn_addr.parse, on units listed in the shipped data."""

import pytest

from vn_addr import parse


def test_three_levels_with_a_street() -> None:
    unit = parse("số 5 ngõ 10, Phường Phúc Xá, Quận Ba Đình, Thành phố Hà Nội")
    assert unit is not None
    assert (unit.province_code, unit.district_code, unit.ward_code) == ("01", "001", "00001")
    assert unit.ward_name == "Phường Phúc Xá"
    assert unit.district_name == "Quận Ba Đình"
    assert unit.street == "số 5 ngõ 10"  # not recognised, so kept as written


def test_the_street_is_kept_as_written_without_commas() -> None:
    unit = parse("Số 5 - ngõ 10 p.phúc xá q.ba đình hn")
    assert unit is not None
    assert unit.ward_code == "00001"
    assert unit.street == "Số 5 - ngõ 10"


def test_district_left_out() -> None:
    unit = parse("Phường Phúc Xá, Hà Nội")
    assert unit is not None
    assert (unit.district_code, unit.ward_code) == (None, "00001")


def test_without_diacritics_and_abbreviated() -> None:
    unit = parse("p phuc xa, q ba dinh, tp ha noi")
    assert unit is not None
    assert unit.ward_code == "00001"


def test_without_commas() -> None:
    unit = parse("phuong phuc xa quan ba dinh ha noi")
    assert unit is not None
    assert (unit.district_code, unit.ward_code) == ("001", "00001")


def test_numbered_ward_needs_its_district() -> None:
    unit = parse("p.15, Tân Bình, Tp.HCM")
    assert unit is not None
    assert unit.ward_name == "Phường 15"
    assert unit.district_name == "Quận Tân Bình"


def test_province_aliases() -> None:
    for text in ("HCM", "tphcm", "TP. HCM", "Sài Gòn"):
        unit = parse(text)
        assert unit is not None and unit.province_code == "79", text


def test_the_2025_system() -> None:
    unit = parse("Phường Hồng Hà, Hà Nội", mode="2025")
    assert unit is not None
    assert (unit.ward_code, unit.ward_name) == ("00097", "Phường Hồng Hà")


def test_nothing_found() -> None:
    assert parse("không phải địa chỉ") is None
    with pytest.raises(ValueError):
        parse("Hà Nội", mode="2030")
