"""Village parser tests on text copied from the Resolution of the People's Council of Liên Minh
commune (Ninh Bình) on rearranging villages in 2026, adopted on 23 June 2026."""

import zipfile
from pathlib import Path

import pytest

from pipeline import parse_villages
from pipeline.parse_villages import (
    COUNTS,
    FOUND,
    KEEP,
    NOTE,
    PART,
    RENAME,
    commune_sections,
    first_sentence,
    fix_ocr,
    general_sentence,
    parse_document,
    read_general,
    read_text,
    unit,
    units,
)

LIEN_MINH = """HỘI ĐỒNG NHÂN DÂN CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM
XÃ LIÊN MINH Độc lập - Tự do - Hạnh phúc
NGHỊ QUYẾT
Về việc sắp xếp, tổ chức lại thôn (xóm) trên địa bàn xã Liên Minh năm 2026
QUYẾT NGHỊ:
Điều 1. Sắp xếp, tổ chức lại thôn trên địa bàn xã như sau:
1. Thành lập thôn Thượng trên cơ sở nhập toàn bộ Đội 1 xóm Thượng với
Đội 2 xóm Thượng.
3. Thành lập thôn Hào Kiệt trên cơ sở nhập toàn bộ Đội 6 Nhì Giáp với Đội
7 Nhì Giáp và thôn Nhất Giáp.
2
10. Thành lập thôn Cố Bản trên cơ sở nhập toàn thôn Phong Vinh với thôn
Đồng Tiến và thôn Làng Mới.
13. Giữ nguyên thôn Đại Lại.
Lý do không thực hiện sắp xếp, tổ chức lại: Đảm bảo theo quy định tại Nghị
định số 185/2026/NĐ-CP ngày 26/5/2026 của Chính phủ.
Điều 3. Nghị quyết có hiệu lực thi hành kể từ ngày 01 tháng 7 năm 2026.
Nghị quyết này đã được Hội đồng nhân dân xã Liên Minh khoá II kỳ họp thứ
hai thông qua ngày 23 tháng 6 năm 2026./.
"""

BASE = {"commune_code": "13786", "commune_name": "Liên Minh", "document": "", "document_url": ""}


def test_liên_minh_resolution() -> None:
    rows, unread = parse_document(LIEN_MINH, BASE)
    assert unread == []
    got = [(r.clause, r.action, r.old_type, r.old_name, r.new_type, r.new_name) for r in rows]
    assert got == [
        ("1", "merged", "đội", "1 xóm Thượng", "thôn", "Thượng"),
        ("1", "merged", "đội", "2 xóm Thượng", "thôn", "Thượng"),
        ("3", "merged", "đội", "6 Nhì Giáp", "thôn", "Hào Kiệt"),
        ("3", "merged", "đội", "7 Nhì Giáp", "thôn", "Hào Kiệt"),
        ("3", "merged", "thôn", "Nhất Giáp", "thôn", "Hào Kiệt"),
        ("10", "merged", "thôn", "Phong Vinh", "thôn", "Cố Bản"),
        ("10", "merged", "thôn", "Đồng Tiến", "thôn", "Cố Bản"),
        ("10", "merged", "thôn", "Làng Mới", "thôn", "Cố Bản"),
        ("13", "unchanged", "thôn", "Đại Lại", "thôn", "Đại Lại"),
    ]
    assert {(r.evidence, r.adopted, r.effective) for r in rows} == {
        ("resolution", "2026-06-23", "2026-07-01")
    }


def test_household_counts_are_not_read_as_names() -> None:
    # Clauses as read from the 2026 documents of Bình An commune (resolution, OCR: clauses 4 and
    # 12) and Lê Hồ commune (notice: clause 6), copied from data/interim/parsed.
    found = (
        "Thành lập thôn Cổ Viễn với tổng số hộ gia đình là 603 hộ, số nhân khẩu là 2.503 người "
        "trên cơ sở nhập toàn bộ thôn 1 Hưng Công với thôn 2 Hưng Công."
    )
    renamed = (
        "Đổi tên thôn 1 An Nội thành thôn Tân Phong với tổng số hộ gia đình là 715 hộ; số nhân "
        "khẩu là 2.369 người. Lý do không thực hiện sắp xếp, tô chức lại: thôn có trên 400 hộ."
    )
    kept = (
        "Giữ nguyên Tổ dân phố 1 Lạc Nhuế, số hộ gia đình là 911 hộ, số nhân khẩu là 3.159 người."
    )

    def clean(text: str) -> str:
        return COUNTS.sub("", first_sentence(text))

    match = FOUND.match(clean(found))
    assert match is not None
    assert unit(match.group("new")) == ("thôn", "Cổ Viễn")
    assert units(match.group("old")) == [("thôn", "1 Hưng Công"), ("thôn", "2 Hưng Công")]
    match = RENAME.match(clean(renamed))
    assert match is not None
    assert unit(match.group("new")) == ("thôn", "Tân Phong")
    match = KEEP.match(clean(kept))
    assert match is not None
    assert units(match.group("list")) == [("tổ dân phố", "1 Lạc Nhuế")]


# Lines of the Resolution of the People's Council of Bình An commune (Ninh Bình) on rearranging
# villages in 2026, adopted on 23 June 2026 (11/NQ-HĐND), as read by OCR: the heading, the
# start of Điều 1, clauses 9 to 11 and the effective date, copied without change; the lines in
# between are left out.
BINH_AN = """HỘI ĐỒNG NHÂN DÂN CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM

XÃ BÌNH AN Độc lập - Tự do - Hạnh phúc
Số: 11/NQ-HĐND Bình An, ngày 23 tháng 06 năm 2026
NGHỊ QUYÉT

Điều 1. Sắp xếp, tổ chức lại thôn trên địa bàn xã Bình An như sau: ⁄
9. Thành lập thôn Yên Đỗ với tổng số hộ gia đình là 821 hộ, số nhân khâu là 2.725
người trên cơ sở nhập toàn bộ thôn Vị Thượng với thôn VỊ Hạ, thôn Đồng Quan và khu
dân cư các hộ phía Tây đường 495B của thôn Duy Dương (gồm 45 hộ, 185 nhân khẩu).

10. Thành lập thôn Duy Minh với tông số hộ gia đình là 600 hộ, số nhân khâu là
2.052 người, trên cơ sở nhập toàn bộ thôn Cửa Câu Trại với khu dân cư các hộ phía
Đông đường 495B của thôn Duy Dương (trong đó cắt, chuyên 45 hộ, 185 nhân khẩu ở
phía Tây đường 495B của thôn Duy Dương về 3 thôn: Vị Thượng, VỊ Hạ, Đồng Quan).

11. Thành lập thôn Trung Lương với tổng số hộ gia đình là 1.014 hộ, số nhân khẩu
là 3.505 người trên cơ sở nhập toàn bộ thôn Thượng Đồng với thôn Trung Lương, thôn
Mai Động.
Điều 3. Nghị quyết có hiệu lực thi hành kế từ ngày 01 tháng 7 năm 2026.
"""  # noqa: RUF001


def test_parts_of_a_village_and_notes_in_parentheses() -> None:
    base = {"commune_code": "13540", "commune_name": "Bình An", "document": "", "document_url": ""}
    rows, unread = parse_document(BINH_AN, base)
    assert unread == []
    got = [(r.clause, r.action, r.old_type, r.old_name, r.new_name) for r in rows]
    assert got == [
        ("9", "merged", "thôn", "Vị Thượng", "Yên Đỗ"),
        ("9", "merged", "thôn", "VỊ Hạ", "Yên Đỗ"),
        ("9", "merged", "thôn", "Đồng Quan", "Yên Đỗ"),
        ("9", "split_partial", "thôn", "Duy Dương", "Yên Đỗ"),
        ("10", "merged", "thôn", "Cửa Câu Trại", "Duy Minh"),
        ("10", "split_partial", "thôn", "Duy Dương", "Duy Minh"),
        ("11", "merged", "thôn", "Thượng Đồng", "Trung Lương"),
        ("11", "merged", "thôn", "Trung Lương", "Trung Lương"),
        ("11", "merged", "thôn", "Mai Động", "Trung Lương"),
    ]


def test_clusters_of_a_village_and_renames_from_a_number() -> None:
    # Clauses of the 2026 resolutions of Lai Thành (clause 9) and Xuân Giang (clause 1.17),
    # copied from data/interim/parsed.
    found = (
        "Thành lập thôn Sơn Thành trên cơ sở nhập toàn bộ xóm 8 với xóm 10 và cụm dân cư xóm 12 "
        "(22 hộ), cụm dân cư xóm 11 (117 hộ);"
    )
    renamed = "Đổi tên thôn từ thôn 26 thành thôn Liêu Đông 1. (Có phụ lục II kèm theo)"

    def clean(text: str) -> str:
        return NOTE.sub("", COUNTS.sub("", first_sentence(text)))

    match = FOUND.match(clean(found))
    assert match is not None
    assert units(PART.sub("", match.group("old"))) == [("xóm", "8"), ("xóm", "10")]
    assert [unit(m.group("unit")) for m in PART.finditer(match.group("old"))] == [
        ("xóm", "12"),
        ("xóm", "11"),
    ]
    match = RENAME.match(clean(renamed))
    assert match is not None
    assert (unit(match.group("old")), unit(match.group("new"))) == (
        ("thôn", "26"),
        ("thôn", "Liêu Đông 1"),
    )


def test_a_docx_is_read_one_line_per_paragraph(tmp_path: Path) -> None:
    # A made-up document (test data): the clause text is that of LIEN_MINH above.
    body = "".join(
        f'<w:p><w:r><w:t>{part}</w:t></w:r><w:r><w:t xml:space="preserve">{rest}</w:t></w:r></w:p>'
        for part, rest in (("Điều 1. ", "Sắp xếp thôn"), ("13. ", "Giữ nguyên thôn Đại Lại."))
    )
    path = tmp_path / "nghi-quyet.docx"
    with zipfile.ZipFile(path, "w") as docx:
        docx.writestr("word/document.xml", f"<w:document><w:body>{body}</w:body></w:document>")
    text, from_ocr = read_text(path)
    assert text == "Điều 1. Sắp xếp thôn\n13. Giữ nguyên thôn Đại Lại."
    assert not from_ocr


