"""Tests for vn_addr.convert on the shipped data.

The expected units and clauses are those of the data (the Statistics Office conversion table
and the Standing Committee resolutions it is checked against)."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vn_addr import Status, convert, villages
from vn_addr.converter import _convert
from vn_addr.villages import Village

# Reference cases from the README of vietnamadminunits (https://github.com/tranngocminhhieu/
# vietnamadminunits), not taken from the resolutions. That library picks one ward for a split
# ward; here a split ward gives all its parts, so the expected ward must be among them.
REFERENCE = [
    ("70 nguyễn sỹ sách, p.15, Tân Bình, Tp.HCM", "Phường Tân Sơn"),
    ("Phường Phúc Xá, Quận Ba Đình, Thành phố Hà Nội", "Phường Hồng Hà"),
    ("Phường Bến Nghé, Quận 1, TP.HCM", "Phường Sài Gòn"),
    ("Phường Đa Kao, Quận 1, TP.HCM", "Phường Sài Gòn"),
    ("Phường Tân Định, Quận 1, TP.HCM", "Phường Tân Định"),
    ("Phường Bến Thành, Quận 1, TP.HCM", "Phường Bến Thành"),
    ("Phường Nguyễn Thái Bình, Quận 1, TP.HCM", "Phường Bến Thành"),
]


@pytest.mark.reference
@pytest.mark.parametrize(("address", "ward"), REFERENCE)
def test_reference_cases(address: str, ward: str) -> None:
    result = convert(address)
    assert ward in [c.unit.ward_name for c in result.candidates]
    if result.status is not Status.AMBIGUOUS:
        assert result.best is not None and result.best.ward_name == ward


def test_merged_full_with_its_clause() -> None:
    result = convert("Phường Phúc Xá, Quận Ba Đình, Thành phố Hà Nội")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Phường Hồng Hà, Thành phố Hà Nội"
    assert result.source == "1656/NQ-UBTVQH15, Điều 1, khoản 14"
    assert result.parsed_legacy is not None and result.parsed_legacy.ward_code == "00001"


def test_split_ward_gives_every_part() -> None:
    # 1685/NQ-UBTVQH15, khoản 60 and 61: Phường 15 of Tân Bình went to two wards.
    result = convert("70 nguyễn sỹ sách, p.15, Tân Bình, Tp.HCM")
    assert result.status is Status.AMBIGUOUS
    assert result.best is None
    assert sorted(c.unit.ward_name or "" for c in result.candidates) == [
        "Phường Tân Bình",
        "Phường Tân Sơn",
    ]
    assert all(c.unit.street == "70 nguyễn sỹ sách" for c in result.candidates)
    assert result.source is not None and "khoản 61" in result.source


def test_unchanged_and_renamed() -> None:
    unchanged = convert("Xã Ngọc Long, Huyện Yên Minh, Tỉnh Hà Giang")
    assert unchanged.status is Status.UNCHANGED
    assert unchanged.formatted() == "Xã Ngọc Long, Tỉnh Tuyên Quang"
    renamed = convert("Thị trấn Mường Lát, Huyện Mường Lát, Tỉnh Thanh Hóa")
    assert renamed.status is Status.RENAMED
    assert renamed.formatted() == "Xã Mường Lát, Tỉnh Thanh Hóa"


def test_an_address_already_in_the_2025_units() -> None:
    result = convert("Phường Hồng Hà, Thành phố Hà Nội")
    assert result.status is Status.UNCHANGED
    assert result.best is not None and result.best.ward_code == "00097"


def test_a_commune_made_a_ward_after_2025() -> None:
    # 237/NQ-UBTVQH16: xã Trảng Bom became a ward on 30 April 2026, keeping its code.
    result = convert("Xã Trảng Bom, Đồng Nai")
    assert result.status is Status.UNCHANGED
    assert result.formatted() == "Phường Trảng Bom, Thành phố Đồng Nai"
    assert result.source == "237/NQ-UBTVQH16, Điều 1, khoản 1, điểm a"


def test_a_commune_of_an_earlier_round() -> None:
    # Mỹ Lộc district merged into thành phố Nam Định in 2024 (1104/NQ-UBTVQH15).
    result = convert("xã Mỹ Thành, huyện Mỹ Lộc, Nam Định")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Phường Mỹ Lộc, Tỉnh Ninh Bình"
    assert result.source is not None and result.source.startswith("1104/NQ-UBTVQH15")


def test_a_commune_split_in_an_earlier_round() -> None:
    # 861/NQ-UBTVQH14, khoản 1, điểm b and c: xã Yên Mật went in part to two communes.
    result = convert("xã Yên Mật, huyện Kim Sơn, Ninh Bình")
    assert result.status is Status.AMBIGUOUS
    assert sorted(c.unit.ward_name or "" for c in result.candidates) == [
        "Xã Phát Diệm",
        "Xã Quang Thiện",
    ]


def test_the_village_of_a_commune_of_an_earlier_round() -> None:
    # xã Cổ Am joined xã Vĩnh Am in 2024 (1232/NQ-UBTVQH15); thôn Cổ Am 5 of xã Vĩnh Am was
    # renamed thôn Cổ Am 3 in 2026 (resolution 15/NQ-HĐND of xã Vĩnh Am, Điều 2).
    result = convert("Thôn Cổ Am 5, xã Cổ Am, huyện Vĩnh Bảo, Hải Phòng")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Thôn Cổ Am 3, Xã Vĩnh Am, Thành phố Hải Phòng"
    assert len(result.village_history) == 1


def test_the_village_chooses_between_the_parts_of_an_earlier_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Made-up village data: a village of xã Yên Mật (split in 2019 between Phát Diệm and Quang
    # Thiện) is made to lead to a village of Quang Thiện. The village has a name, not a number:
    # a numbered village is not looked for in a 2025 commune formed from several old ones.
    parts = {
        c.unit.ward_name: c.unit.ward_code
        for c in convert("xã Yên Mật, huyện Kim Sơn, Ninh Bình").candidates
    }
    code = parts["Xã Quang Thiện"] or ""
    new = Village("v-new", "Xóm Đông", "2025", code)
    monkeypatch.setattr(
        villages,
        "find",
        lambda text, system, commune_code, *a, **k: [new] if commune_code == code else [],
    )
    monkeypatch.setattr(villages, "follow", lambda village: ([new], ()))
    result = convert("Xóm Đông, xã Yên Mật, huyện Kim Sơn, Ninh Bình")
    assert result.status is Status.SPLIT_PARTIAL
    assert result.best is not None and result.best.ward_name == "Xã Quang Thiện"
    assert result.best.village_name == "Xóm Đông"
    assert {c.unit.ward_name: c.unit.village_name for c in result.candidates} == {
        "Xã Phát Diệm": None,
        "Xã Quang Thiện": "Xóm Đông",
    }


def test_a_commune_moved_in_part_only_once() -> None:
    result = convert("xã Bình Long, huyện Hòa An, Cao Bằng")
    assert result.status is Status.SPLIT_PARTIAL
    assert result.formatted() == "Xã Hòa An, Tỉnh Cao Bằng"


def test_an_island_district_without_communes() -> None:
    result = convert("Huyện Côn Đảo, Tỉnh Bà Rịa - Vũng Tàu")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Đặc khu Côn Đảo, Thành phố Hồ Chí Minh"
    assert result.source == "1685/NQ-UBTVQH15, Điều 1, khoản 163"


def test_a_corrected_code() -> None:
    # The conversion table gives xã Mỹ Hưng the code of xã Hồng Quang; corrected to 01651.
    result = convert("Xã Mỹ Hưng, Huyện Quảng Hòa, Cao Bằng")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Xã Phục Hòa, Tỉnh Cao Bằng"


def test_the_village_is_followed_through_both_rounds() -> None:
    # CLAUDE.md, section 2.6: Resolution 63/2021/NQ-HĐND of Nam Định, then the 2026
    # resolution of the People's Council of Liên Minh commune.
    result = convert("An Lễ, xã Liên Minh, huyện Vụ Bản, Nam Định")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Thôn Hào Kiệt, Xã Liên Minh, Tỉnh Ninh Bình"
    assert len(result.village_history) == 2
    assert result.village_history[0].startswith("Thôn An Lễ -> Thôn Nhất Giáp (63/2021/NQ-HĐND")
    assert result.village_history[1].startswith("Thôn Nhất Giáp -> Thôn Hào Kiệt")


def test_an_unknown_village_stays_in_the_street() -> None:
    result = convert("Xóm Không Có, Phường Phúc Xá, Quận Ba Đình, Hà Nội")
    assert result.best is not None
    assert result.best.street == "Xóm Không Có"
    assert result.village_history == ()
    assert result.notes == (
        'the village data does not cover Phường Phúc Xá yet: "Xóm Không Có" is kept as written,'
        " not checked",
    )


def test_a_village_missing_from_the_village_data_is_noted() -> None:
    # Liên Minh (Vụ Bản) has village data; the villages below are made up and not in it.
    result = convert("làng abư;fịacvj  xã Liên minh huyện vụ bản tỉnh Nam Định")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "làng abư;fịacvj, Xã Liên Minh, Tỉnh Ninh Bình"
    assert len(result.notes) == 1
    assert result.notes[0].startswith("the village data of Xã Liên Minh does not list this")
    assert result.notes[0].endswith(': "làng abư;fịacvj" is kept as written, not checked')
    new = convert("thôn Abc, xã Liên Minh, Ninh Bình")
    assert new.status is Status.UNCHANGED
    assert new.notes[0].startswith("the village data of Xã Liên Minh does not list this")


@pytest.mark.parametrize("village", ["Khối 8", "khu vực 2", "khóm 3", "Buôn Ea Kao", "Plei 1"])
def test_the_unit_words_of_other_provinces_are_villages(village: str) -> None:
    # Made-up villages (test data) of a commune without village data.
    result = convert(f"{village}, phường Ba Đình, Hà Nội")
    assert result.notes == (
        f'the village data does not cover Phường Ba Đình yet: "{village}" is kept as written, '
        "not checked",
    )


def test_a_split_village_is_not_chosen_and_says_so() -> None:
    # Hải Phòng, phường Thạch Khôi, resolution, clauses 1 and 2: Tổ dân phố Số 1 is split
    # between Phú Quý and Phú Tảo. https://cdn.haiphong.gov.vn/gov-hpg/6853/tintuc/2026/6/_4_-nq-ve-thanh-lap-to-chuc-lai-cac-to-dan-pho.signed639179075064146707.pdf
    result = convert("tổ dân phố Số 1, Phường Thạch Khôi, Thành phố Hải Phòng")
    assert result.best is not None and result.best.village_name is None
    assert result.notes == (
        'the village "tổ dân phố Số 1" was split between Tổ dân phố Phú Tảo, Tổ dân phố Phú Quý:'
        " the village is not chosen",
    )


def test_a_numbered_village_of_another_type_is_not_taken() -> None:
    # "Xóm Số 1" (test data) is not Tổ dân phố Số 1 of the same ward.
    result = convert("xóm Số 1, Phường Thạch Khôi, Thành phố Hải Phòng")
    assert result.village_history == ()
    assert result.notes[0].startswith("the village data of Phường Thạch Khôi does not list")


def test_the_end_of_a_2025_ward_name_is_not_an_old_district() -> None:
    # "Đông Hà" is also the former thành phố Đông Hà, which Phường Nam Đông Hà is in.
    result = convert("Phường Nam Đông Hà, Tỉnh Quảng Trị")
    assert result.status is Status.UNCHANGED
    assert result.formatted() == "Phường Nam Đông Hà, Tỉnh Quảng Trị"


def test_a_known_village_or_a_street_gives_no_note() -> None:
    assert convert("An Lễ, xã Liên Minh, huyện Vụ Bản, Nam Định").notes == ()
    assert convert("số 5 ngõ 10, Phường Phúc Xá, Quận Ba Đình, Hà Nội").notes == ()


def test_a_village_of_the_2025_units_with_the_old_commune() -> None:
    # Thôn Hào Kiệt was formed on 1 July 2026 in the new Liên Minh commune; written with the
    # old commune, it is found among the villages of the commune that commune became.
    result = convert("thôn Hào Kiệt, xã Liên Minh, huyện Vụ Bản, Nam Định")
    assert result.formatted() == "Thôn Hào Kiệt, Xã Liên Minh, Tỉnh Ninh Bình"
    assert result.best is not None and result.best.street is None
    assert result.notes == ()


def test_the_village_chooses_the_commune_of_the_same_name() -> None:
    # Thôn 5 of the 2025 Kiến Hưng commune (Hải Phòng) became thôn Ngọc Liễn (resolution of
    # the commune council, Điều 1, khoản 2). The old Kiến Hưng commune of Kiến Thụy district
    # was split between Kiến Thụy and Kiến Hưng; without a district both readings stand.
    assert convert("Xã Kiến Hưng, Thành phố Hải Phòng").status is Status.AMBIGUOUS
    result = convert("Thôn 5, Xã Kiến Hưng, Thành phố Hải Phòng")
    assert result.formatted() == "Thôn Ngọc Liễn, Xã Kiến Hưng, Thành phố Hải Phòng"
    # The 2025 Kiến Hưng commune was formed from Kiến Hưng, Tân Trào and Đoàn Xá, and the
    # resolution does not say which of them "thôn 5" was of: written with the old commune, the
    # numbered village does not choose the commune.
    with_district = convert("Thôn 5, Xã Kiến Hưng, Huyện Kiến Thụy, Thành phố Hải Phòng")
    assert with_district.status is Status.AMBIGUOUS
    assert {c.unit.ward_name: c.unit.village_name for c in with_district.candidates} == {
        "Xã Kiến Thụy": None,
        "Xã Kiến Hưng": None,
    }


def test_a_numbered_village_is_not_looked_for_in_a_commune_formed_from_several() -> None:
    # "thôn 5" of the 2025 Kiến Hưng commune (Hải Phòng) became thôn Ngọc Liễn, but the
    # commune was formed from Kiến Hưng, Tân Trào and Đoàn Xá: the old Tân Trào commune is not
    # known to have been the one with that "thôn 5".
    result = convert("Thôn 5, Xã Tân Trào, Huyện Kiến Thụy, Thành phố Hải Phòng")
    assert result.formatted() == "Thôn 5, Xã Kiến Hưng, Thành phố Hải Phòng"
    assert result.best is not None and result.best.village_name is None
    assert result.village_history == ()
    assert result.notes == (
        'Xã Kiến Hưng lists a "Thôn 5" but was formed from several old communes, each of which'
        " may have had one: the village is kept as written, not followed",
    )


def test_villages_of_the_same_name_are_told_apart_by_the_old_commune() -> None:
    # The 2026 resolution of Xuân Du (Thanh Hóa) writes "thôn 2, Xuân Du cũ" (khoản 12) and
    # "thôn 2, Cán Khê cũ" (khoản 5): two villages of the old communes merged into Xuân Du.
    xuan_du = convert("thôn 2, xã Xuân Du, huyện Như Thanh, Thanh Hóa")
    assert xuan_du.formatted() == "Thôn Xuân Thành, Xã Xuân Du, Tỉnh Thanh Hóa"
    can_khe = convert("thôn 2, xã Cán Khê, huyện Như Thanh, Thanh Hóa")
    assert can_khe.formatted() == "Thôn Xuân Hòa, Xã Xuân Du, Tỉnh Thanh Hóa"
    # written with the 2025 commune, "thôn 2" may be either: it is kept as written
    kept = convert("thôn 2, xã Xuân Du, Thanh Hóa")
    assert kept.best is not None and kept.best.village_name is None
    assert kept.best.street == "thôn 2"
    assert kept.village_history == ()


def test_the_village_chooses_between_the_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    # Made-up village data: no split ward of the shipped data has village data yet. A village
    # of Đa Kao (split between Tân Định and Sài Gòn) is made to lead to a village of Tân Định.
    tan_dinh = convert("Phường Tân Định, Quận 1, TP.HCM").best
    assert tan_dinh is not None and tan_dinh.ward_code is not None
    old = Village("v-old", "Khu phố 1", "legacy", "26737")
    new = Village("v-new", "Khu phố 1", "2025", tan_dinh.ward_code)
    monkeypatch.setattr(villages, "find", lambda *args, **kwargs: [old])
    monkeypatch.setattr(villages, "follow", lambda village: ([new], ("Khu phố 1 -> Khu phố 1",)))
    result = convert("Khu phố 1, Phường Đa Kao, Quận 1, TP.HCM")
    assert result.status is Status.SPLIT_PARTIAL
    assert result.best is not None and result.best.ward_name == "Phường Tân Định"
    assert result.best.village_name == "Khu phố 1"


def test_province_only() -> None:
    result = convert("Tỉnh Hà Giang")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Tỉnh Tuyên Quang"
    assert convert("Hà Nội").status is Status.UNCHANGED


def test_not_found() -> None:
    for text in ("", "   ", "không phải địa chỉ", ",,,"):
        result = convert(text)
        assert result.status is Status.NOT_FOUND
        assert result.formatted() == ""


def test_short_format_leaves_out_type_words() -> None:
    result = convert("Phường Phúc Xá, Quận Ba Đình, Thành phố Hà Nội")
    assert result.formatted(short=True) == "Hồng Hà, Hà Nội"


def test_the_same_input_gives_the_same_result() -> None:
    address = "Phường Đa Kao, Quận 1, TP.HCM"
    assert convert(address) == convert(address)


@settings(max_examples=200, deadline=None)
@given(st.text(max_size=80))
def test_a_dirty_input_never_raises(text: str) -> None:
    result = convert(text)
    assert isinstance(result.status, Status)


@settings(max_examples=300, deadline=None)
@given(st.text(alphabet="aăâbcdđeêghiklmnoôơpqrstuưvxyàáảãạ ,.-0123456789PQXHTp", max_size=60))
def test_the_conversion_itself_does_not_fail(text: str) -> None:
    # convert() turns any error into NOT_FOUND; the conversion under it must not need that.
    _convert(text, 88.0)


def test_components_in_the_other_order() -> None:
    result = convert("Thành phố Hà Nội, Quận Ba Đình, Phường Phúc Xá")
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Phường Hồng Hà, Thành phố Hà Nội"


def test_a_typo_within_the_district() -> None:
    # One letter wrong ("Bìnj"); within huyện Chợ Mới the closest commune is xã Bình Văn.
    result = convert("Xã Bìnj Văn, Huyện Chợ Mới, Tỉnh Bắc Kạn")
    assert result.parsed_legacy is not None
    assert result.parsed_legacy.ward_name == "Xã Bình Văn"
    assert result.best is not None
    assert "fuzzy" in result.candidates[0].reason


def test_a_commune_not_in_its_district_is_not_found() -> None:
    # xã Phú Châu is a commune of huyện Ba Vì, not of quận Nam Từ Liêm.
    result = convert("Xã Phú Châu, Quận Nam Từ Liêm, Thành phố Hà Nội")
    assert result.status is Status.NOT_FOUND
    assert result.best is None
    assert result.candidates[0].unit.province_code == "01"


def test_an_exact_old_commune_beats_a_fuzzy_new_one() -> None:
    # No district: "Ia Tô" is an old commune of Gia Lai; "Ia Tôr" is a 2025 commune.
    result = convert("Xã Ia Tô, Tỉnh Gia Lai")
    assert result.best is not None and result.best.ward_name != "Xã Ia Tôr"


def test_an_old_and_a_new_commune_of_one_name_are_both_given() -> None:
    # No district: xã Mường Than (huyện Than Uyên) went to xã Than Uyên in 2025, and there is
    # also a 2025 xã Mường Than in the same province.
    result = convert("Xã Mường Than, Tỉnh Lai Châu")
    assert result.status is Status.AMBIGUOUS
    assert {"Xã Mường Than", "Xã Than Uyên"} <= {c.unit.ward_name for c in result.candidates}


@pytest.mark.parametrize(
    "address",
    [
        "xã Vinh An, huyện Phú Vang, tỉnh Thừa Thiên Huế",
        "xa vinh an phu vang thua thien hue",
        "Vinh An, Phú Vang, TT-Huế",
        "Vinh An, Phú Vang, TTH",
        "Vinh An, Phú Vang, Huế",
    ],
)
def test_the_former_name_of_hue_province(address: str) -> None:
    # Tỉnh Thừa Thiên Huế became Thành phố Huế on 1 January 2025; 1675/NQ-UBTVQH15 then
    # merged Vinh An into Phú Vinh.
    result = convert(address)
    assert result.status is Status.MERGED_FULL
    assert result.formatted() == "Xã Phú Vinh, Thành phố Huế"
