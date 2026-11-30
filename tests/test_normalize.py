"""Tests for vn_addr.normalize."""

import unicodedata

from hypothesis import given
from hypothesis import strategies as st

from vn_addr.normalize import normalize, strip_accents


def test_unicode_forms_and_accent_placement_are_one() -> None:
    nfd = unicodedata.normalize("NFD", "Hòa Bình")
    assert normalize(nfd) == normalize("Hoà Bình") == "hòa bình"
    assert normalize("THUỶ") == normalize("thủy") == "thủy"


def test_spacing_and_punctuation() -> None:
    assert normalize("  Phường   Bến-Nghé. ") == "phường bến nghé"


def test_abbreviations_at_the_start_of_a_component() -> None:
    assert normalize("p.15") == "phường 15"
    assert normalize("P15") == "phường 15"
    assert normalize("f.3") == "phường 3"
    assert normalize("q.1") == "quận 1"
    assert normalize("Q 10") == "quận 10"
    assert normalize("H. Vụ Bản") == "huyện vụ bản"
    assert normalize("x. Liên Minh") == "xã liên minh"
    assert normalize("tt. Yên Minh") == "thị trấn yên minh"
    assert normalize("tx Kỳ Anh") == "thị xã kỳ anh"
    assert normalize("Tp.HCM") == "thành phố hcm"
    assert normalize("t.p Hà Nội") == "thành phố hà nội"
    assert normalize("tdp5") == "tổ dân phố 5"
    assert normalize("kp 3") == "khu phố 3"


def test_abbreviations_only_at_the_start() -> None:
    assert normalize("số 5 p 15") == "số 5 p 15"
    assert normalize("Phúc Xá") == "phúc xá"  # "ph" followed by a letter is not "phường"


def test_strip_accents() -> None:
    assert strip_accents("đường Nguyễn Sỹ Sách") == "duong Nguyen Sy Sach"


@given(st.text())
def test_normalize_is_idempotent(text: str) -> None:
    once = normalize(text)
    assert normalize(once) == once