# Clauses of other provinces, copied verbatim from the documents named in each comment (the
# commune portals' files, read in 2026). Each one is read with the general grammar.
GENERAL = [
    (
        # Hải Phòng, xã An Lão, draft plan:
        # https://cdn.haiphong.gov.vn/gov-hpg/6774/tintuc/2026/6/3.-du-thao-de-an-sap-xep-thon-xa-an-lao639169437192653522.pdf
        "Sáp nhập thôn Lai Thượng với thôn Kinh Xuyên để thành lập thôn mới, dự kiến tên gọi là "
        "Thượng Xuyên. Sau sắp xếp, Thôn Thượng Xuyên đảm bảo quy mô số hộ gia đình theo quy định.",
        [
            ("merged", "thôn", "Thượng Xuyên", "thôn", "Lai Thượng"),
            ("merged", "thôn", "Thượng Xuyên", "thôn", "Kinh Xuyên"),
        ],
    ),
    (
        # Hưng Yên, xã Thái Thụy, resolution 14 of the commune People's Council, clause 1.9:
        # https://thaithuy.hungyen.gov.vn/updload_ubt/userfiles/files/NQ%2014%20Ngh%E1%BB%8B%20quy%E1%BA%BFt%20c%E1%BB%A7a%20H%E1%BB%99i%20%C4%91%E1%BB%93ng%20nh%C3%A2n%20d%C3%A2n%20x%C3%A3%20v%E1%BB%81%20s%E1%BA%AFp%20x%E1%BA%BFp%2C%20t%E1%BB%95%20ch%E1%BB%A9c%20%20l%E1%BA%A1i%20th%C3%B4n.pdf
        "Nhập toàn bộ 03 thôn: Thôn Cam Đông, thôn Cam Hòa và thôn Trà Linh, thành 01 thôn mới. "
        "Tên gọi của thôn mới là: Thôn Thụy Châu.",
        [
            ("merged", "thôn", "Thụy Châu", "thôn", "Cam Đông"),
            ("merged", "thôn", "Thụy Châu", "thôn", "Cam Hòa"),
            ("merged", "thôn", "Thụy Châu", "thôn", "Trà Linh"),
        ],
    ),
    (
        # Hải Phòng, phường An Hải, draft plan, clause 1.4:
        # https://cdn.haiphong.gov.vn/gov-hpg/6771/tintuc/2026/6/du-thao-de-an-sx-tdp639159904290708965.docx
        "Sáp nhập nguyên trạng Tổ dân phố Hy Tái vào Tổ dân phố Kiều Trung, lấy tên là Tổ dân phố "
        "Kiều Trung. Sau sắp xếp, Tổ dân phố Kiều Trung đảm bảo quy mô số hộ gia đình theo quy "
        "định.",
        [
            ("merged", "tổ dân phố", "Kiều Trung", "tổ dân phố", "Hy Tái"),
            ("merged", "tổ dân phố", "Kiều Trung", "tổ dân phố", "Kiều Trung"),
        ],
    ),
    (
        # Cần Thơ, phường Long Bình, overall plan, clause 6.1:
        # https://storage-vnportal.vnpt.vn/cto-chinhquyen/5511/%E1%BA%A3nh%201/T%C3%A0i%20li%E1%BB%87u/15.%20UB%20-%20PA%20TONG%20THE%20SAP%20XEP%20AP-%20KV%20(BTVTU%2011.6.2026)%20final%20-%20Copy.pdf
        "Thành lập khu vực 2 trên cơ sở điều chỉnh một phần diện tích tự nhiên và 100 hộ gia đình "
        "của khu vực 1; toàn bộ diện tích tự nhiên và 439 hộ gia đình của khu vực 2; toàn bộ diện "
        "tích tự nhiên và 76 hộ gia đình của khu vực 17 thành khu vực mới có tên gọi là khu vực 2. "
        "a) Kết quả sau sắp xếp: hộ gia đình;",
        [
            ("split_partial", "khu vực", "2", "khu vực", "1"),
            ("merged", "khu vực", "2", "khu vực", "2"),
            ("merged", "khu vực", "2", "khu vực", "17"),
        ],
    ),
    (
        # Quảng Trị, phường Nam Đông Hà, resolution 18, clause 15 (OCR text of a scan):
        # https://namdongha.quangtri.gov.vn/documents/d/ubnd-phuong-nam-dong-ha/2026-hd2631-nq-18.pdf
        "Sáp nhập toàn bộ Khu phố Tân Vĩnh (555 hộ); một phần khu phố Lai Phước (62 hộ) và một "
        "phần Khu phố 1, phường Đông Lễ cũ thành Tổ dân phố mới có tên gọi là Tổ dân phố Tân Vĩnh "
        "(617 hộ). | (Có Phụ lục chỉ tiết kèm theo) _",
        [
            ("merged", "tổ dân phố", "Tân Vĩnh", "khu phố", "Tân Vĩnh"),
            ("split_partial", "tổ dân phố", "Tân Vĩnh", "khu phố", "Lai Phước"),
            ("split_partial", "tổ dân phố", "Tân Vĩnh", "khu phố", "1"),
        ],
    ),
    (
        # Lạng Sơn, phường Tam Thanh, resolution on the blocks (khối), clause 4:
        # https://tamthanh.langson.gov.vn/upload/105841/20260624/NQ_HDND_ve_sap_xep__sap_nhap_khoi_2026_24371.pdf
        "Sáp nhập cụm dân cư gồm 267 hộ gia đình thuộc Khối 2 vào Khối 8 (319 hộ gia đình) thành "
        "Khối 8 (586 hộ gia đình).",
        [
            ("split_partial", "khối", "8", "khối", "2"),
            ("merged", "khối", "8", "khối", "8"),
        ],
    ),
    (
        # Hà Tĩnh, xã Đức Thọ, plan, clause 2.13:
        # https://ductho.hatinh.gov.vn/ductho/Others/48338938-fffd-4443-9d4e-5d2257be7353/11.6nspnhpthnxcTh1.docx
        "Thành lập thôn Đức Lập trên cơ sở nhập 04 thôn gồm: Tân Xuyên, Tân Mỹ, Đồng Hòa và Tân "
        "Tiến.Thôn Đức Lập có diện tích 510,0 ha, quy mô 785 hộ dân, 2.764 nhân khẩu.",
        [
            ("merged", "thôn", "Đức Lập", "thôn", "Tân Xuyên"),
            ("merged", "thôn", "Đức Lập", "thôn", "Tân Mỹ"),
            ("merged", "thôn", "Đức Lập", "thôn", "Đồng Hòa"),
            ("merged", "thôn", "Đức Lập", "thôn", "Tân Tiến"),
        ],
    ),
    (
        # Hải Phòng, phường Thạch Khôi, resolution, clause 2:
        # https://cdn.haiphong.gov.vn/gov-hpg/6853/tintuc/2026/6/_4_-nq-ve-thanh-lap-to-chuc-lai-cac-to-dan-pho.signed639179075009588159.pdf
        "Thành lập tổ dân phố Phú Tảo trên cơ sở sắp xếp, tổ chức lại phần lớn diện tích tự nhiên; "
        "1.030 hộ gia đình, 3.706 nhân khẩu Tổ dân phố Phú Tảo; một phần diện tích tự nhiên; 18 hộ "
        "gia đình, 90 nhân khẩu Tổ dân phố Số 1 và một phần diện tích tự nhiên; 100 hộ gia đình, "
        "400 nhân khẩu Tổ dân phố Số 2. Tổ dân phố Phú Tảo có diện tích tự nhiên 117,10 ha;",
        [
            ("split_partial", "tổ dân phố", "Phú Tảo", "tổ dân phố", "Phú Tảo"),
            ("split_partial", "tổ dân phố", "Phú Tảo", "tổ dân phố", "Số 1"),
            ("split_partial", "tổ dân phố", "Phú Tảo", "tổ dân phố", "Số 2"),
        ],
    ),
    (
        # Gia Lai, xã Chư Sê, resolution 24, clause 20:
        # https://chuse.gialai.gov.vn/upload/105875/20260823/24_NQ_SAP_SEP_THON_LANG_4c7f6.pdf
        "Giữ nguyên trạng 10 thôn, làng gồm: Thôn 12, làng Hăng Ring, thôn Kê, thôn Bầu Zút, thôn "
        "Hồ Nước, thôn Tốt Biớch, làng Queng Mép, thôn Đoàn Kết, làng Pan và làng Tok Roh.",
        [
            ("unchanged", t, n, t, n)
            for t, n in [
                ("thôn", "12"),
                ("làng", "Hăng Ring"),
                ("thôn", "Kê"),
                ("thôn", "Bầu Zút"),
                ("thôn", "Hồ Nước"),
                ("thôn", "Tốt Biớch"),
                ("làng", "Queng Mép"),
                ("thôn", "Đoàn Kết"),
                ("làng", "Pan"),
                ("làng", "Tok Roh"),
            ]
        ],
    ),
    (
        # Cao Bằng, xã Vinh Quý, resolution, clause 12:
        # https://storage-vnportal.vnpt.vn/cbg-ubnd/5357/%E1%BA%A2NH%20TIN%20T%E1%BB%A8C/Ngh%E1%BB%8B%20quy%E1%BA%BFt%20s%E1%BA%AFp%20x%E1%BA%BFp%20c%C3%A1c%20x%C3%B3m%20tr%C3%AAn%20%C4%91%E1%BB%8Ba%20b%C3%A0n%20x%C3%A3%20Vinh%20Qu%C3%BD%20(%C4%91%C3%A3%20BS)%20(1).pdf
        "Đổi tên từ xóm Khọn Quang thành thôn Lũng Quang.",
        [("renamed", "thôn", "Lũng Quang", "xóm", "Khọn Quang")],
    ),
    (
        # Hưng Yên, xã Thái Thụy, draft plan, clause 12 (OCR text of a scan); the name is in a
        # sub-point:
        # https://thaithuy.hungyen.gov.vn/updload_ubt/userfiles/files/D%E1%BB%B1%20th%E1%BA%A3o%20%C4%90%E1%BB%81%20%C3%A1n%20s%E1%BA%AFp%20x%E1%BA%BFp%2C%20t%E1%BB%95%20ch%E1%BB%A9c%20l%E1%BA%A1i%20th%C3%B4n%20tr%C3%AAn%20%C4%91%E1%BB%8Ba%20b%C3%A0n%20x%C3%A3%20Th%C3%A1i%20Th%E1%BB%A5y%20n%C4%83m%202026.pdf
        "Nhập toàn bộ thôn Hạ Tập và thôn An Ninh thành thôn mới a, Về đặc điểm tình hình quy mô "
        "thôn sau sắp xếp: - Tên gọi của thôn sau khi sáp nhập là: Thôn An Tập. Bắc Thụy Anh;",
        [
            ("merged", "thôn", "An Tập", "thôn", "Hạ Tập"),
            ("merged", "thôn", "An Tập", "thôn", "An Ninh"),
        ],
    ),
    (
        # Ninh Bình, xã Giao Minh, resolution, clause 15 (OCR text of a scan):
        # https://storage-vnportal.vnpt.vn/ndh-ubnd/5205/Nhung/nghị quyết sx xóm 2026.pdf
        "Thành lập thôn Phú Hương trên cơ sở giữ nguyên xóm 7. Sau khi sắp xếp, tô chức lại các "
        "xóm, trên địa bàn xã Giao Minh có 15 thôn.",
        [("renamed", "thôn", "Phú Hương", "xóm", "7")],
    ),
    (
        # Ninh Bình, xã Giao Minh, draft plan, clause 3 (OCR text of a scan):
        # https://storage-vnportal.vnpt.vn/ndh-ubnd/5205/anh/kyhop/04.06.%20%20D%E1%BB%B1%20th%E1%BA%A3o%20%C4%90%E1%BB%81%20%C3%A1n%20s%E1%BA%AFp%20x%E1%BA%BFp-%20t%E1%BB%95%20ch%E1%BB%A9c%20l%E1%BA%A1i%20th%C3%B4n%20(x%C3%B3m)%20tr%C3%AAn%20%C4%91%E1%BB%8Ba%20b%C3%A0n%20x%C3%A3%20Giao%20Minh.pdf
        "Giữ nguyên xóm 1 (gồm 460 hộ và 1.732 nhân khẩu), nhưng đổi tên xóm thành thôn theo "
        "quy định Tên gọi mới: thôn Lục Thuỷ. đoàn thể, cán bộ trực tiếp tham gia hoạt động ở thôn "
        "sau sắp xếp: 08 người",
        [("renamed", "thôn", "Lục Thuỷ", "xóm", "1")],
    ),
    (
        # Hà Nội, phường Ô Chợ Dừa, plan, clause 1.3 and its first list line:
        # https://sqhx-hanoi.mediacdn.vn/91579363132710912/2026/6/18/1762026-phuong-an-sap-xep-tdp-ban-tiep-thu-y-kien-ban-chuan-1781777087382891438424.docx
        "Sáp nhập phần còn lại tổ 3 (237 hộ), toàn bộ tổ 7 (475 hộ) và toàn bộ tổ 8 (593 hộ) "
        "- Tên gọi Tổ dân phố mới sau sắp xếp: Tổ dân phố số 3 với 1305 hộ dân",
        [
            ("split_partial", "tổ dân phố", "số 3", "tổ", "3"),
            ("merged", "tổ dân phố", "số 3", "tổ", "7"),
            ("merged", "tổ dân phố", "số 3", "tổ", "8"),
        ],
    ),
    (
        # Hải Phòng, xã Đường An, resolution, Điều 1, khoản 1: "gồm 236 hộ" and "thôn mới là":
        # https://cdn.haiphong.gov.vn/gov-hpg/6760/tintuc/2026/6/nq-hdnd-xa-ve-sap-xep-thon-29.6.signed639183445112435359.pdf
        "Sắp xếp thôn Tuyển Cử gồm 236 hộ, 850 nhân khẩu và Trạch Xá gồm 290 hộ, 1034 nhân khẩu, "
        "thành lập thôn mới là thôn Tân Hồng có 526 hộ, 1.884 nhân khẩu, diện tích 187,28 ha;",
        [
            ("merged", "thôn", "Tân Hồng", "thôn", "Tuyển Cử"),
            ("merged", "thôn", "Tân Hồng", "thôn", "Trạch Xá"),
        ],
    ),
    (
        # Hải Phòng, xã Phú Thái, resolution, Điều 1, khoản 1: "Tổ chức lại":
        # https://cdn.haiphong.gov.vn/gov-hpg/6847/tintuc/2026/6/16.-nghi-quyet-sap-xep-lai-thon.signed639183548178680096.pdf
        "Tổ chức lại thôn Cống Khê, thôn Vân Dương và thôn Phương Tân để thành lập thôn Kim Khê. "
        "Sau sắp xếp, thôn Kim Khê có diện tích 313 ha, tổng số 1.206 hộ dân với 3.907 nhân khẩu.",
        [
            ("merged", "thôn", "Kim Khê", "thôn", "Cống Khê"),
            ("merged", "thôn", "Kim Khê", "thôn", "Vân Dương"),
            ("merged", "thôn", "Kim Khê", "thôn", "Phương Tân"),
        ],
    ),
    (
        # Hải Phòng, xã Bình Giang, resolution, Điều 1, khoản 1.1: "Sắp xếp, tổ chức lại":
        # https://cdn.haiphong.gov.vn/gov-hpg/6783/tintuc/2026/10/nq-hdnd-xa-sap-sep-sap-nhap-thon.-chuan.signed639287799645046351.pdf
        "Sắp xếp, tổ chức lại thôn An Dật có diện tích tự nhiên 53,3 ha; 224 hộ gia đình, 762 nhân "
        "khẩu và thôn Phú Bùi có diện tích tự nhiên 97,8 ha; 285 hộ gia đình, 939 nhân khẩu thành "
        "thôn An Phú có diện tích tự nhiên 151,1 ha; 509 hộ gia đình, 1.701 nhân khẩu. Thôn An Phú "
        "có vị trí địa lý, ranh giới như sau: phía Đông giáp Lôi Trì;",
        [
            ("merged", "thôn", "An Phú", "thôn", "An Dật"),
            ("merged", "thôn", "An Phú", "thôn", "Phú Bùi"),
        ],
    ),
    (
        # Hải Phòng, xã Kiến Minh, resolution, Điều 1, khoản 1: the clause is headed by the new
        # village, and the next line starts "Gồm":
        # https://cdn.haiphong.gov.vn/gov-hpg/6818/tintuc/2026/9/nghi-quyet-ve-sap-xep-to-chuc-lai-cac-thon-_oke__-ban-sua.signed639247144317564500.pdf
        "Thôn Lạng Côn Gồm toàn bộ diện tích tự nhiên, số hộ gia đình của thôn Lạng Côn Hà và "
        "thôn Lạng Côn Hải. Sau khi sắp xếp thôn Lạng Côn có diện tích 138 ha, 840 hộ gia đình.",
        [
            ("merged", "thôn", "Lạng Côn", "thôn", "Lạng Côn Hà"),
            ("merged", "thôn", "Lạng Côn", "thôn", "Lạng Côn Hải"),
        ],
    ),
    (
        # Hải Phòng, xã Tiên Minh, resolution 08, Điều 1, khoản 14 (OCR text of a scan, "để" read
        # as "đề"):
        # https://cdn.haiphong.gov.vn/gov-hpg/6862/tintuc/2026/11/nghi-quyet-so-08_0001639308695339753910.pdf
        "Sắp xếp, tổ chức lại thôn 6 và thôn 7 đề thành lập thôn mới có tên gọi là thôn Lộc Trù.",
        [
            ("merged", "thôn", "Lộc Trù", "thôn", "6"),
            ("merged", "thôn", "Lộc Trù", "thôn", "7"),
        ],
    ),
    (
        # Cần Thơ, xã Thạnh Hòa, resolution 21, Điều 1, khoản 1, point (1): "cùng":
        # https://storage-vnportal.vnpt.vn/cto-chinhquyen/5238/NQ%20HĐND/2026/21.%20NQ%20sap%20xep-%20to%20chuc%20lai%20cac%20ap%20tren%20dia%20ban%20xa.pdf
        "Thành lập ấp Trường Khánh trên cơ sở sáp nhập toàn bộ diện tích tự nhiên và 631 hộ gia "
        "đình của ấp Trường Khánh 1 cùng toàn bộ diện tích tự nhiên và 394 hộ gia đình của ấp "
        "Trường Khánh 2. Sau thành lập, ấp Trường Khánh có diện tích tự nhiên là 333,73 ha và "
        "1.025 hộ gia đình.",
        [
            ("merged", "ấp", "Trường Khánh", "ấp", "Trường Khánh 1"),
            ("merged", "ấp", "Trường Khánh", "ấp", "Trường Khánh 2"),
        ],
    ),
    (
        # Thái Nguyên, xã Bạch Thông, resolution, Điều 1, khoản 5: households of a village are a
        # part of it:
        # https://storage-vnportal.vnpt.vn/gov-tnn/10087/FileQuanTriTinTuc/document%20(3)-947110.pdf
        "Sắp xếp toàn bộ thôn Nà Coọng và 77 hộ gia đình của thôn Tổng Ngay để thành lập 01 thôn "
        "mới với tên gọi thôn Dương Phong.",
        [
            ("merged", "thôn", "Dương Phong", "thôn", "Nà Coọng"),
            ("split_partial", "thôn", "Dương Phong", "thôn", "Tổng Ngay"),
        ],
    ),
    (
        # Lạng Sơn, xã Bình Gia, resolution 20, Điều 1, khoản 8: "nhập vào":
        # https://binhgia.langson.gov.vn/upload/105420/20261025/20_Nghi_quyet_sap_xep_thon_xa_Binh_Gia_nam_2026_22da8.pdf
        "Sắp xếp 11 hộ thôn Nà Cốc, 03 hộ thôn Thuần Như 2 nhập vào thôn Thẳm Sáng (136 hộ) thành "
        "thôn mới đặt tên là thôn Thẳm Sáng (150 hộ).",
        [
            ("split_partial", "thôn", "Thẳm Sáng", "thôn", "Nà Cốc"),
            ("split_partial", "thôn", "Thẳm Sáng", "thôn", "Thuần Như 2"),
            ("merged", "thôn", "Thẳm Sáng", "thôn", "Thẳm Sáng"),
        ],
    ),
    (
        # Thanh Hóa, xã Ngọc Liên, resolution 254, Điều 1, khoản 3 (up to the name): the name
        # follows "Sau sáp nhập ...":
        # https://storage-vnportal.vnpt.vn/gov-tha/7457/FileVanBanChiDao/254.%20Nghị%20quyết%20sắp%20xếp%20thôn-%20làng%20thuộc%20xã%20Ngọc%20Liên639183256717508116.pdf
        "Sáp nhập Thôn 9 và Thôn 10 Sau sáp nhập có 431 hộ dân, diện tích 368,62 ha. Lấy tên "
        "thôn mới là Thôn Phúc Thuận;",
        [
            ("merged", "thôn", "Phúc Thuận", "thôn", "9"),
            ("merged", "thôn", "Phúc Thuận", "thôn", "10"),
        ],
    ),
    (
        # Thái Nguyên, xã Côn Minh, resolution, Điều 1, khoản 4: headed by the new village:
        # https://storage-vnportal.vnpt.vn/gov-tnn/10089/FileQuanTriTinTuc/23c.%20NQ%20HĐND%20xã%20thông%20qua%20Đề%20án%20sáp%20nhập%20thôn%20năm%202026%20-%20Bản%20chuẩn.signed%20(5).pdf
        "Thôn Chè Cọ: Sáp nhập thôn Chè Cọ và thôn Lùng Pảng thành thôn Chè Cọ. Sau sắp xếp thôn "
        "Chè Cọ có 173 hộ gia đình, 736 nhân khẩu.",
        [
            ("merged", "thôn", "Chè Cọ", "thôn", "Chè Cọ"),
            ("merged", "thôn", "Chè Cọ", "thôn", "Lùng Pảng"),
        ],
    ),
    (
        # Hải Phòng, xã Vĩnh Bảo, resolution 15, Điều 1, point (12): "một phần ... của các thôn"
        # covers every village of the list:
        # https://cdn.haiphong.gov.vn/gov-hpg/6874/tintuc/2026/6/-23-6-nq15-nghi-quyet-sap-xep-to-chuc-lai-thon.signed-1-639179988313308003.pdf
        "Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của thôn Tân Hòa với một phần diện "
        "tích tự nhiên, quy mô dân số của các thôn: Ái Quốc, Quang Trung để thành lập thôn mới "
        "có tên gọi là thôn Tân Hòa;",
        [
            ("merged", "thôn", "Tân Hòa", "thôn", "Tân Hòa"),
            ("split_partial", "thôn", "Tân Hòa", "thôn", "Ái Quốc"),
            ("split_partial", "thôn", "Tân Hòa", "thôn", "Quang Trung"),
        ],
    ),
    (
        # Hải Phòng, xã Trần Phú, resolution 20 (OCR text), Điều 1, khoản 5: "Đê" in a name is
        # not the OCR misreading of "để":
        # https://cdn.haiphong.gov.vn/gov-hpg/6866/tintuc/2026/6/nq-20-sap-xep-to-chuc-lai-cac-thon-tren-dia-ban-xa-tran-phu.signed639184287493162439.pdf
        "Sắp xếp thôn Thuy Trà và thôn Mạn Đê thành thôn mới có tên gọi là thôn Mạn Trà; số hộ "
        "gia đình: 1.443 hộ; số nhân khâu: 5.022 người; diện tích tự nhiên là 293,82 ha.",
        [
            ("merged", "thôn", "Mạn Trà", "thôn", "Thuy Trà"),
            ("merged", "thôn", "Mạn Trà", "thôn", "Mạn Đê"),
        ],
    ),
    (
        # Ninh Bình, phường Hồng Quang, resolution (OCR text), Điều 1, khoản 6: OCR reads "Lạc"
        # as "lạc":
        # https://s3-cdn.ninhbinh.gov.vn/nbportalcdn/tenant-hongquang1/hoi-dong-1/9240-nghi-quyet-sap-xep-tdp-1782299939-843311.pdf
        "Thành lập tổ dân phố Hồng Tiến trên cơ sở nhập toàn bộ tổ dân phố Dứa Thự với tổ dân "
        "phố lạc Tiền và tổ dân phó Hậu Phú.",
        [
            ("merged", "tổ dân phố", "Hồng Tiến", "tổ dân phố", "Dứa Thự"),
            ("merged", "tổ dân phố", "Hồng Tiến", "tổ dân phố", "lạc Tiền"),
            ("merged", "tổ dân phố", "Hồng Tiến", "tổ dân phố", "Hậu Phú"),
        ],
    ),
    (
        # Cần Thơ, xã Nhơn Ái, resolution 8 (OCR text), Điều 1, khoản 6: a reference to the
        # clauses before, and "Thành" in a name is not the verb:
        # https://storage-vnportal.vnpt.vn/cto-chinhquyen/5049/H%C4%90ND/8.%20Ngh%E1%BB%8B%20quy%E1%BA%BFt%20th%C3%B4ng%20qua%20%C4%91%E1%BB%81%20%C3%A1n%20s%E1%BA%AFp%20x%E1%BA%BFp%20%E1%BA%A5p.pdf
        "Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của ấp Nhơn Thuận, ấp Tân Thuận và "
        "một phần diện tích tự nhiên, quy mô dân số của ấp Nhơn Phú 1, một phần diện tích tự "
        "nhiên, quy mô dân số của ấp Nhơn Thành sau khi sắp xếp theo quy định thành lập ấp mới "
        "có tên gọi là ấp Nhơn Thuận.",
        [
            ("merged", "ấp", "Nhơn Thuận", "ấp", "Nhơn Thuận"),
            ("merged", "ấp", "Nhơn Thuận", "ấp", "Tân Thuận"),
            ("split_partial", "ấp", "Nhơn Thuận", "ấp", "Nhơn Phú 1"),
            ("split_partial", "ấp", "Nhơn Thuận", "ấp", "Nhơn Thành"),
        ],
    ),
    (
        # Hà Tĩnh, xã Lộc Hà, resolution 12 (OCR text, "§" for the number), Điều 1, khoản 9:
        # https://locha.hatinh.gov.vn/locha/Others/0de29d77-b173-4646-8716-10e85f5c5421/12NQstnhpthn.pdf
        "Sắp xếp nguyên trạng thôn Bình Nguyên, thôn Chân Thành và phần còn lại của thôn Quyết "
        "Thắng sau khi sắp xếp theo quy định tại khoản § Điều này thành thôn mới có tên gọi là "
        "thôn An Lộc.",
        [
            ("merged", "thôn", "An Lộc", "thôn", "Bình Nguyên"),
            ("merged", "thôn", "An Lộc", "thôn", "Chân Thành"),
            ("split_partial", "thôn", "An Lộc", "thôn", "Quyết Thắng"),
        ],
    ),
    (
        # Cao Bằng, xã Vinh Quý, resolution, Điều 1, khoản 5: "29 hộ chòm xóm Lũng Mò (xóm Mò
        # Nhàn)" is a part of xóm Mò Nhàn; xóm Túng Kít stays whole:
        # https://storage-vnportal.vnpt.vn/cbg-ubnd/5357/%E1%BA%A2NH%20TIN%20T%E1%BB%A8C/Ngh%E1%BB%8B%20quy%E1%BA%BFt%20s%E1%BA%AFp%20x%E1%BA%BFp%20c%C3%A1c%20x%C3%B3m%20tr%C3%AAn%20%C4%91%E1%BB%8Ba%20b%C3%A0n%20x%C3%A3%20Vinh%20Qu%C3%BD%20(%C4%91%C3%A3%20BS)%20(1).pdf
        "Sắp xếp toàn bộ hộ gia đình, nhân khẩu thuộc xóm Túng Kít và 29 hộ chòm xóm Lũng Mò "
        "(xóm Mò Nhàn) thành thôn mới có tên gọi là thôn Kim Loan.",
        [
            ("merged", "thôn", "Kim Loan", "xóm", "Túng Kít"),
            ("split_partial", "thôn", "Kim Loan", "xóm", "Mò Nhàn"),
        ],
    ),
    (
        # Cao Bằng, xã Thạch An, resolution 16, Điều 1, khoản 1: "thuộc" after "toàn bộ":
        # https://storage-vnportal.vnpt.vn/cbg-ubnd/5233/thongbao/16-Nghi%20quyet%20sap%20xep%20thon%20tren%20dia%20ban%20xa%20Thach%20An.pdf
        "Sắp xếp toàn bộ hộ gia đình, nhân khẩu thuộc thôn Lũng Xỏm, thôn Lũng Mằn, thôn Phạc "
        "Sliến thành thôn mới có tên gọi là thôn Phạc Sliến.",
        [
            ("merged", "thôn", "Phạc Sliến", "thôn", n)
            for n in ("Lũng Xỏm", "Lũng Mằn", "Phạc Sliến")
        ],
    ),
    (
        # Lạng Sơn, xã Vạn Linh, resolution, Điều 1, khoản 11: "thon" without the accent:
        # https://vanlinh.langson.gov.vn/upload/105837/20260625/T6__Nghi_quyet_ve_sap_xep_thon_tren_dia_ban_xa_Van_Linh_nam_2026_trinh_KH__1_7f405.pdf
        "Giữ nguyên trạng không sắp xếp đối với 05 thôn gồm: thôn Mỏ Rọ, thôn Xa Đán, thôn Đông "
        "Thành, thon Giáp Thượng và thôn Thần Lãng. Sau khi thực hiện sắp xếp, tổ chức lại thôn, "
        "xã Vạn Linh có tổng số 15 thôn.",
        [
            ("unchanged", "thôn", n, "thôn", n)
            for n in ("Mỏ Rọ", "Xa Đán", "Đông Thành", "Giáp Thượng", "Thần Lãng")
        ],
    ),
]


