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


def test_a_village_named_with_its_former_commune_is_not_read() -> None:
    # Quảng Trị, phường Nam Đông Hà, resolution (OCR text), Điều 1, khoản 9: "Khu phố 1" of two
    # former wards. https://namdongha.quangtri.gov.vn/documents/d/ubnd-phuong-nam-dong-ha/2026-hd2631-nq-18.pdf
    clause = (
        "Sáp nhập một phần Khu phố 1, phường Đông Lễ cũ (01 hộ); một phần Khu phố 1, phường "
        "Đông Lương cũ (549 hộ); một phần Khu phố Đại Áng (27 hộ); một phần Khu phố 2, phường "
        "Đông Lương cũ (264 hộ) và một phần Khu phố 3, phường Đông Lương cũ (258 hộ) thành Tổ "
        "dân phố mới có tên gọi là Tổ dân phố 10 (1.099 hộ)."
    )
    rows, unread = parse_document(f"9. {clause}\n", BASE)
    assert rows == [] and unread == ["9. " + clause]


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
