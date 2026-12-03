"""Village parser tests on text copied from the Resolution of the People's Council of Liên Minh
commune (Ninh Bình) on rearranging villages in 2026, adopted on 23 June 2026."""

import zipfile
from pathlib import Path

from pipeline.parse_villages import (
    COUNTS,
    FOUND,
    KEEP,
    NOTE,
    PART,
    RENAME,
    first_sentence,
    parse_document,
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