@pytest.mark.parametrize(("clause", "expected"), GENERAL)
def test_general_grammar(clause: str, expected: list[tuple[str, ...]]) -> None:
    assert read_general(general_sentence(clause)) == expected


def test_a_clause_without_names_gives_no_row() -> None:
    # Thái Nguyên, xã Phượng Tiến, plan, clause 2.2: no village is named.
    # https://storage-vnportal.vnpt.vn/gov-tnn/10256/FileVanBanChiDao/25.6.%20%C4%90%E1%BB%81%20%C3%A1n%20s%E1%BA%AFp%20x%E1%BA%BFp%20t%E1%BB%95%20ch%E1%BB%A9c%20l%E1%BA%A1i%20c%C3%A1c%20x%C3%B3m%20(BH).signed.signed.signed.signed.signed.pdf
    clause = "Giữ nguyên 02 xóm do đã đạt tiêu chuẩn."
    assert read_general(general_sentence(clause)) is None
    rows, unread = parse_document(f"2.2. {clause}\n", BASE)
    assert rows == [] and unread == ["2.2. " + clause]


def test_a_village_named_with_its_former_commune_keeps_the_commune() -> None:
    # Quảng Trị, phường Nam Đông Hà, resolution (OCR text), Điều 1, khoản 9: "Khu phố 1" of two
    # former wards. https://namdongha.quangtri.gov.vn/documents/d/ubnd-phuong-nam-dong-ha/2026-hd2631-nq-18.pdf
    clause = (
        "Sáp nhập một phần Khu phố 1, phường Đông Lễ cũ (01 hộ); một phần Khu phố 1, phường "
        "Đông Lương cũ (549 hộ); một phần Khu phố Đại Áng (27 hộ); một phần Khu phố 2, phường "
        "Đông Lương cũ (264 hộ) và một phần Khu phố 3, phường Đông Lương cũ (258 hộ) thành Tổ "
        "dân phố mới có tên gọi là Tổ dân phố 10 (1.099 hộ)."
    )
    rows, unread = parse_document(f"9. {clause}\n", BASE)
    assert unread == []
    assert [(r.action, r.old_name, r.old_commune, r.new_name) for r in rows] == [
        ("split_partial", "1", "Đông Lễ", "10"),
        ("split_partial", "1", "Đông Lương", "10"),
        ("split_partial", "Đại Áng", "", "10"),
        ("split_partial", "2", "Đông Lương", "10"),
        ("split_partial", "3", "Đông Lương", "10"),
    ]


def test_a_former_commune_of_a_list_is_not_read() -> None:
    # An Giang, phường Rạch Giá, resolution 19 (OCR text), Điều 1, khoản 1, first dash: which
    # villages "(Vĩnh Lợi cũ)" is of is not certain:
    # https://rachgia.angiang.gov.vn/sites/default/files/2026/07/filedinhkembaiviet/nghi-quyet-19-hdnd-phuong-ve-viec-sap-xep.pdf
    clause = "Sắp xếp toàn bộ khu phố 1 và khu phố 3 (VJ Lợi cð), thành khu phế Vĩnh Lợi Ì;"
    rows, unread = parse_document(f"1. {clause}\n", BASE, "resolution")
    assert rows == [] and unread == ["1. " + clause]


def test_a_name_line_under_the_clause_is_joined_to_it() -> None:
    # Hà Nội, phường Ô Chợ Dừa (as above): the name of the new group is on a list line.
    text = (
        "1.3. Sáp nhập phần còn lại tổ 3 (237 hộ), toàn bộ tổ 7 (475 hộ) và toàn bộ            "
        "tổ 8 (593 hộ)\n"
        "- Tên gọi Tổ dân phố mới sau sắp xếp: Tổ dân phố số 3 với 1305 hộ dân\n"
        "- Ranh giới Tổ dân phố số 3 sau sắp xếp:\n"
        "+ Phía Bắc giáp phố Cát Linh\n"
    )
    rows, unread = parse_document(text, BASE)
    assert unread == []
    assert [(r.old_name, r.new_name) for r in rows] == [("3", "số 3"), ("7", "số 3"), ("8", "số 3")]


def test_list_lines_and_points_are_clauses_of_their_own() -> None:
    # Hải Phòng, phường Nam Triệu, resolution 24, Điều 1, the first and the last two list lines:
    # https://cdn.haiphong.gov.vn/gov-hpg/6835/tintuc/2026/7/24.-nghi-quyet-sap-nhap-tdp.signed639185218381861189.pdf
    nam_trieu = (
        "Điều 1. Sắp xếp, tổ chức lại 23 tổ dân phố trên địa bàn phường Nam Triệu\n"
        "thành 12 tổ dân phố, cụ thể:\n"
        "2\n"
        "- Sáp nhập Tổ dân phố 1 và Tổ dân phố 2 để thành lập Tổ dân phố mới, tên\n"
        "gọi Tổ dân phố Do Lễ.\n"
        "- Sáp nhập Tổ dân phố Tân Lập và một phần Tổ dân phố Bảo Kiếm để\n"
        "thành lập Tổ dân phố mới, tên gọi Tổ dân phố Bảo Kiếm.\n"
        "- Sáp nhập một phần diện tích của tổ dân phố Bảo Kiếm và toàn bộ diện\n"
        "tích của tổ dân phố Đường Hương để thành lập tổ dân phố mới, tên gọi Tổ dân\n"
        "phố Đường Hương.\n"
    )
    rows, unread = parse_document(nam_trieu, BASE, "resolution")
    assert unread == []
    assert [(r.clause, r.action, r.old_name, r.new_name) for r in rows] == [
        ("gạch đầu dòng 1", "merged", "1", "Do Lễ"),
        ("gạch đầu dòng 1", "merged", "2", "Do Lễ"),
        ("gạch đầu dòng 2", "merged", "Tân Lập", "Bảo Kiếm"),
        ("gạch đầu dòng 2", "split_partial", "Bảo Kiếm", "Bảo Kiếm"),
        ("gạch đầu dòng 3", "split_partial", "Bảo Kiếm", "Đường Hương"),
        ("gạch đầu dòng 3", "merged", "Đường Hương", "Đường Hương"),
    ]
    assert rows[0].source_text.startswith("- Sáp nhập Tổ dân phố 1 và")
    # Cần Thơ, xã Đại Hải, resolution, Điều 1: a list line that changes no village is not read.
    # https://storage-vnportal.vnpt.vn/cto-chinhquyen/5118/văn%20ban/Nghị%20quyết%20sap%20xep%20ap%20thuoc%20xa%20Dai%20Hai.signed.signed.pdf
    dai_hai = (
        "Điều 1. Sắp xếp, tổ chức lại 02 ấp trên địa bàn xã Đại Hải để thành lập 01\n"
        "ấp mới, cụ thể như sau:\n"
        "- Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của ấp Trung Hải và ấp\n"
        "Đông Hải thành ấp mới, có tên gọi là ấp Đông Hải.\n"
        "- Nơi đặt trụ sở làm việc: Tại Nhà sinh hoạt cộng đồng ấp Đông Hải (Điểm\n"
        "Trường Mẫu giáo Đại Hải ấp Đông Hải).\n"
    )
    rows, unread = parse_document(dai_hai, BASE, "resolution")
    assert unread == []
    assert [(r.old_name, r.new_name) for r in rows] == [
        ("Trung Hải", "Đông Hải"),
        ("Đông Hải", "Đông Hải"),
    ]
    # Cần Thơ, xã Thạnh Hòa (as above): a point "(1)" under clause 1.
    thanh_hoa = (
        "Điều 1. Sắp xếp, tổ chức lại ấp trên địa bàn xã Thạnh Hòa, thành phố Cần\n"
        "Thơ, cụ thể như sau:\n"
        "1. Các ấp thực hiện sắp xếp, tổ chức lại\n"
        "(1) Thành lập ấp Trường Khánh trên cơ sở sáp nhập toàn bộ diện tích tự\n"
        "nhiên và 631 hộ gia đình của ấp Trường Khánh 1 cùng toàn bộ diện tích tự nhiên\n"
        "và 394 hộ gia đình của ấp Trường Khánh 2. Sau thành lập, ấp Trường Khánh có\n"
        "diện tích tự nhiên là 333,73 ha và 1.025 hộ gia đình.\n"
    )
    rows, unread = parse_document(thanh_hoa, BASE, "resolution")
    assert unread == []
    assert {r.clause for r in rows} == {"1 (1)"}
    assert [r.old_name for r in rows] == ["Trường Khánh 1", "Trường Khánh 2"]


def test_lettered_points_are_clauses_of_their_own() -> None:
    # Hưng Yên, xã Nguyễn Trãi, resolution, Điều 1, khoản 1, points a and n:
    # https://nguyentrai.hungyen.gov.vn/updload_ubt/userfiles/files/N%C4%83m%202026/Th%C3%A1ng%206/NQ%20sap%20xep%20thon%281%29.pdf
    text = (
        "Điều 1. Sắp xếp, tổ chức lại các thôn trên địa bàn xã Nguyễn Trãi\n"
        "1. Hội đồng nhân dân xã thống nhất sắp xếp, tổ chức lại 30 thôn, ấp hiện có\n"
        "thành 13 thôn mới trên địa bàn xã Nguyễn Trãi trên cơ sở đề nghị của UBND xã\n"
        "tại Tờ trình số 76/TTr-UBND ngày 28/6/2026 như sau:\n"
        "a) Sắp xếp ấp Tân Dân, thôn Văn Trạch, thôn Anh Nhuệ thành thôn Anh Nhuệ\n"
        "- Tên gọi của thôn sau khi sắp xếp là: thôn Anh Nhuệ\n"
        "2\n"
        "- Quy mô dân số của thôn sau khi sắp xếp gồm: 925 hộ gia đình với 3.129\n"
        "nhân khẩu, trong đó: 121 đảng viên.\n"
        "n) Giữ nguyên hiện trạng thôn Mão Xuyên\n"
        "- Tên gọi của thôn là: thôn Mão Xuyên\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.clause, r.action, r.old_type, r.old_name, r.new_name) for r in rows] == [
        ("1, điểm a", "merged", "ấp", "Tân Dân", "Anh Nhuệ"),
        ("1, điểm a", "merged", "thôn", "Văn Trạch", "Anh Nhuệ"),
        ("1, điểm a", "merged", "thôn", "Anh Nhuệ", "Anh Nhuệ"),
        ("1, điểm n", "unchanged", "thôn", "Mão Xuyên", "Mão Xuyên"),
    ]


def test_appendix_tables() -> None:
    # Hải Phòng, phường Lưu Kiếm, resolution, Phụ lục, rows 1, 2 and 5 (cells as extracted, with
    # the columns of area and households left out):
    # https://cdn.haiphong.gov.vn/gov-hpg/6828/tintuc/2026/6/nq-hdnd-ve-viec-sap-xep-to-chuc-lai-cac-to-dan-pho-tren-dia-ban-phuong.signed639183179007480981.pdf
    luu_kiem = [
        [
            ["STT", "Nội dung sắp xếp, tổ chức lại tổ dân phố", "Sau khi sắp xếp, tổ chức lại"],
            ["", "", "Tên tổ dân phố mới"],
            ["1", "Sáp nhập tổ dân phố 1 với tổ dân phố 2", "Thiên Đông"],
            [
                "2",
                "Sáp nhập tổ dân phố 3 với tổ dân phố 4 và một phần Tổ dân phố Chu Vườn",
                "Đông Sơn",
            ],
        ],
        [  # the next page, without a header row
            [
                "5",
                "Sáp nhập tổ dân phố Đình Vàn, tổ dân phố Trại Trên - Đồng Phản với tổ dân phố "
                "Trại Dưới - Xóm Ngói",
                "Kênh Giang",
            ]
        ],
    ]
    rows, unread = parse_villages.parse_tables(luu_kiem, "", BASE)
    assert unread == []
    assert {(r.clause, r.new_type, r.new_name) for r in rows if r.clause.endswith("1")} == {
        ("phụ lục, số thứ tự 1", "tổ dân phố", "Thiên Đông")
    }
    assert [(r.action, r.old_name) for r in rows] == [
        ("merged", "1"),
        ("merged", "2"),
        ("merged", "3"),
        ("merged", "4"),
        ("split_partial", "Chu Vườn"),
        ("merged", "Đình Vàn"),
        ("merged", "Trại Trên - Đồng Phản"),
        ("merged", "Trại Dưới - Xóm Ngói"),
    ]
    # Hà Nội, xã Ứng Thiên, resolution, Phụ lục, rows 6 and 7 (the new village first):
    # https://sqhx-hanoi.mediacdn.vn/91579363132710912/2026/6/26/document-3-1782473778120970168990.pdf
    ung_thien = [
        [
            ["STT", "Tên thôn sau sắp xếp", "Cơ sở hình thành", "Loại hình"],
            [
                "6",
                "Thôn Liên Bạt",
                "Thành lập trên cơ sở sáp nhập toàn bộ thôn Bặt Ngõ, thôn Bặt Chùa và thôn Bặt "
                "Trung",
                "Thôn",
            ],
            [
                "7",
                "Thôn Song Vũ",
                "Thành lập trên cơ sở sáp nhập toàn bộ thôn Vũ Ngoại vào thôn Vũ Nội",
                "Thôn",
            ],
        ]
    ]
    rows, unread = parse_villages.parse_tables(ung_thien, "", BASE)
    assert unread == []
    assert [(r.old_name, r.new_name) for r in rows] == [
        ("Bặt Ngõ", "Liên Bạt"),
        ("Bặt Chùa", "Liên Bạt"),
        ("Bặt Trung", "Liên Bạt"),
        ("Vũ Ngoại", "Song Vũ"),
        ("Vũ Nội", "Song Vũ"),
    ]
    # A row whose grammar gives another village than its own column is not read (test data).
    other = [[["STT", "Nội dung", "Tên thôn mới"], ["1", "Sáp nhập thôn A thành thôn B", "C"]]]
    assert parse_villages.parse_tables(other, "", BASE)[0] == []


def test_an_appendix_of_list_lines() -> None:
    # Lâm Đồng, phường Phước Hội, resolution, Điều 1 and the first list line of the Phụ lục:
    # https://storage-vnportal.vnpt.vn/btn-ubnd/6653/quantritintuc20266/2026%20Nghị%20quyết%20cua%20HDND%20phuong%20ve%20sap%20xep%20khu%20pho.pdf
    text = (
        "QUYẾT NGHỊ:\n"
        "Điều 1. Sắp xếp 24 khu phố trên địa bàn phường Phước Hội để thành lập mới\n"
        "12 tổ dân phố trên địa bàn phường Phước Hội (có danh sách cụ thể kèm theo).\n"
        "Điều 2. Giao Ủy ban nhân dân phường triển khai thực hiện Nghị quyết này.\n"
        "Phụ lục\n"
        "DANH SÁCH TỔ DÂN PHỐ SAU SẮP XẾP\n"
        "- Thành lập Tổ dân phố 1 (774 hộ gia đình, 3.715 nhân khẩu) trên cơ sở sắp\n"
        "xếp Khu phố 1 (358 hộ gia đình, 1.776 nhân khẩu) và Khu phố 10 (416 hộ gia\n"
        "đình, 1.939 nhân khẩu).\n"
    )
    assert parse_document(text, BASE, "resolution") == ([], [])
    rest = parse_villages.appendix(text)
    assert rest.startswith("Phụ lục")
    rows, unread = parse_document(rest, BASE, "resolution")
    assert unread == []
    assert [(r.clause, r.old_type, r.old_name, r.new_type, r.new_name) for r in rows] == [
        ("gạch đầu dòng 1", "khu phố", "1", "tổ dân phố", "1"),
        ("gạch đầu dòng 1", "khu phố", "10", "tổ dân phố", "1"),
    ]


def test_a_village_merged_into_two_new_villages_is_a_part_of_each() -> None:
    # Lạng Sơn, xã Vũ Lăng, resolution, Điều 1, khoản 3 and 4:
    # https://vulang.langson.gov.vn/upload/105807/20260622/Nghi_quyet_HDND_xa_ve_sap_nhap_thon_nam_2026_139f2.pdf
    text = (
        "Điều 1. Sắp xếp\n"
        "3. Sáp nhập thôn Cầu Hin và thôn Đon Úy (42 hộ gia đình), đổi tên thành thôn mới là "
        "thôn Cầu Hin.\n"
        "4. Sáp nhập thôn Nam Hương I, thôn Nam Hương II và thôn Đon Úy (96 hộ gia đình), đổi "
        "tên thành thôn mới là thôn Nam Hương.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    parse_villages.split_repeated(rows)
    assert [(r.action, r.old_name, r.new_name) for r in rows] == [
        ("merged", "Cầu Hin", "Cầu Hin"),
        ("split_partial", "Đon Úy", "Cầu Hin"),
        ("merged", "Nam Hương I", "Nam Hương"),
        ("merged", "Nam Hương II", "Nam Hương"),
        ("split_partial", "Đon Úy", "Nam Hương"),
    ]


def test_whole_villages_of_the_same_name_stay_whole() -> None:
    # Ninh Bình, xã Yên Từ, resolution 20, Điều 1, khoản 2 and 10: two villages named "xóm
    # Trong", each merged whole:
    # https://yentu.ninhbinh.gov.vn/uploads/images/%C4%91%E1%BB%91i_tho%E1%BA%A1i_2024/1/1/1/1/ngh%E1%BB%8B_quy%E1%BA%BFt_20-_h%C4%91nd.pdf
    text = (
        "Điều 1. Sắp xếp\n"
        "2. Thành lập thôn Khương Dụ trên cơ sở nhập toàn bộ xóm Quán với xóm Trong và xóm Ngoài\n"
        "10. Thành lập thôn Liên Phương trên cơ sở nhập toàn bộ thôn Trung Đồng với xóm Trong.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    parse_villages.split_repeated(rows)
    assert {r.action for r in rows} == {"merged"}


def test_a_former_commune_without_its_type() -> None:
    # Thanh Hóa, xã Xuân Du, resolution, Điều 1, khoản 12 (abridged at "Sau khi sắp xếp"):
    # https://storage-vnportal.vnpt.vn/gov-tha/7511/FileQuanTriTinTuc/NQ%20S%E1%BA%AFp%20x%E1%BA%BFp%20th%C3%B4n%20thu%E1%BB%99c%20x%C3%A3%20Xu%C3%A2n%20Du639174551292679389.pdf
    text = (
        "Điều 1. Sắp xếp\n"
        "12. Sắp xếp toàn bộ diện tích và quy mô số hộ của thôn 2, Xuân Du cũ (121 hộ, 530 "
        "người, diện tích 197,20 ha) và thôn 3, Xuân Du cũ (162 hộ, 716 người, diện tích 173,11) "
        "và thôn 4, Xuân Du cũ (116 hộ, 544 người, diện tích 107,77) để thành lập thôn mới lấy "
        "tên là thôn Xuân Thành.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.action, r.old_name, r.old_commune, r.new_name) for r in rows] == [
        ("merged", n, "Xuân Du", "Xuân Thành") for n in ("2", "3", "4")
    ]
    # khoản 3: "Thành" in the name "Cộng Thành" is not the verb
    rows, unread = parse_document(
        "3. Sắp xếp toàn bộ diện tích và quy mô số hộ của thôn Cộng Thành (204 hộ, 945 người, "
        "diện tích 584,08 ha) và thôn 1, Xuân Du cũ (76 hộ, 366 người, diện tích 378,09 ha) để "
        "thành lập thôn mới lấy tên là thôn Cộng Thành.\n",
        BASE,
        "resolution",
    )
    assert [(r.action, r.old_name, r.old_commune, r.new_name) for r in rows] == [
        ("merged", "Cộng Thành", "", "Cộng Thành"),
        ("merged", "1", "Xuân Du", "Cộng Thành"),
    ]


def test_a_sentence_word_is_not_a_name() -> None:
    # Made-up clauses (test data): a name starts with a capital letter or a number.
    assert read_general("Sáp nhập thôn Đông và thôn bộ thành thôn Tây") is None
    assert read_general("Sáp nhập tổ dân phố số 1 và tổ dân phố số 2 thành tổ dân phố Tây")


def test_a_body_other_than_a_village_is_not_reported_unread() -> None:
    # Made-up clauses (test data) in the form of the plans' annexes.
    text = "1. Thành lập Tổ công tác sắp xếp thôn.\n2. Thành lập Chi bộ thôn mới.\n"
    assert parse_document(text, BASE) == ([], [])


def test_a_file_that_is_not_what_its_name_says_is_skipped(tmp_path: Path) -> None:
    for name in ("vb.docx", "vb.pdf"):
        (tmp_path / name).write_bytes(b"<html>not found</html>")
        assert read_text(tmp_path / name) == ("", False)


def test_a_document_of_several_communes_is_split_by_commune() -> None:
    # Made-up document (test data) in the form of an overall plan of a province.
    text = (
        "PHƯƠNG ÁN TỔNG THỂ\n"
        "1. Phường Một\n1.1. Đổi tên thôn A thành thôn B.\n"
        "2. Xã Hai: 08 ấp, đã đảm bảo tiêu chuẩn\n"
        "3. Xã Ba\n3.1. Đổi tên thôn C thành thôn D.\n"
    )
    communes = {"một": "00001", "hai": "00002", "ba": "00003"}
    parts = commune_sections(text, communes)
    assert [code for code, _ in parts] == ["00001", "00002", "00003"]
    assert "thôn C" in parts[2][1] and "thôn C" not in parts[0][1]
    assert commune_sections("1. Phường Một\n2. Xã Hai\n", communes) == []


def test_a_line_read_from_the_page_image_replaces_the_ocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Made-up correction (test data) in the form of data/audit/villages-2026-ocr.csv.
    fixes = tmp_path / "fixes.csv"
    fixes.write_text(
        "document_url,page,ocr,image,note\nhttps://x/a.pdf,1,xóm Ì.,xóm 1.,read from the image\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(parse_villages, "OCR_FIXES", fixes)
    assert fix_ocr("9. Giữ nguyên xóm Ì.", "https://x/a.pdf") == "9. Giữ nguyên xóm 1."
    assert fix_ocr("9. Giữ nguyên xóm Ì.", "https://x/b.pdf") == "9. Giữ nguyên xóm Ì."
    with pytest.raises(ValueError):
        fix_ocr("9. Giữ nguyên xóm 1.", "https://x/a.pdf")


def test_a_draft_resolution_is_not_a_resolution() -> None:
    # Ninh Bình, xã Hải Quang, "Dự thảo NQ sắp xếp, tổ chức lại thôn (xóm)" (OCR text, head):
    # https://storage-vnportal.vnpt.vn/ndh-ubnd/5778/2026/Thang%206/21/D%E1%BB%B1%20th%E1%BA%A3o%20NQ%20s%E1%BA%AFp%20x%E1%BA%BFp.%20t%E1%BB%95%20ch%E1%BB%A9c%20l%E1%BA%A1i%20th%C3%B4n%20(x%C3%B3m)%20tr%C3%AAn%20%C4%91%E1%BB%8Ba%20b%C3%A0n%20x%C3%A3%20H%E1%BA%A3i%20Quang%20n%C4%83m%202026_0001.pdf
    head = (
        "HỘI ĐÒNG NHÂN DÂN CỘNG HOÀ XÃ HỌI CHỦ NGHĨA VIỆT NAM\n"
        "XÃ HẢI QUANG Độc lập - Tự do - Hạnh phúc\n"
        "Số: _/NQ-HĐND Hải Quang, ngày tháng 6 năm 2026\n"
        "DỰ THẢO\n"
        "NGHỊ QUYẾT\n"
        "Về việc sắp xếp, tô chức lại thôn (xóm) trên địa bàn xã Hải Quang năm 2026\n"
    )
    assert parse_villages.kind_of(head + "QUYẾT NGHỊ:\n") == "plan"
    assert parse_villages.kind_of(head.replace("DỰ THẢO\n", "") + "QUYẾT NGHỊ:\n") == "resolution"


def test_a_former_commune_broken_over_two_lines_and_an_item_without_a_separator() -> None:
    # Quảng Trị, phường Nam Đông Hà, resolution 18, Điều 1, khoản 1 and 10, as on the page image
    # (page 1 and 2; khoản 10 has no ";" before "một phần Khu phố 3"):
    # https://namdongha.quangtri.gov.vn/documents/d/ubnd-phuong-nam-dong-ha/2026-hd2631-nq-18.pdf
    text = (
        "Điều 1. Sắp xếp, tổ chức lại 31 khu phố trên địa bàn phường Nam Đông Hà thành\n"
        "1. Sáp nhập toàn bộ Khu phố 1, Phường 5 cũ (731 hộ) và một phần Khu phố\n"
        "4, phường Đông Lễ cũ (17 hộ) thành Tổ dân phố mới có tên gọi là Tổ dân phố 1\n"
        "(748 hộ).\n"
        "10. Sáp nhập toàn bộ Khu phố 1, Phường 2 cũ (218 hộ); toàn bộ Khu phố 2,\n"
        "Phường 2 cũ (276 hộ); toàn bộ Khu phố 4, Phường 2 cũ (221 hộ); toàn bộ Khu\n"
        "phố 5, Phường 2 cũ (295 hộ) một phần Khu phố 3, Phường 2 cũ (315 hộ) thành\n"
        "Tổ dân phố mới có tên gọi là Tổ dân phố Điếu Ngao (1.325 hộ).\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.clause, r.action, r.old_name, r.old_commune, r.new_name) for r in rows] == [
        ("1", "merged", "1", "5", "1"),
        ("1", "split_partial", "4", "Đông Lễ", "1"),
        ("10", "merged", "1", "2", "Điếu Ngao"),
        ("10", "merged", "2", "2", "Điếu Ngao"),
        ("10", "merged", "4", "2", "Điếu Ngao"),
        ("10", "merged", "5", "2", "Điếu Ngao"),
        ("10", "split_partial", "3", "2", "Điếu Ngao"),
    ]


def test_an_article_after_article_1_that_renames_a_village() -> None:
    # Quảng Trị, phường Nam Đông Hà, resolution 18, Điều 2 (OCR text, page 3):
    # https://namdongha.quangtri.gov.vn/documents/d/ubnd-phuong-nam-dong-ha/2026-hd2631-nq-18.pdf
    text = (
        "Điều 1. Sắp xếp, tổ chức lại 31 khu phố trên địa bàn phường Nam Đông Hà thành\n"
        "Điều 2. Đổi tên Khu phố 11, phường Nam Đông Hà thành Tổ dân phố 5,\n"
        "phường Nam Đông Hà (896 hộ).\n"
        "Điều 3. Tổ chức thực hiện\n"
        "1. Giao Ủy ban nhân dân phường Nam Đông Hà triển khai thực hiện Nghị\n"
        "quyết này.\n"
    )
    base = dict(BASE, commune_name="Nam Đông Hà")
    rows, unread = parse_document(text, base, "resolution")
    assert unread == []
    assert [(r.clause, r.action, r.old_type, r.old_name, r.new_type, r.new_name) for r in rows] == [
        ("Điều 2", "renamed", "khu phố", "11", "tổ dân phố", "5")
    ]


def test_the_clauses_of_an_article_after_article_1_are_numbered_under_it() -> None:
    # Hải Phòng, phường Tân Hưng, resolution 16/NQ-HĐND of 26 June 2026, Điều 2:
    # https://cdn.haiphong.gov.vn/gov-hpg/6850/tintuc/2026/7/16.-nghi-quyet-sap-xep-to-chuc-lai-to-dan-pho-_ban-hanh_.signed639186112857182498.pdf
    text = (
        "Điều 2. Thông qua việc đổi tên 04 tổ dân phố trên địa bàn phường, cụ thể\n"
        "như sau:\n"
        "1. Đổi tên Tổ dân phố số 15 thành Tổ dân phố số 5;\n"
        "4\n"
        "2. Đổi tên Tổ dân phố số 11 thành Tổ dân phố số 7;\n"
        "3. Đổi tên Tổ dân phố số 12 thành Tổ dân phố số 8;\n"
        "4. Đổi tên Tổ dân phố số 16 thành Tổ dân phố số 9.\n"
        "Sau khi sắp xếp, tổ chức lại để thành lập tổ dân phố mới, đổi tên tổ dân\n"
        "phố, phường Tân Hưng có 15 tổ dân phố, gồm: Tổ dân phố số 1, Tổ dân phố số\n"
        "Điều 3. Giao Ủy b\n"
    )
    rows, unread = parse_document("Điều 1. \n" + text, BASE, "resolution")
    assert unread == []
    assert [(r.clause, r.action, r.old_name, r.new_name) for r in rows] == [
        ("Điều 2, khoản 1", "renamed", "số 15", "số 5"),
        ("Điều 2, khoản 2", "renamed", "số 11", "số 7"),
        ("Điều 2, khoản 3", "renamed", "số 12", "số 8"),
        ("Điều 2, khoản 4", "renamed", "số 16", "số 9"),
    ]


def test_an_area_with_a_space_after_the_decimal_comma() -> None:
    # Hải Phòng, xã Vĩnh Am, resolution 15/NQ-HĐND of 26 June 2026, Điều 1, khoản 3, as on the
    # page image (page 2):
    # https://cdn.haiphong.gov.vn/gov-hpg/6873/tintuc/2026/6/1.-nghi-quyet-so-15-sap-xep-to-chuc-lai-thon-tren-dia-ban-xa-vinh-am.signed639181471128393174.pdf
    text = (
        "3. Thành lập thôn Đông Am 1 trên cơ sở sắp xếp, tổ chức lại thôn Tam\n"
        "Cường 4 có diện tích tự nhiên 69,49 ha; 271 hộ gia đình; 911 nhân khẩu và thôn\n"
        "Tam Cường 5 có diện tích tự nhiên 48, 67ha; 199 hộ gia đình; 784 nhân khẩu.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.old_name, r.new_name) for r in rows] == [
        ("Tam Cường 4", "Đông Am 1"),
        ("Tam Cường 5", "Đông Am 1"),
    ]


def test_the_name_of_the_new_village_after_a_colon() -> None:
    # An Giang, xã Định Hòa, resolution 16 (OCR text, Điều 1, khoản 1):
    # https://dinhhoa.angiang.gov.vn/sites/default/files/2026/09/filedinhkembaiviet/nq-16-sap-xep-thanh-lap-cac-ap.pdf
    clause = (
        "Sáp nhập ấp Thới Bình và ấp Khương Bình thành 01 ấp mới - Tên gọi ấp sau sáp nhập:"
        " ấp Khương Bình"
    )
    assert read_general(general_sentence(clause)) == [
        ("merged", "ấp", "Khương Bình", "ấp", "Thới Bình"),
        ("merged", "ấp", "Khương Bình", "ấp", "Khương Bình"),
    ]


def test_the_name_ends_before_the_size_of_the_new_village() -> None:
    # Điện Biên, xã Tủa Chùa, resolution on rearranging villages of 18 June 2026, khoản 11:
    # https://tuachua.dienbien.gov.vn/Cms_Data/Contents/TUACHUA/Folders/QuanLyVanBan/~contents/TXQ2DCB3ENFR76TK/3-Nghi-quyet-sap-xep-thon-ban-to-dan-pho-18-06-2026_15h10p57-_signed.pdf
    text = (
        "11. Sắp xếp thôn Huổi Lếch với thôn Đông Phi để thành lập thôn mới, thôn\n"
        "mới có tên gọi thôn Đông Phi.\n"
        "- Thôn Đông Phi sau khi thành lập có 128 hộ; 788 nhân khẩu đảm bảo\n"
        "85,33% quy mô số hộ gia đình theo tiêu chuẩn quy định.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.old_name, r.new_type, r.new_name) for r in rows] == [
        ("Huổi Lếch", "thôn", "Đông Phi"),
        ("Đông Phi", "thôn", "Đông Phi"),
    ]


def test_a_new_name_after_a_colon_and_the_commune_after_the_village() -> None:
    # Cần Thơ, phường Long Mỹ, resolution on merging the khu vực, khoản 1 and 5:
    # https://storage-vnportal.vnpt.vn/cto-chinhquyen/5069/Nghị quyết HĐND/21. NGHI QUYET SÁT NHẬP KHU VỰC HOÀN CHỈNH (1).pdf  # noqa: E501
    text = (
        "1. Sáp nhập toàn bộ diện tích tự nhiên và hộ gia đình của khu vực 2, khu vực 3:\n"
        "lấy tên thành khu vực 2, phường Long Mỹ, thành phố Cần Thơ.\n"
        "5. Đổi tên khu vực 8: thành khu vực 5, phường Long Mỹ, thành phố Cần Thơ.\n"
    )
    rows, unread = parse_document(text, dict(BASE, commune_name="Long Mỹ"), "resolution")
    assert unread == []
    assert [(r.clause, r.action, r.old_name, r.new_name) for r in rows] == [
        ("1", "merged", "2", "2"),
        ("1", "merged", "3", "2"),
        ("5", "renamed", "8", "5"),
    ]


def test_a_village_kept_whole_under_a_new_name() -> None:
    # Gia Lai, xã Hòa Hội, resolution 14/NQ-HĐND, khoản 5:
    # https://hoahoi.gialai.gov.vn/upload/105742/20261104/NGHI_QUYET_SAP_NHAP_THON-_14-NQ_0098e.pdf
    text = (
        "5. Giữ nguyên trạng thôn Hòa Đại (1.039 hộ); đổi tên thôn Hòa Đại thành thôn\nCát Hiệp.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.action, r.old_name, r.new_name) for r in rows] == [
        ("renamed", "Hòa Đại", "Cát Hiệp")
    ]


def test_a_full_stop_after_a_word_cut_off_from_its_line() -> None:
    # Hải Phòng, xã Tân Kỳ, resolution on rearranging villages, khoản 1:
    # https://cdn.haiphong.gov.vn/gov-hpg/6851/tintuc/2026/6/_chuan_nq-hdnd-sap-xep-to-chuc-lai-thon.signed639184097414969871.pdf
    text = (
        "1. Thành lập thôn Ngọc Sơn trên cơ sở sắp xếp, tổ chức lại thôn Ngọc Chấn có\n"
        "2\n"
        "diện tích tự nhiên 61,8 ha, 279 hộ gia đình, 832 nhân khẩu và thôn Trung Sơn có diện\n"
        "tích tự nhiên 98,2 ha, 368 hộ gia đình, 1.134 nhân khẩu.\n"
        "- Thôn Ngọc Sơn có diện tích tự nhiên là 160 ha, 647 hộ gia đình, 1.966 nhân\n"
        "khẩu. Vị trí địa lý, ranh giới: phía Đông giáp xã Tứ Kỳ; phía Tây giáp thôn Ngọc Kỳ;\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.old_name, r.new_name) for r in rows] == [
        ("Ngọc Chấn", "Ngọc Sơn"),
        ("Trung Sơn", "Ngọc Sơn"),
    ]


def test_amounts_in_parentheses_after_toan_bo() -> None:
    # Hải Phòng, xã Lai Khê, resolution 15, Điều 1, khoản 4, as on the page image (page 2):
    # https://cdn.haiphong.gov.vn/gov-hpg/6823/tintuc/2026/6/15.-nq-hdnd_0001.signed639183477064747571.pdf
    text = (
        "4. Thành lập thôn Tuấn Hưng trên cơ sở sắp xếp, sáp nhập toàn bộ diện tích\n"
        "tự nhiên (90 ha), quy mô hộ gia đình (423 hộ, 1.357 nhân khẩu) của thôn An Bình\n"
        "với toàn bộ diện tích tự nhiên (97 ha), quy mô hộ gia đình (477 hộ, 1.458 nhân\n"
        "khẩu) thôn Bùng Dựa (Tổng số hộ gia đình sau sáp nhập 900 hộ; 2.815 nhân\n"
        "khẩu, diện tích 187 ha).\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.old_name, r.new_name) for r in rows] == [
        ("An Bình", "Tuấn Hưng"),
        ("Bùng Dựa", "Tuấn Hưng"),
    ]


def test_a_portal_shared_by_two_communes_is_of_the_commune_its_documents_name(
    tmp_path: Path,
) -> None:
    # Made-up test data: two communes whose names differ only in their marks were given the
    # same portal, and its one document names "xã Ba Tơ".
    path = tmp_path / "nghi-quyet.docx"
    with zipfile.ZipFile(path, "w") as docx:
        docx.writestr(
            "word/document.xml",
            "<w:document><w:body><w:p><w:r><w:t>Sắp xếp thôn trên địa bàn xã Ba Tơ"
            "</w:t></w:r></w:p></w:body></w:document>",
        )
    documents = [{"title": "Nghị quyết", "files": [{"path": str(path), "url": "u"}]}]
    state: dict[str, dict[str, object]] = {
        "21484": {"name": "Ba Tơ", "base": "https://bato.example/", "documents": documents},
        "21523": {"name": "Ba Tô", "base": "https://bato.example/", "documents": documents},
        "21500": {"name": "Ba Vì", "base": "https://bavi.example/", "documents": documents},
    }
    assert parse_villages.portal_owners(state) == {"21484": "21484", "21523": "21484"}


def test_a_village_named_thanh_lap() -> None:
    # Thái Nguyên, xã Đại Từ, resolution 23/NQ-HĐND of 25 June 2026, Điều 1, khoản 8, as on the
    # page image (page 2):
    # https://storage-vnportal.vnpt.vn/gov-tnn/10284/FileQuanTriTinTuc/23. NQ sáp nhập_0001.signed.pdf  # noqa: E501
    clause = (
        "Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của xóm Thành Lập và xóm Văn Thanh"
        " thành xóm mới có tên gọi là xóm Thành Lập."
    )
    assert read_general(general_sentence(clause)) == [
        ("merged", "xóm", "Thành Lập", "xóm", "Thành Lập"),
        ("merged", "xóm", "Thành Lập", "xóm", "Văn Thanh"),
    ]


def test_a_village_less_some_households_is_a_part() -> None:
    # Nghệ An, xã Bạch Ngọc, resolution 16/NQ-HĐND of 24 June 2026, Điều 1, khoản 3 and 8, as on
    # the page image (page 2); the rest of xóm 1 goes to xóm Lam Sơn 2 in khoản 4:
    # https://datafiles.nghean.gov.vn/nan-ubnd/7049/quantritintuc202610/NQ 16 năm 2026.pdf
    lam_son = (
        "Thành lập xóm Lam Sơn 1 trên cơ sở sắp xếp xóm 1 (trừ 10 hộ nhập vào xóm Lam Sơn 2) và"
        " 1 phần xóm 3 (xóm 6 và xóm 7 cũ) với 438 hộ, diện tích 3,68 km2."
    )
    boi_son = (
        "Thành lập xóm Bồi Sơn 2 trên cơ sở sắp xếp xóm Hiệp Lực (trừ 28 hộ nhập vào xóm Bồi Sơn"
        " 3) và 1 phần xóm Bồi Sơn với 441 hộ, diện tích 2,65 km2."
    )
    assert read_general(general_sentence(lam_son)) == [
        ("split_partial", "xóm", "Lam Sơn 1", "xóm", "1"),
        ("split_partial", "xóm", "Lam Sơn 1", "xóm", "3"),
    ]
    assert read_general(general_sentence(boi_son)) == [
        ("split_partial", "xóm", "Bồi Sơn 2", "xóm", "Hiệp Lực"),
        ("split_partial", "xóm", "Bồi Sơn 2", "xóm", "Bồi Sơn"),
    ]


def test_a_list_with_a_semicolon_and_a_name_broken_before_its_number() -> None:
    # Ninh Bình, xã Yên Khánh, resolution 21/NQ-HĐND of 23 June 2026, Điều 1, khoản 2 and 8, as on
    # the page image (page 1):
    # https://yenkhanh.ninhbinh.gov.vn/uploads/images/N%C4%82M%202026/H%C4%90ND%20xa%CC%83/MX-M5070_20260624_093152.pdf
    text = (
        "Điều 1. Sắp xếp, tổ chức lại thôn trên địa bàn xã như sau:\n"
        "2. Thành lập thôn Xuân Dương trên cơ sở nhập toàn bộ thôn Xuân Dương\n"
        "1, thôn Xuân Dương 2, thôn Khê Thượng.\n"
        "8. Thành lập thôn Nhuận Hải trên cơ sở nhập toàn bộ thôn Đông A - Nhuận\n"
        "Hải; thôn Đông B - Nhuận Hải, thôn Trung A - Nhuận Hải, thôn Trung B - Nhuận\n"
        "Hải, thôn Hạ - Nhuận Hải.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.clause, r.old_name, r.new_name) for r in rows] == [
        ("2", "Xuân Dương 1", "Xuân Dương"),
        ("2", "Xuân Dương 2", "Xuân Dương"),
        ("2", "Khê Thượng", "Xuân Dương"),
        ("8", "Đông A - Nhuận Hải", "Nhuận Hải"),
        ("8", "Đông B - Nhuận Hải", "Nhuận Hải"),
        ("8", "Trung A - Nhuận Hải", "Nhuận Hải"),
        ("8", "Trung B - Nhuận Hải", "Nhuận Hải"),
        ("8", "Hạ - Nhuận Hải", "Nhuận Hải"),
    ]


def test_a_type_written_twice_is_read_once() -> None:
    # Ninh Bình, phường Tiên Sơn, resolution 19/NQ-HĐND of 23 June 2026, Điều 1, khoản 2, as on
    # the page image (page 1):
    # https://s3-cdn.ninhbinh.gov.vn/nbportalcdn/tenant-tienson1/van-ban-dang-tai/nghi-quyet-sap-xep-to-chuc-lai-tdp-1782960088-313874.pdf
    text = (
        "Điều 1. Sắp xếp, tổ chức lại tổ dân phố trên địa bàn phường như sau:\n"
        "2. Thành lập tổ dân phố Hòa Trung trên cơ sở nhập toàn bộ tổ dân phố tổ\n"
        "dân phố Kim Hòa với tổ dân phố Hòa Trung B.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.old_type, r.old_name, r.new_name) for r in rows] == [
        ("tổ dân phố", "Kim Hòa", "Hòa Trung"),
        ("tổ dân phố", "Hòa Trung B", "Hòa Trung"),
    ]


def test_a_former_commune_in_parentheses() -> None:
    # Cần Thơ, xã Nhơn Ái, resolution of 24 June 2026, Điều 1, khoản 9, as on the page image
    # (page 2):
    # https://storage-vnportal.vnpt.vn/cto-chinhquyen/5049/HĐND/8.%20Nghị%20quyết%20thông%20qua%20đề%20án%20sắp%20xếp%20ấp.pdf
    text = (
        "Điều 1. Thông qua Đề án như sau:\n"
        "9. Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của ấp Nhơn Bình, ấp Nhơn Bình A và"
        " một phần diện tích tự nhiên, quy mô dân số của ấp Nhơn Phú (xã Nhơn Ái cũ) sau khi sắp"
        " xếp theo quy định thành lập ấp mới có tên gọi là ấp Nhơn Bình.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.action, r.old_name, r.old_commune, r.new_name) for r in rows] == [
        ("merged", "Nhơn Bình", "", "Nhơn Bình"),
        ("merged", "Nhơn Bình A", "", "Nhơn Bình"),
        ("split_partial", "Nhơn Phú", "Nhơn Ái", "Nhơn Bình"),
    ]


def test_villages_kept_as_they_are() -> None:
    # Lạng Sơn, xã Châu Sơn, resolution, Điều 1, khoản 11:
    # https://chauson.langson.gov.vn/upload/105824/20260630/NQ_sap_xep_thon__xa_Chau_Son_2026_d4b52.pdf
    # Cần Thơ, xã Thạnh Xuân, resolution 17, Điều 1, khoản 9:
    # https://storage-vnportal.vnpt.vn/cto-chinhquyen/5452/VĂN%20BẢN/NGHỊ%20QUYẾT%20SỐ%2017%20VỀ%20SẮP%20XẾP%20TỔ%20CHỨC%20LẠI%20ẤP%20THUỘC%20XÃ%20THẠNH%20XUÂN%20(%20KỲ%20HỌP%20GIỮA%20NĂM%202026).pdf
    text = (
        "Điều 1. Sắp xếp như sau:\n"
        "11. Giữ nguyên trạng, không sắp xếp đối với thôn Khe Luồng (58 hộ gia đình);\n"
        "9. Giữ nguyên ấp Phú Thạnh trên cơ sở toàn bộ diện tích tự nhiên và 844 hộ gia đình của"
        " ấp Phú Thạnh với tên gọi là ấp Phú Thạnh.\n"
    )
    rows, unread = parse_document(text, BASE, "resolution")
    assert unread == []
    assert [(r.action, r.old_type, r.old_name, r.new_name) for r in rows] == [
        ("unchanged", "thôn", "Khe Luồng", "Khe Luồng"),
        ("unchanged", "ấp", "Phú Thạnh", "Phú Thạnh"),
    ]
