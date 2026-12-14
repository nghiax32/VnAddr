"""Parse village rearrangement documents into raw old → new village rows.

Run with: uv run python -m pipeline.parse_villages [--province FOLDER]

Input:  data/raw/villages/<FOLDER>/state.json and the files it lists (PDF, DOCX); FOLDER is a
        province folder of pipeline.villages_scan, "ninh-binh" by default
Output: data/interim/parsed/villages-<FOLDER>.csv
        data/reports/villages-<FOLDER>.json   coverage per commune

Two kinds of document are read:

- resolutions of the commune People's Council (evidence "resolution"), e.g.
    "3. Thành lập thôn Hào Kiệt trên cơ sở nhập toàn bộ Đội 6 Nhì Giáp với Đội 7 Nhì Giáp và
     thôn Nhất Giáp."
    "13. Giữ nguyên thôn Đại Lại."
- plans submitted before the resolution (evidence "plan"; the names are proposals), e.g.
    "1.2. Sắp xếp, hợp nhất toàn bộ thôn Mới với thôn Pheo Tiền và thôn Cầu Uông, với tổng số
     hộ gia đình là 553 hộ; ... Tên gọi dự kiến: thôn Kim Thái"
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import pdfplumber
from pdfplumber.utils.exceptions import PdfminerException

from pipeline.extract import SCAN_THRESHOLD
from pipeline.parse_resolutions import PARSED_DIR, REPORTS_DIR

VILLAGES_DIR = Path("data/raw/villages")
# Lines of OCR text read again from the page image (document_url, page, ocr, image, note).
OCR_FIXES = Path("data/audit/villages-2026-ocr.csv")

# "t[ổôo] d[âa]n ph[ốôóo]" also accepts OCR misreadings of "tổ dân phố" ("tô dân phó"). Longer
# words come first ("khu vực" before "khu").
VILLAGE_TYPES = (
    r"th[ôo]n|xóm|làng|t[ổôo] d[âa]n ph[ốôóo]|TDP|t[ổôo] d[âa]n cư|khu phố|khu dân cư|khu vực|"
    r"khu ph[ôóế]|tiểu khu|khu|đội|tổ|ấp|bản|khóm|khối|buôn|plei"
)
TYPE_WORD = re.compile(rf"^(?P<type>{VILLAGE_TYPES})\s+(?P<name>.+)$", re.IGNORECASE)
# OCR sometimes drops the full stop or reads it as a comma ("1 Thành lập", "7, Thành lập"); a
# line "4, phường Đông Lễ cũ" or "1, thôn Xuân Dương 2, ..." is the end of a village name broken
# over two lines.
CLAUSE = re.compile(
    rf"^(?P<num>\d+(?:\.\d+)*)(?:\.\s+|,\s+(?!(?i:phường|xã|thị trấn|{VILLAGE_TYPES})(?!\w))|"
    r"\s+(?=Thành lập|Giữ nguyên|Đổi tên))(?P<text>.*)$"
)
# A point under a clause: "(1) Thành lập ấp Trường Khánh trên cơ sở ...".
POINT = re.compile(r"^\((?P<num>\d+)\)\s*(?P<text>\S.*)$")
# A lettered point that rearranges villages: "a) Sắp xếp ấp Tân Dân, thôn Văn Trạch, thôn Anh
# Nhuệ thành thôn Anh Nhuệ".
LETTER = re.compile(
    r"^(?P<letter>[a-zđ])\)\s*(?P<text>(?:Sắp xếp|Sáp nhập|Nhập|Hợp nhất|Thành lập|Đổi tên|"
    r"Tổ chức lại|Giữ nguyên)\s.*)$",
    re.IGNORECASE,
)
# A list line that changes villages: "- Sáp nhập Tổ dân phố 1 và Tổ dân phố 2 để thành lập ...".
LIST_LINE = re.compile(
    r"^[-\u2013]\s*(?P<text>(?:Sắp xếp|Sáp nhập|Nhập|Hợp nhất|Thành lập|Đổi tên|Tổ chức lại)\s.*)$",
    re.IGNORECASE,
)
FOUND = re.compile(
    rf"^Thành lập\s+(?P<new>(?:{VILLAGE_TYPES})\s+.+?)\s+trên cơ sở\s+"
    r"(?:nhập|sáp nhập|hợp nhất)\s+(?:toàn bộ|toàn)\s+(?P<old>.+?)\.?$",
    re.IGNORECASE,
)
KEEP = re.compile(rf"^Giữ nguyên\s+(?P<list>(?:{VILLAGE_TYPES})\s+.+?)\.?$", re.IGNORECASE)
RENAME = re.compile(
    # "Đổi tên thôn từ thôn 26 thành thôn Liêu Đông 1"
    rf"^Đổi tên\s+(?:(?:{VILLAGE_TYPES})\s+từ\s+)?(?P<old>(?:{VILLAGE_TYPES})\s+.+?)\s+thành\s+"
    rf"(?P<new>(?:{VILLAGE_TYPES})\s+.+?)\.?$",
    re.IGNORECASE,
)
PLAN = re.compile(
    r"^Sắp xếp,?\s+(?:hợp nhất|sáp nhập|nhập)\s+(?:toàn bộ\s+)?(?P<old>.+?)"
    r"(?:,\s*với tổng số.*?)?\s*Tên gọi(?: dự kiến)?:\s*(?P<new>.+?)\.?$",
    re.IGNORECASE,
)
# "thôn Đông A - Nhuận Hải; thôn Đông B - Nhuận Hải, ..." lists villages with a semicolon too.
SPLIT_LIST = re.compile(r"[,;]\s*|\s+với\s+|\s+và\s+")
# Household, population and area counts written into the sentence, removed up to "trên cơ sở"
# or the end: "thôn Cổ Viễn với tổng số hộ gia đình là 603 hộ, số nhân khẩu là 2.503 người trên
# cơ sở ...", "Tổ dân phố Yên Lạc, số hộ gia đình là 583 hộ, số nhân khẩu là 1.941 người.",
# "... Đông Xá với tổng số hộ gia đình là 542 hộ; số nhân khẩu là 1.968 người; diện tích tự
# nhiên: 529,01 ha.", "thôn Hưng Đông số hộ gia đình là 507 hộ" (OCR also reads "tông số").
COUNTS = re.compile(
    r",?\s*(?:với\s+)?(?:t[ổôo]ng\s+)?số hộ gia đình\b.*?(?=,?\s+trên cơ sở\b|$)",
    re.IGNORECASE,
)
# Notes in parentheses: "(gồm 45 hộ, 185 nhân khẩu)", "(Có phụ lục II kèm theo)".
NOTE = re.compile(r"\s*\([^()]*\)")
# Part of a village: "khu dân cư các hộ phía Tây đường 495B của thôn Duy Dương", "cụm dân cư
# xóm 12".
PART = re.compile(
    rf"(?:,\s*|\s+với\s+|\s+và\s+|^)(?:khu|cụm) dân cư\b[^,]*?(?<!\S)"
    rf"(?P<unit>(?:{VILLAGE_TYPES})\s+[^,]+?)(?=,|\s+và\s+|\s+với\s+|$)",
    re.IGNORECASE,
)


@dataclass
class Row:
    commune_code: str
    commune_name: str
    evidence: str  # "resolution" | "plan"
    document: str
    document_url: str
    adopted: str
    effective: str
    clause: str
    action: str  # "merged" | "split_partial" | "unchanged" | "renamed"
    new_type: str
    new_name: str
    old_type: str
    old_name: str
    source_text: str
    old_commune: str = ""  # the commune before 2025 written with the old village ("Xuân Du")


# The commune before 2025 written after a village: "Khu phố 1, phường Đông Lương cũ" (also with
# no comma: "Khu phố 4 Phường 5 cũ", or in parentheses: "ấp Nhơn Phú (xã Nhơn Ái cũ)"), or
# without its type after a numbered village and a comma: "thôn 2, Xuân Du cũ". It is moved into
# the name behind a mark while the clause is read, and taken out of the name after.
FORMER_AFTER = re.compile(
    r"(?<=\w)\s*\(\s*(?:phường|xã|thị trấn)\s+(?P<paren>[^,;()]{1,25}?)\s+(?:cũ|trước đây)\s*\)|"
    r"(?<=\w)\s*,?\s*(?:phường|xã|thị trấn)\s+(?P<typed>[^,;()]{1,25}?)\s+(?:cũ|trước đây)(?!\w)|"
    r"(?<=\d)\s*,\s*(?!(?:thôn|xóm|làng|ấp|bản|tổ|khu|cụm|thuộc)\b)"
    r"(?P<bare>[^\s,;()][^,;()]{0,24}?)\s+(?:cũ|trước đây)(?!\w)",
    re.IGNORECASE,
)
FORMER_MARK = " Xxcuxx "


def tag_former(clause: str) -> str:
    return FORMER_AFTER.sub(
        lambda m: FORMER_MARK + (m["paren"] or m["typed"] or m["bare"]).strip(), clause
    )


def untag_former(rows: list[Row]) -> None:
    for r in rows:
        if FORMER_MARK in r.old_name:
            r.old_name, r.old_commune = (x.strip() for x in r.old_name.split(FORMER_MARK, 1))
        r.new_name = r.new_name.split(FORMER_MARK, 1)[0].strip()


def unit(text: str, inherited: str = "") -> tuple[str, str]:
    text = text.strip(" .;,")
    match = TYPE_WORD.match(text)
    if not match:
        return inherited, text
    kind, name = match.group("type").lower(), match.group("name").strip()
    if re.fullmatch(r"t[ổôo] d[âa]n ph[ốôóo]|tdp", kind):
        kind = "tổ dân phố"
    elif re.fullmatch(r"t[ổôo] d[âa]n cư", kind):
        kind = "tổ dân cư"
    elif kind.startswith("khu ph"):  # OCR: "Khu phô 9", "Khu phế 3"
        kind = "khu phố"
    elif kind == "thon":  # "thon Giáp Thượng", written without the accent
        kind = "thôn"
    doubled = TYPE_WORD.match(name)  # "thôn thôn Mỹ Côi": the type word is repeated
    if doubled and doubled.group("type").lower() == kind:
        name = doubled.group("name").strip()
    return kind, name


def first_sentence(text: str) -> str:
    """Text up to the first full stop followed by a capitalised word."""
    for match in re.finditer(r"\.\s+(\S)", text):
        if match.group(1).isupper():
            return text[: match.start()]
    return text


def plausible_name(name: str) -> bool:
    """Village names are short; longer pieces are sentences caught by a loose match
    ("với tổng số hộ gia đình là 605 hộ; Lý do không thực hiện ...")."""
    return 0 < len(name.split()) <= 6 and not re.search(r"[:;]|\bhộ\b|\blý do\b", name, re.I)


def units(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    current = ""
    for item in SPLIT_LIST.split(text):
        if not item.strip() or not plausible_name(unit(item)[1]):
            continue
        kind, name = unit(item, current)
        current = kind or current
        out.append((kind, name))
    return out


# General grammar, used when none of the patterns above matches. It covers the wording of other
# provinces, e.g. (verbatim):
#   "Sáp nhập thôn Lai Thượng với thôn Kinh Xuyên để thành lập thôn mới, dự kiến tên gọi là
#    Thượng Xuyên."
#   "Nhập toàn bộ 03 thôn: Thôn Cam Đông, thôn Cam Hòa và thôn Trà Linh, thành 01 thôn mới. Tên
#    gọi của thôn mới là: Thôn Thụy Châu."
#   "Sáp nhập nguyên trạng Tổ dân phố Hy Tái vào Tổ dân phố Kiều Trung, lấy tên là Tổ dân phố
#    Kiều Trung."
#   "Thành lập khu vực 2 trên cơ sở điều chỉnh một phần diện tích tự nhiên và 100 hộ gia đình của
#    khu vực 1; toàn bộ ... của khu vực 2; ... thành khu vực mới có tên gọi là khu vực 2."
# A clause is read whole or not at all: when one name fails plausible_name, no row is written.
# "48, 67ha": a decimal comma followed by a space
_AMOUNT = (
    r"(?:\d+,\s)?[\d.,]+\s*"
    r"(?:hộ gia đình|hộ dân|hộ|nhân kh[ẩâấa]u|khẩu|người|hecta|ha|km[2²°]?|%)(?!\w)"
)
_MEASURE_WORD = (
    r"(?:có\s+)?(?:(?:t[ổôo]ng\s+)?s[ốôo]\s+(?:hộ(?:\s+gia đình)?|nhân kh[ẩâấa]u|dân)|"
    r"diện tích(?:\s+đất)?(?:\s+tự nhiên)?|"
    r"quy mô(?:\s+dân số|\s+số hộ gia đình)?|dân số|hộ gia đình|nhân khẩu|vị trí địa lý)"
    r"(?:\s+là|\s*:)?"
)
# "thôn Tuyển Cử gồm 236 hộ, 850 nhân khẩu": "gồm" or "có" before an amount is part of it.
_COUNTED = rf"(?:(?:gồm|có)\s+)?{_AMOUNT}"
MEASURE = re.compile(
    rf"(?:\s+với)?\s*(?:{_MEASURE_WORD}|{_COUNTED})"
    rf"(?:[\s,;:]+(?:và\s+)?(?:{_MEASURE_WORD}|{_COUNTED}))*(?:\s+của(?!\w))?",
    re.IGNORECASE,
)
NAME_AT = re.compile(
    r"[,.]?\s*(?:và\s+)?(?:dự kiến\s+)?(?:có\s+|được\s+)?(?:tên gọi|lấy tên|đặt tên|tên)(?!\w)"
    r"(?P<mid>[^:]{0,60}?)"
    # "dự kiến tên gọi thôn Nam Am 1" has no "là", but "Tên gọi Tổ dân phố mới ...:" and "Tên gọi
    # ấp sau sáp nhập: ấp Khương Bình" are not names
    rf"(?:\s+là(?!\w)|:|(?<=gọi)(?=\s+(?:{VILLAGE_TYPES})\s)(?!\s+[^:]{{0,20}}?(?<!\w)mới(?!\w))"
    r"(?!\s+[^:.;]{0,40}:))"
    r"\s*:?\s*(?P<name>.+)$",
    re.IGNORECASE,
)
_VERB = r"(?:sắp xếp,?\s+)?(?:t[ổô] chức lại|sáp nhập|nhập|hợp nhất|sắp xếp)"
GENERAL_FOUND = re.compile(r"^Thành lập\s+(?P<new>.+?)\s+trên cơ sở\s+(?P<old>.+)$", re.I)
GENERAL_INTO = re.compile(
    rf"^{_VERB}\s+(?P<old>.+?)\s+(?:nhập\s+)?vào\s+(?P<into>.+?)(?:\s+thành\s+(?P<new>.+))?$",
    re.I,
)
# OCR also reads "để" as "đề" or "đê" ("thôn Ngọc Liễn đề thành lập thôn mới"), in lower case
# only: "thôn Mạn Đê để thành lập" keeps its name. "thành" is a verb in lower case only: "thôn
# Cộng Thành ... để thành lập thôn mới".
GENERAL_MERGE = re.compile(
    rf"^{_VERB}\s+(?P<old>.+?)\s+(?:(?-i:đ[ểềê])\s+)?(?:hình\s+)?(?-i:thành lập|thành)\s+"
    r"(?P<new>.+)$",
    re.I,
)
GENERAL_RENAME = re.compile(
    rf"^Đổi tên\s+(?:(?:{VILLAGE_TYPES})\s+(?=từ\s))?(?:từ\s+)?(?P<old>.+?)"
    r"\s+thành\s*:?\s+(?P<new>.+)$",
    re.I,
)
GENERAL_NAMED = re.compile(rf"^{_VERB}\s+(?P<old>.+)$", re.I)
# A clause headed by the new village: "Thôn Lạng Côn Gồm toàn bộ diện tích tự nhiên, số hộ gia
# đình của thôn Lạng Côn Hà và thôn Lạng Côn Hải."
GENERAL_HEADED = re.compile(
    rf"^(?P<new>(?:{VILLAGE_TYPES})\s+.+?)\s+gồm\s*:?\s+"
    r"(?P<old>(?:toàn bộ|nguyên trạng|một phần|phần còn lại)\s.+)$",
    re.I,
)
# "thành lập thôn mới là thôn Tân Hồng": the name follows "mới là".
NEW_IS = re.compile(rf"^(?P<type>{VILLAGE_TYPES})\s+mới,?\s+(?:là|:)\s*(?P<name>.+)$", re.I)
# A clause that rearranges villages, reported when it is not read.
UNREAD = re.compile(
    r"^(?:Thành lập|Sắp xếp,? (?:hợp nhất|sáp nhập|nhập|t[ổô] chức lại)|Tổ chức lại|Giữ nguyên|"
    rf"Đổi tên|Nhập|Sáp nhập|Hợp nhất|Sắp xếp(?=\s+(?:toàn bộ\s+)?(?:{VILLAGE_TYPES})\s))\s|"
    rf"^(?:{VILLAGE_TYPES})\s[^.]{{1,40}}?\sgồm\s+(?:toàn bộ|nguyên trạng|một phần)\s",
    re.IGNORECASE,
)
# "Giữ nguyên xóm 1 (gồm 460 hộ và 1.732 nhân khẩu), nhưng đổi tên xóm thành thôn theo quy định
# Tên gọi mới: thôn Lục Thuỷ."
KEEP_RENAMED = re.compile(
    r"^Giữ nguyên\s+(?P<old>.+?),?\s+nhưng đổi tên\b.*?Tên gọi(?: mới)?\s*:\s*(?P<new>[^.;]+)",
    re.I,
)
GENERAL_KEEP = re.compile(
    r"^Giữ nguyên(?:\s+(?:hiện trạng|nguyên trạng|trạng|toàn bộ))*"
    r"(?:,?\s+không\s+(?:thực hiện\s+)?sắp xếp)?(?:\s+đối với)?\s+(?P<list>.+)$",
    re.I,
)
# Words of a sentence, not of a village name.
NOT_NAME = re.compile(
    r"(?<!\w)(?:đã|được|theo|gồm|thuộc|của|là|có|khi|hộ|khẩu|người|ha|(?-i:và)|với|"
    r"diện tích|dân số|quy mô|sắp xếp|(?-i:[Tt]hành lập)|tiêu chuẩn|quy định|lý do|đảm bảo|bảo đảm|"
    # "và", "vào", "thành lập" in lower case only: "thôn Đồng Vào", "tiểu khu Nà Và", "xóm Thành
    # Lập" are names
    r"t[ổô] chức|trong đó|(?-i:vào))(?!\w)|^(?:phường|xã|thị trấn)(?!\w)",
    re.IGNORECASE,
)
# Clauses that found a body other than a village: "Thành lập Chi bộ thôn ...", "Thành lập Tổ
# công tác ...".
NOT_VILLAGE = re.compile(
    r"^Thành lập\s+(?:các\s+)?(?:Chi bộ|Đảng bộ|Tổ (?:công tác|phát|lấy|giúp|thẩm|biên)|"
    r"Hội đồng|Ban|Đoàn|và hoạt động)",
    re.IGNORECASE,
)
TYPE_ONLY = re.compile(rf"^(?:(?:01|một)\s+)?(?P<type>{VILLAGE_TYPES})(?:\s+mới)?$", re.I)


HEADING = re.compile(
    rf"^(?:{VILLAGE_TYPES})\s+[^:.;]{{1,40}}:\s*(?=(?:Sắp xếp|Sáp nhập|Nhập|Hợp nhất|Thành lập|"
    r"Đổi tên|Tổ chức lại|Giữ nguyên)\s)",
    re.IGNORECASE,
)


def general_sentence(clause: str) -> str:
    """The clause up to its first sub-point ("a) Về đặc điểm"), "Sau sắp xếp", a list line
    ("- Ranh giới") or a full stop before a capitalised word, keeping "Tên gọi ..." that follows
    a full stop. A heading of the new village before the verb ("Thôn Chè Cọ: Sáp nhập ...") is
    left out."""
    clause = HEADING.sub("", clause)
    cuts = [len(clause)]
    # a sub-point, not the end of a note: "xóm 1 (trừ 10 hộ nhập vào xóm Lam Sơn 2) và ..."
    for match in re.finditer(r"\s+(?:[a-zđ]|\d)\)\s", clause):
        before = clause[: match.start()]
        if before.count("(") <= before.count(")"):
            cuts.append(match.start())
            break
    for pattern in (
        r"\s+[a-zđ],\s+(?=[A-ZĐ])",
        r"[.,]?\s+Sau (?:khi )?(?:sắp xếp|sáp nhập)",
        r"\s+Trong đó\b",
        r"\s+Số lượng cử tri",
        r"\s+-\s+(?:Ranh giới|Địa điểm|Phía|Vị trí|Quy mô|Diện tích|Số hộ|Nhà|Tên gọi|Nơi)",
        r"\s+(?:Số hộ|Số lượng|Tổng số hộ)\s",
        r",\s*số (?:hộ(?: gia đình)?|nhân khẩu)\s*:",
    ):
        if match := re.search(pattern, clause):
            cuts.append(match.start())
    # the word after a full stop is looked at, not taken: "nhân khẩu. khẩu. Vị trí địa lý"
    for match in re.finditer(r"\.\s*(?=([^\W\d]\S*))", clause):
        if match.group(1)[0].isupper() and not match.group(1).lower().startswith("tên"):
            cuts.append(match.start())
            break
    sentence = clause[: min(cuts)]
    # A name given in a sub-point: "... thành thôn mới a, Về đặc điểm ...: - Tên gọi của thôn sau
    # khi sáp nhập là: Thôn An Tập.", or after a sentence without "thành": "Sáp nhập Thôn 9 và Thôn
    # 10 Sau sáp nhập có 431 hộ dân, diện tích 368,62 ha. Lấy tên thôn mới là Thôn Phúc Thuận"
    later = re.search(
        r"(?:Tên gọi|Lấy tên|được đặt tên)[^.:;]{0,60}?(?:\slà|:)\s*:?\s*[^.;]+",
        clause[len(sentence) :],
    )
    # "... thành thôn mới, cụ thể như sau: a) Tên gọi và quy mô thôn sau sắp xếp - Tên gọi xóm
    # mới: Thôn Nam Thiện."
    open_end = re.search(r"\smới(?:,?\s+(?:cụ thể|dự kiến))?(?:\s+như sau)?\W*$", sentence) or (
        re.match(r"(?:Sáp nhập|Nhập|Hợp nhất|Sắp xếp)\s", sentence)
        and not re.search(r"\sthành\s", sentence)
    )
    if later and open_end and not NAME_AT.search(sentence):
        sentence += ", " + later.group()
    return sentence


def clean_name(text: str) -> str:
    text = re.sub(r"\(\s*cũ\s*\)|[“”\"()]", " ", text)
    text = re.sub(r"\s+cũ$", "", text.strip(" .;,:-_|"))
    return re.sub(r"\s+", " ", text).strip(" .;,:-_|")


def general_name(text: str) -> bool:
    words = len(text.split())
    odd = re.search(r"[^\w\s'\u2013-]", text)  # ":", "%", "|", "°" and other marks of a sentence
    # OCR debris after a number: "Khu phố 8 Œ", "Khu phố 9 ạ"
    odd = odd or re.search(r"\d\s+(?![A-Z]\b)\w$", text)
    # a name starts with a capital letter or a number ("Thôn 3", "tổ dân phố số 2"): "đổi", "bộ",
    # "lấy tên thôn Phượng Khê" are words of a sentence or of an OCR error; OCR also reads a
    # capital as a small letter in a name of two words ("tổ dân phố lạc Tiền")
    two_words = (
        words == 2
        and text.split()[1][:1].isupper()
        and not re.search(rf"(?<!\w)(?:{VILLAGE_TYPES})(?!\w)", text, re.IGNORECASE)
    )
    lower = text[:1].islower() and not re.match(r"số\s*\d", text) and not two_words
    return 0 < words <= 6 and not NOT_NAME.search(text) and not odd and not lower


# Households of a village are a part of it: "77 hộ gia đình của thôn Tổng Ngay", "86 hộ thôn Nà
# Cốc"; not after "toàn bộ (một phần) diện tích ..." ("toàn bộ diện tích tự nhiên và 559 hộ gia
# đình của ấp Thị Tứ") nor in "cụm dân cư gồm 267 hộ gia đình thuộc Khối 2", which is read as a
# part already.
HOUSEHOLDS_OF = re.compile(
    r"(?<![\w.,/])(?<!gồm )[\d.,]+\s*hộ(?:\s+gia đình|\s+dân)?\s+(?:(?:của|thuộc)\s+)?"
    rf"(?=(?:một phần\s+)?(?:{VILLAGE_TYPES})\s)",
    re.IGNORECASE,
)


SUBDIVISION = re.compile(
    rf"(?<!\w)(?:{VILLAGE_TYPES})\s+(?:(?!\s(?:và|với|cùng)\s)[^,;()])+?\s*"
    rf"\(\s*(?P<of>(?:{VILLAGE_TYPES})\s+[^()]+?)\s*\)",
    re.IGNORECASE,
)


EXCEPT = re.compile(
    rf"(?<!\w)(?:toàn bộ\s+)?(?P<unit>(?:{VILLAGE_TYPES})\s+"
    rf"(?:(?!(?<!\w)(?:{VILLAGE_TYPES}|trên|và|với)\s)[^,;()])+?)\s*\(\s*trừ\s[^()]*\)",
    re.IGNORECASE,
)


def households_as_part(text: str) -> str:
    def part(match: re.Match[str]) -> str:
        before = text[: match.start()]
        lead = list(re.finditer(r"toàn bộ|một phần|phần còn lại|phần lớn", before, re.I))
        since = before[lead[-1].start() :] if lead else ""
        if (
            lead
            and ";" not in since
            and not re.search(rf"(?<!\w)(?:{VILLAGE_TYPES})\s", since, re.I)
        ):
            return match.group()
        return "một phần "

    def within(match: re.Match[str]) -> str:
        if re.search(r"(?<!\w)cũ(?!\w)", match.group("of")):  # a former name
            return match.group()
        return f"một phần {match.group('of')}"

    # "xóm Chằm Rọn (thôn Việt An)": a hamlet of a village is a part of the village; "29 hộ chòm
    # xóm Lũng Mò (xóm Mò Nhàn)": "chòm xóm" is a hamlet
    text = re.sub(r"(?<!\w)chòm\s+(?=xóm(?!\w))", "", text, flags=re.IGNORECASE)
    # "xóm 1 (trừ 10 hộ nhập vào xóm Lam Sơn 2)": the rest of the village goes elsewhere
    text = EXCEPT.sub(r"một phần \g<unit>", text)
    text = SUBDIVISION.sub(within, text)
    return HOUSEHOLDS_OF.sub(part, text)


# A village named with the commune it belonged to before 2025: "Khu phố 3, Phường 5 cũ", also
# a numbered village without the type of the commune ("thôn 2, Xuân Du cũ", "khu phố 1 và khu
# phố 3 (Vĩnh Lợi cũ)", where OCR reads "cũ" as "cð", "cỡ", "cñ" or "cØ"). "(thuộc thôn Bản
# Chang cũ)" names a former village and stays readable.
FORMER_COMMUNE = re.compile(
    r"[,(]\s*(?:phường|xã|thị trấn)\s+[^,;()]{1,25}?\s+(?:cũ|trước đây)(?!\w)|"
    r"(?<!\w)(?:thôn|xóm|tổ(?: dân phố)?|khu phố|khu|ấp|bản)\s+(?:số\s*)?\d+\s*[,(]\s*"
    r"(?!(?:thôn|xóm|làng|ấp|bản|tổ|khu|cụm|thuộc)\b)[^\s,;()][^,;()]{0,24}?\s+"
    r"(?:cũ|c[ðỡñØ]|trước đây)(?!\w)",
    re.IGNORECASE,
)


def old_units(text: str) -> list[tuple[str, str, str]] | None:
    """(type, name, action) of each old village in a list, or None when an item is not a
    village name."""
    text = re.sub(
        # "sắp nhập" is a misspelling of "sáp nhập" in some documents
        r"^(?:(?:sắp xếp|t[ổôo] chức(?: lại)?|điều chỉnh|sáp nhập|sắp nhập|nhập|hợp nhất)[,:\s]+)+",
        "",
        text.strip(" .;,"),
        flags=re.I,
    )
    # "03 thôn: Thôn Cam Đông", "04 thôn gồm: Tân Xuyên", "các thôn: Nam Nhe", "10 thôn, làng
    # gồm: Thôn 12, làng Hăng Ring"
    text = re.sub(
        rf"(?<!\w)(?:\d+\s+)?({VILLAGE_TYPES})(?:\s*,\s*(?:{VILLAGE_TYPES}))*,?(?:\s+gồm)?\s*:\s*",
        r"\1 ",
        text,
        flags=re.I,
    )
    out: list[tuple[str, str, str]] = []
    current = ""
    # "một phần ... của tổ 3, tổ 5, toàn bộ ... của tổ 7": whether "một phần" also covers the
    # next village after a comma is not certain, so such a list is not read; after "một phần ...
    # của các thôn: Ái Quốc, Quang Trung" it covers every village of the list.
    after_part, spread, separator = False, False, ""
    # "Khu phố 5, Phường 2 cũ (295 hộ) một phần Khu phố 3": a list item without a separator
    # before its lead, after the end of a name (a number or a capitalised word)
    text = re.sub(
        r"(\w+)\s+(?=(?:toàn bộ|một phần|phần còn lại|phần lớn)\s)",
        lambda m: m[1] + ("; " if m[1][0].isdigit() or m[1][0].isupper() else " "),
        text,
    )
    pieces = re.split(r"(\s*;\s*|,?\s+(?:với|và|cùng)\s+|,\s*)", text)
    for index, item in enumerate(pieces):
        if index % 2:
            separator = item
            continue
        item = item.strip(" .:-")
        if not item:
            continue
        action = "merged"
        led = plural = False
        while True:
            lead = re.match(
                r"^(?:(?P<whole>toàn bộ|nguyên trạng|toàn)|"
                r"(?P<part>một phần|[1Il] phần|một phân|phần còn lại|phần lớn|thuộc)|của|từ|các|"
                r"những|tách|giữ nguyên|"
                r"\d+)(?:\s+bộ)?\s+",
                item,
                re.I,
            )
            if not lead:
                break
            # "toàn bộ hộ gia đình, nhân khẩu thuộc xóm Túng Kít": "thuộc" after "toàn bộ" is whole
            whole_before = led and action == "merged"
            if lead.group("part") and not (whole_before and lead.group("part") == "thuộc"):
                action = "split_partial"
            led = led or bool(lead.group("part") or lead.group("whole"))
            plural = plural or lead.group().strip().lower() in ("các", "những")
            item = item[lead.end() :]
        if re.match(r"^(?:phường|xã|thị trấn)(?!\w)", item, re.I):
            continue  # "Khu phố 1, Phường 5 cũ": the former commune of the village before
        if spread and not led:
            action = "split_partial"
        elif after_part and not led and separator.strip() == ",":
            return None
        if led:
            spread = action == "split_partial" and plural
        after_part = action == "split_partial" and led
        part = re.match(r"^(?:cụm|khu) dân cư\b.*?(?<!\w)(?:thuộc|của)\s+(?P<u>.+)$", item, re.I)
        if part:
            action, item = "split_partial", part.group("u")
        kind, name = unit(clean_name(item), current)
        name = clean_name(name)
        if not kind or not general_name(name):
            return None
        current = kind
        out.append((kind, name, action))
    return out or None


def read_general(sentence: str) -> list[tuple[str, str, str, str, str]] | None:
    """(action, new_type, new_name, old_type, old_name) rows of a clause read with the general
    grammar, or None when it does not read."""
    text = NOTE.sub(" ", MEASURE.sub(" ", households_as_part(sentence)))
    text = re.sub(r"\s+", " ", text).strip(" .;,")
    # "toàn bộ diện tích tự nhiên (103 ha), quy mô hộ gia đình (295 hộ) của thôn Phương Khê"
    text = re.sub(r"(?:\s*,)+\s+(?=của\s)", " ", text)
    text = re.sub(r"(toàn bộ|một phần|phần còn lại|phần lớn)(?:\s*,)+\s+", r"\1 ", text)
    # "phần còn lại của thôn Quyết Thắng sau khi sắp xếp theo quy định tại khoản 5 Điều này thành
    # thôn mới": the reference names no village
    text = re.sub(
        r"\s+sau khi sắp xếp theo quy định(?:\s+tại\s+khoản\s+\S+(?:\s+Điều này)?)?", "", text
    )
    # "Sáp nhập thôn Lân Pán, thôn Nà Yêu, thôn Mỏ Pia, đổi tên thành thôn mới là thôn Tân Lập"
    if not text.startswith("Đổi tên"):
        text = re.sub(r",?\s+đổi tên\s+thành\s+", " thành ", text)
    # "khu vực 2, khu vực 3: lấy tên thành khu vực 2", "Đổi tên khu vực 8: thành khu vực 5"
    text = re.sub(r"\s*:\s*(?:(?:lấy|đổi) tên\s+)?thành\s+", " thành ", text)
    # "Giữ nguyên trạng thôn Hòa Đại (1.039 hộ); đổi tên thôn Hòa Đại thành thôn Cát Hiệp."
    if (
        kept := re.match(
            r"^Giữ nguyên(?:\s+(?:trạng|nguyên trạng|hiện trạng))?\s+([^;]+?)\s*;"
            r"\s*(đổi tên\s+(.+))$",
            text,
            re.I,
        )
    ) and kept.group(3).lower().startswith(kept.group(1).lower() + " thành "):
        text = "Đổi tên " + kept.group(3)
    if match := GENERAL_RENAME.match(text):
        (old_type, old_name), (new_type, new_name) = (
            unit(match.group("old")),
            unit(match.group("new")),
        )
        old_name, new_name = clean_name(old_name), clean_name(new_name)
        if not (old_type and new_type and general_name(old_name) and general_name(new_name)):
            return None
        return [("renamed", new_type, new_name, old_type, old_name)]
    if match := KEEP_RENAMED.match(text):
        olds = old_units(match.group("old"))
        new_type, new_name = unit(clean_name(match.group("new")))
        new_name = clean_name(new_name)
        if not olds or len(olds) > 1 or not new_type or not general_name(new_name):
            return None
        return [("renamed", new_type, new_name, olds[0][0], olds[0][1])]
    if match := GENERAL_KEEP.match(text):
        kept = re.sub(
            r",?\s*(?:(?:giữ nguyên\s+|đặt\s+)?tên(?: gọi)?|"
            r"do\s+(?:đã|đạt|chưa|bảo đảm|đảm bảo)|trên cơ sở)\b.*$",
            "",
            match.group("list"),
        )
        olds = old_units(kept)
        if olds is None:
            return None
        return [("unchanged", t, n, t, n) for t, n, _ in olds]
    named, mid = "", ""
    if at := NAME_AT.search(text):
        # the name ends before what follows it: "thôn Đông Phi. 85,33% quy mô số hộ ...",
        # "thôn Thanh Quang, số hộ gia đình: 1.133 hộ", "Ba Chùa Phía Tây giáp: Thôn Gò Ghềm"
        name = re.split(
            r"\.\s|,\s*(?:số hộ|số nhân|diện tích|quy mô|xã|phường|thị trấn)\s|\s+Phía\s",
            at.group("name"),
        )[0]
        named, mid, text = clean_name(name), at.group("mid"), text[: at.start()]
        text = text.strip(" .;,")
    into = ""
    if match := GENERAL_FOUND.match(text):
        new, old = (
            re.sub(r"\s+thuộc\s+(?:xã|phường|thị trấn)\s.*$", "", match.group("new")),
            match.group("old"),
        )
        old = re.sub(rf",?\s*(?:thành\s+)?(?:{VILLAGE_TYPES})\s+mới$", "", old, flags=re.I)
        # "Thành lập trên cơ sở sáp nhập toàn bộ thôn Vũ Ngoại vào thôn Vũ Nội"
        if joined := re.match(r"^(?P<old>.+?)\s+(?:nhập\s+)?vào\s+(?P<into>.+)$", old, re.I):
            old, into = joined.group("old"), joined.group("into")
    elif match := GENERAL_INTO.match(text):
        new, old, into = match.group("new") or "", match.group("old"), match.group("into")
    elif (match := GENERAL_MERGE.match(text)) or (match := GENERAL_HEADED.match(text)):
        new, old = match.group("new"), match.group("old")
    elif named and (match := GENERAL_NAMED.match(text)):
        new, old = "", match.group("old")
    else:
        return None
    if not named and (match := NEW_IS.match(clean_name(new))):
        named, new = clean_name(match.group("name")), match.group("type")
    olds = old_units(old + (f", toàn bộ {into}" if into else ""))
    if olds is None:
        return None
    new = clean_name(new)
    type_only = TYPE_ONLY.match(new) or TYPE_ONLY.match(clean_name(mid).removeprefix("của "))
    if named:
        new_type, new_name = unit(named, type_only.group("type").lower() if type_only else "")
    elif new and not TYPE_ONLY.match(new):
        new_type, new_name = unit(new)
    elif into:
        new_type, new_name = olds[-1][:2]
    else:
        return None
    if not new_type and named:  # "dự kiến tên gọi là Tuy Lai": the type of the old villages
        types = {t for t, _, _ in olds}
        new_type = types.pop() if len(types) == 1 else ""
    new_name = clean_name(re.sub(r"^mới\s+(?=\S)", "", new_name))
    if not new_type or not general_name(new_name):
        return None
    if len(olds) == 1 and olds[0][2] == "merged":  # one whole village under a new name
        t, n, _ = olds[0]
        same = (t, n.lower()) == (new_type, new_name.lower())
        return [("unchanged" if same else "renamed", new_type, new_name, t, n)]
    return [(action, new_type, new_name, t, n) for t, n, action in olds]


def ocr_pdf(path: Path) -> str:
    """OCR a scanned PDF page by page with Tesseract (vie), caching the text next to it."""
    cache = path.with_suffix(".ocr.txt")
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    texts = []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["pdftoppm", "-r", "300", "-gray", "-png", str(path), f"{tmp}/p"], check=True
        )
        for image in sorted(Path(tmp).glob("p*.png")):
            result = subprocess.run(
                ["tesseract", str(image), "-", "-l", "vie", "--psm", "4"],
                capture_output=True,
                text=True,
                check=True,
            )
            texts.append(result.stdout)
    text = unicodedata.normalize("NFC", "\n".join(texts))
    cache.write_text(text, encoding="utf-8")
    return text


# Pages larger than A2 (in points) are drawings, such as an A0 map of the villages drawn in
# AutoCAD; laying one out takes several GB of memory and gives no text of a resolution.
DRAWING_AREA = 1191 * 1684


def read_text(path: Path, ocr: bool = True) -> tuple[str, bool]:
    """Text of a document and whether it came from OCR. A .docx is read from its XML and a .doc
    with antiword, one line per paragraph; a table row gives one line per cell."""
    if path.suffix.lower() == ".doc":
        result = subprocess.run(
            ["antiword", "-m", "UTF-8.txt", "-w", "0", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:  # not a Word 97-2003 file despite the name
            return "", False
        lines = []
        for line in result.stdout.splitlines():
            if line.lstrip().startswith("|"):
                lines.extend(cell.strip() for cell in line.strip().strip("|").split("|"))
            else:
                lines.append(line)
        return unicodedata.normalize("NFC", "\n".join(lines)), False
    if path.suffix.lower() == ".docx":
        try:
            with zipfile.ZipFile(path) as docx:
                xml = docx.read("word/document.xml").decode("utf-8")
        except (zipfile.BadZipFile, KeyError):  # not a DOCX despite the name
            return "", False
        paragraphs = [
            "".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", p))
            for p in re.findall(r"<w:p[\s>].*?</w:p>", xml, re.DOTALL)
        ]
        return unicodedata.normalize("NFC", "\n".join(paragraphs)), False
    if path.suffix.lower() != ".pdf":
        return "", False
    try:
        pages: list[str] = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                if page.width * page.height > DRAWING_AREA:  # a map, not text: GBs to lay out
                    continue
                pages.append(page.extract_text() or "")
                page.close()  # frees the parsed layout of the page, kept until then
    except PdfminerException:  # not a PDF despite the name
        return "", False
    if sum(len(p.strip()) for p in pages) >= SCAN_THRESHOLD * len(pages):
        return unicodedata.normalize("NFC", "\n".join(pages)), False
    return (ocr_pdf(path), True) if ocr else ("", True)


def clauses(text: str) -> list[tuple[str, str, str]]:
    """(number, marker, text) of each clause. Besides numbered clauses, a point "(1) Thành lập
    ..." and a list line that starts with a rearranging verb ("- Sáp nhập Tổ dân phố 1 và ...")
    are clauses of their own, numbered under the clause they follow."""
    found: list[list[str]] = []
    parent, lines = "", 0
    for line in text.splitlines():
        line = line.strip()
        if line.isdigit():  # page number
            continue
        if match := CLAUSE.match(line):
            parent, lines = match.group("num"), 0
            found.append([parent, f"{parent}.", match.group("text")])
        elif match := POINT.match(line):
            number = f"{parent} ({match.group('num')})".strip()
            found.append([number, f"({match.group('num')})", match.group("text")])
        elif parent and (match := LETTER.match(line)):
            number = f"{parent}, điểm {match.group('letter').lower()}"
            found.append([number, f"{match.group('letter')})", match.group("text")])
        elif match := LIST_LINE.match(line):
            lines += 1
            number = f"{parent}, gạch đầu dòng {lines}" if parent else f"gạch đầu dòng {lines}"
            found.append([number, "-", match.group("text")])
        elif found and line and not re.match(r"^(Điều \d+|[IVX]+\.|-(?!\s*Tên gọi)|\+)", line):
            found[-1][2] += " " + line
        elif found and re.match(r"^(Điều \d+|[IVX]+\.)", line):
            parent, lines = "", 0
            found.append(["", "", ""])
    return [(n, m, re.sub(r"\s+", " ", t)) for n, m, t in found if n]


def plain(text: str) -> str:
    """Upper case without diacritics, so that OCR accent errors ("QUYÉT") still match."""
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").upper()


def kind_of(text: str) -> str:
    """A resolution has the title NGHỊ QUYẾT and its own "QUYẾT NGHỊ:" section; a plan or a
    notice that only cites a resolution ("Căn cứ Nghị quyết số ...") is not one."""
    head = plain(text[:1500])
    body = plain(text)
    # The title line, or the number line "Số: 14/NQ-HĐND" (not a cited "Nghị quyết số ...").
    titled = re.search(r"^\W*NGHI QUYET\W*$", head, re.MULTILINE) or re.search(
        r"^\W*SO\b[^\n]*/\s*NQ\s*-\s*HDND", head, re.MULTILINE
    )
    # A plan titled before any resolution title: "DỰ THẢO\nPHƯƠNG ÁN\nSẮP XẾP TỔ DÂN PHỐ ..."
    plan_title = re.search(r"^\W*(?:PHUONG AN|DE AN|TO TRINH)\b", head, re.MULTILINE)
    if plan_title and (not titled or plan_title.start() < titled.start()):
        titled = None
    # A draft resolution ("DỰ THẢO" above "NGHỊ QUYẾT", "Số: _/NQ-HĐND") is not adopted yet.
    draft = re.search(r"^\W*DU THAO\W*$", head, re.MULTILINE)
    if titled and draft:
        return "plan"
    if titled and ("HOI DONG NHAN DAN" in head or "HDND" in head) and "QUYET NGHI" in body:
        return "resolution"
    if any(word in head for word in ("PHUONG AN", "DE AN", "TO TRINH")):
        return "plan"
    return "other"


def dates(text: str) -> tuple[str, str]:
    """(adopted, effective) dates, ISO; "" when not stated. The effective date is written
    "có hiệu lực thi hành kể từ ngày 01 tháng 7 năm 2026", "... từ ngày 01/7/2026", or "...
    từ ngày (được Hội đồng nhân dân xã) thông qua" / "từ ngày ký", which is the adopted date
    (OCR also reads "kể" as "kế", "kê", "kề")."""
    day = r"(\d{1,2})\s*(?:tháng\s*|/)(\d{1,2})\s*(?:năm\s*|/)(\d{4})"
    adopted = re.search(rf"thông qua ngày {day}", text)
    since = r"hiệu\s+lực(?:\s+thi\s+hành)?(?:\s+k[ểếêề])?\s+từ\s+ngày\s+"
    effective = re.search(since + day, text)

    def iso(m: re.Match[str] | None) -> str:
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else ""

    if not effective and re.search(since + r"(?:được\s+)?(?:[^.;]{0,80}?thông\s+qua|ký)", text):
        return iso(adopted), iso(adopted)
    return iso(adopted), iso(effective)


def article_1(text: str) -> str:
    """Text of Điều 1 (up to Điều 2), located on the text without diacritics so that OCR
    accent errors do not hide it. Plain text keeps the same length as the original."""
    flat = plain(text)
    start = re.search(r"DIEU\s*1\b", flat)
    if not start:
        return text
    end = re.search(r"DIEU\s*2\b", flat[start.end() :])
    return text[start.start() : start.end() + end.start() if end else len(text)]


# An article after Điều 1 that rearranges villages itself: "Điều 2. Đổi tên Khu phố 11, phường
# Nam Đông Hà thành Tổ dân phố 5, phường Nam Đông Hà (896 hộ).", "Điều 2. Quyết định đổi tên thôn
# ...", "Điều 2. Thông qua việc đổi tên 04 tổ dân phố ..., cụ thể như sau: 1. Đổi tên ...".
LATER_ARTICLE = re.compile(
    r"^(?:Quyết định\s+|Thông qua việc\s+)?"
    r"(?P<text>(?:đổi tên|thành lập|sáp nhập|giữ nguyên)\s.*)$",
    re.IGNORECASE | re.DOTALL,
)


def later_articles(text: str) -> list[tuple[str, str]]:
    """(number, text) of the articles after Điều 1 that rearrange villages, the text without the
    "Điều N." heading and its "Quyết định" or "Thông qua việc"."""
    flat = plain(text)
    heads = list(re.finditer(r"(?m)^\s*DIEU\s*(\d+)\s*\.?\s*", flat))
    found = []
    for head, after in zip(heads, [*heads[1:], None], strict=False):
        if head.group(1) == "1":
            continue
        body = text[head.end() : after.start() if after else len(text)].strip()
        if match := LATER_ARTICLE.match(body):
            found.append((head.group(1), match.group("text")))
    return found


def parse_document(text: str, base: dict[str, str], kind: str = "") -> tuple[list[Row], list[str]]:
    kind = kind or kind_of(text)
    adopted, effective = dates(text)
    rows: list[Row] = []
    unread: list[str] = []
    body = article_1(text) if kind == "resolution" else text
    items = clauses(body)
    for article, rest in later_articles(text) if kind == "resolution" else []:
        # the commune itself written after a village: "Khu phố 11, phường Nam Đông Hà"
        if name := base.get("commune_name", ""):
            here = rf",\s*(?:phường|xã|thị trấn)\s+{re.escape(name)}(?!\s+cũ)(?!\w)"
            rest = re.sub(here, "", rest, flags=re.IGNORECASE)
        numbered = [(f"Điều {article}, khoản {n}", m, c) for n, m, c in clauses(rest)]
        items += numbered or [(f"Điều {article}", f"Điều {article}.", re.sub(r"\s+", " ", rest))]
    for number, marker, clause in items:
        common = dict(base, evidence=kind, adopted=adopted, effective=effective, clause=number)
        source = f"{marker} {clause}"
        clause = tag_former(clause)
        # the type written twice in the document: "nhập toàn bộ tổ dân phố tổ dân phố Kim Hòa"
        clause = re.sub(rf"(?<!\w)({VILLAGE_TYPES})\s+\1(?!\w)", r"\1", clause)
        # the commune itself after the new village: "thành khu vực 5, phường Long Mỹ, thành phố
        # Cần Thơ."
        if name := base.get("commune_name", ""):
            here = (
                rf",\s*(?:phường|xã|thị trấn|đặc khu)\s+{re.escape(name)}(?!\s+cũ)(?!\w)"
                r"(?:,\s*(?:thành phố|tỉnh)\s+[^,.;]+)?"
            )
            clause = re.sub(here, "", clause, flags=re.IGNORECASE)
        sentence = NOTE.sub("", COUNTS.sub("", households_as_part(first_sentence(clause))))
        start = len(rows)
        if match := FOUND.match(sentence):
            new_type, new_name = unit(match.group("new"))
            old = match.group("old")
            whole = [(t, n, "merged") for t, n in units(PART.sub("", old))]
            part = [(*unit(m.group("unit")), "split_partial") for m in PART.finditer(old)]
            for old_type, old_name, action in whole + part:
                rows.append(
                    Row(
                        **common,
                        action=action,
                        new_type=new_type,
                        new_name=new_name,
                        old_type=old_type,
                        old_name=old_name,
                        source_text=source,
                    )
                )
        elif (match := KEEP.match(sentence)) and not KEEP_RENAMED.match(clause):
            for old_type, old_name in units(match.group("list")):
                rows.append(
                    Row(
                        **common,
                        action="unchanged",
                        new_type=old_type,
                        new_name=old_name,
                        old_type=old_type,
                        old_name=old_name,
                        source_text=source,
                    )
                )
        elif match := RENAME.match(sentence):
            new_type, new_name = unit(match.group("new"))
            old_type, old_name = unit(match.group("old"))
            rows.append(
                Row(
                    **common,
                    action="renamed",
                    new_type=new_type,
                    new_name=new_name,
                    old_type=old_type,
                    old_name=old_name,
                    source_text=source,
                )
            )
        elif kind == "plan" and (match := PLAN.match(clause)):
            new_type, new_name = unit(match.group("new"))
            for old_type, old_name in units(match.group("old")):
                rows.append(
                    Row(
                        **common,
                        action="merged",
                        new_type=new_type,
                        new_name=new_name,
                        old_type=old_type,
                        old_name=old_name,
                        source_text=source,
                    )
                )
        if FORMER_COMMUNE.search(clause) or any(FORMER_MARK in r.new_name for r in rows[start:]):
            # "khu phố 1 và khu phố 3 (Vĩnh Lợi cũ)": which villages the former commune is of
            # is not certain; a new village is of the 2025 commune.
            del rows[start:]
            unread.append(source)
            continue
        named = [n for r in rows[start:] for n in (r.old_name, r.new_name)]
        if not all(map(general_name, named)):  # a sentence read as a name: try the grammar
            del rows[start:]
        if len(rows) > start:
            continue
        if general := read_general(general_sentence(clause)):
            for action, new_type, new_name, old_type, old_name in general:
                rows.append(
                    Row(
                        **common,
                        action=action,
                        new_type=new_type,
                        new_name=new_name,
                        old_type=old_type,
                        old_name=old_name,
                        source_text=source,
                    )
                )
        elif UNREAD.match(HEADING.sub("", clause)) and not NOT_VILLAGE.match(clause):
            unread.append(source)
    untag_former(rows)
    return rows, unread


def split_repeated(rows: list[Row]) -> None:
    """A village merged whole into two new villages of one document is a part of each: "3. Sáp
    nhập thôn Cầu Hin và thôn Đon Úy (42 hộ gia đình) ...", "4. Sáp nhập thôn Nam Hương I, thôn
    Nam Hương II và thôn Đon Úy (96 hộ gia đình) ..."."""
    new_of: dict[tuple[str, str, str], set[tuple[str, str]]] = {}
    for r in rows:
        if r.action == "merged":
            old = (r.evidence, r.old_type, r.old_name.lower(), r.old_commune.lower())
            new_of.setdefault(old, set()).add((r.new_type, r.new_name.lower()))
    for r in rows:
        # "nhập toàn bộ xóm Trong" in two clauses names two villages of the same name
        if (
            r.action == "merged"
            and len(new_of[(r.evidence, r.old_type, r.old_name.lower(), r.old_commune.lower())]) > 1
            and not re.search(r"toàn\s+bộ", r.source_text, re.I)
        ):
            r.action = "split_partial"


# Appendix of a resolution whose Điều 1 refers to it: "(Chi tiết tại Phụ lục kèm theo Nghị quyết
# này)", "(có danh sách cụ thể kèm theo)".
APPENDIX_REF = re.compile(r"phụ lục|kèm theo", re.IGNORECASE)
# A table cell that says how a new village is formed.
VERB_CELL = re.compile(
    r"^(?:Sắp xếp|Sáp nhập|Nhập|Hợp nhất|Thành lập|Hình thành|Tổ chức lại|Giữ nguyên|Đổi tên)"
    r"(?!\w)",
    re.IGNORECASE,
)


def pdf_tables(path: Path) -> list[list[list[str]]]:
    """Tables of a PDF with text, each cell on one line ("" for an empty or merged cell)."""
    if path.suffix.lower() != ".pdf":
        return []
    tables: list[list[list[str]]] = []
    try:
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                if page.width * page.height > DRAWING_AREA:
                    continue
                for table in page.extract_tables():
                    tables.append(
                        [
                            [
                                unicodedata.normalize("NFC", re.sub(r"\s+", " ", c or "")).strip()
                                for c in row
                            ]
                            for row in table
                        ]
                    )
                page.close()
    except PdfminerException:
        return []
    return tables


def table_clauses(tables: list[list[list[str]]]) -> list[tuple[str, str, str, str]]:
    """(number, description, new village, label of the new village column) of each row of the
    appendix tables that give a new village with how it is formed. Two layouts are read:
      | STT | Nội dung sắp xếp, tổ chức lại tổ dân phố | Tên tổ dân phố mới | ... |
      | STT | Tên thôn sau sắp xếp | Cơ sở hình thành | ... |
    A table without a header row continues the previous one when it has as many columns."""
    out: list[list[str]] = []
    columns: tuple[int, int, int, str] | None = None
    for table in tables:
        head = 0
        while head < len(table) and not any(re.fullmatch(r"\d+", c) for c in table[head][:3]):
            head += 1
        if head == len(table):  # no numbered row: not a list of villages
            continue
        width = len(table[0])
        if head:
            labels = [" ".join(row[c] for row in table[:head]).lower() for c in range(width)]
            desc = next(
                (c for c, label in enumerate(labels) if "nội dung" in label or "cơ sở" in label),
                None,
            )
            new = None
            if desc is not None:
                after = range(desc) if "cơ sở" in labels[desc] else range(desc + 1, width)
                new = next((c for c in after if "tên" in labels[c]), None)
            columns = None
            if desc is not None and new is not None:
                label = labels[new][labels[new].find("tên") :]
                columns = (width, desc, new, label)
        if not columns or width != columns[0]:
            continue
        _, desc, new, label = columns
        for row in table[head:]:
            number = next((c for c in row[:3] if re.fullmatch(r"\d+", c)), "")
            if number and row[desc] and row[new]:
                out.append([number, row[desc], row[new], label])
            elif not number and row[desc] and out and not row[new]:
                out[-1][1] += " " + row[desc]  # a cell continued on the next page
    return [(n, d, w, label) for n, d, w, label in out if VERB_CELL.match(d)]


def table_sentence(desc: str, new: str, label: str) -> tuple[str, str]:
    """A sentence of the general grammar for one appendix row, and the name of the new village
    it must give."""
    desc = desc.strip(" .;")
    typed = new
    if not TYPE_WORD.match(new):  # "Thiên Đông" under "Tên tổ dân phố mới"
        found = re.findall(rf"(?<!\w)(?:{VILLAGE_TYPES})(?!\w)", label, re.I)
        kinds = {unit(f"{m} X")[0] for m in found}
        if len(kinds) == 1:
            typed = f"{kinds.pop()} {new}"
    name = clean_name(unit(new)[1])
    if re.match(r"Giữ nguyên(?!\w)", desc, re.I):
        named = name.lower() in desc.lower() or desc.lower() == "giữ nguyên"
        if "đổi tên" not in desc.lower() and named:
            return f"Giữ nguyên {typed}", name
        return desc, name
    if match := re.match(r"(?:Thành lập|Hình thành)\s+trên cơ sở\s+", desc, re.I):
        return f"Thành lập {typed} trên cơ sở {desc[match.end() :]}", name
    desc = re.sub(
        rf"\s+(?:để\s+)?thành(?:\s+lập)?(?:\s+(?:một|01))?(?:\s+(?:{VILLAGE_TYPES}))?(?:\s+mới)?"
        r"(?:\s+(?:có\s+)?(?:tên\s+)?gọi(?:\s+là)?)?$",
        "",
        desc,
        flags=re.I,
    )
    if re.search(r"\s(?:thành|tên)\s", desc, re.I):  # the cell names a new village itself
        return desc, name
    return f"{desc}, tên gọi là {typed}", name


def parse_tables(
    tables: list[list[list[str]]], text: str, base: dict[str, str]
) -> tuple[list[Row], list[str]]:
    """Rows of the appendix tables of a resolution; a row is read only when the grammar gives
    the new village of its own column."""
    adopted, effective = dates(text)
    rows: list[Row] = []
    unread: list[str] = []
    for number, desc, new, label in table_clauses(tables):
        sentence, name = table_sentence(desc, new, label)
        source = f"{desc} | {new}"
        general = read_general(sentence)
        if not general or any(g[2].lower() != name.lower() for g in general):
            unread.append(source)
            continue
        for action, new_type, new_name, old_type, old_name in general:
            rows.append(
                Row(
                    **base,
                    evidence="resolution",
                    adopted=adopted,
                    effective=effective,
                    clause=f"phụ lục, số thứ tự {number}",
                    action=action,
                    new_type=new_type,
                    new_name=new_name,
                    old_type=old_type,
                    old_name=old_name,
                    source_text=source,
                )
            )
    return rows, unread


def appendix(text: str) -> str:
    """Text of the appendix that follows Điều 1 ("Phụ lục" heading), or ""."""
    flat = plain(text)
    start = re.search(r"DIEU\s*1\b", flat)
    found = re.search(r"^\W*PHU LUC\b", flat[start.end() if start else 0 :], re.MULTILINE)
    if not found:
        return ""
    return text[(start.end() if start else 0) + found.start() :]


# A heading of one commune in a document of several: "53. Phường Long Bình", "27. Xã Thới
# Hưng: 08 ấp, đã đảm bảo tiêu chuẩn ...".
COMMUNE_HEADING = re.compile(
    r"^\s*\d+\.\s+(?:Phường|Xã|Đặc khu)\s+([^\n:]+?)\s*(?::[^\n]*)?$", re.M
)


def commune_sections(text: str, communes: dict[str, str]) -> list[tuple[str, str]]:
    """(commune code, text) of each commune of a document that covers several, such as the
    overall plan of a province posted on one commune's portal; [] for a document of one
    commune. communes: lower-case commune name -> code."""
    found = [
        (m.start(), communes[m.group(1).strip().lower()])
        for m in COMMUNE_HEADING.finditer(text)
        if m.group(1).strip().lower() in communes
    ]
    if len({code for _, code in found}) < 3:
        return []
    ends = [start for start, _ in found[1:]] + [len(text)]
    return [(code, text[start:end]) for (start, code), end in zip(found, ends, strict=True)]


def fix_ocr(text: str, url: str) -> str:
    """OCR text with the lines of data/audit/villages-2026-ocr.csv replaced by what the page
    image shows. A line that is no longer in the text is an error: the OCR has changed and the
    correction must be read again."""
    if not OCR_FIXES.exists():
        return text
    with OCR_FIXES.open(encoding="utf-8") as handle:
        for fix in csv.DictReader(handle):
            if fix["document_url"] != url:
                continue
            if fix["ocr"] not in text:
                raise ValueError(f"{OCR_FIXES}: not in the OCR text of {url}: {fix['ocr']}")
            text = text.replace(fix["ocr"], fix["image"])
    return text


def portal_owners(state: dict[str, dict[str, object]]) -> dict[str, str]:
    """Communes found on the portal of another commune -> the commune the portal is of ("" when
    not known). Names that differ only in their marks ("Ba Tơ", "Ba Tô") share a portal address,
    so the scan lists its documents under both; they are of the commune their text names."""
    groups: dict[str, list[str]] = defaultdict(list)
    for code, entry in state.items():
        if entry.get("base") and entry.get("documents"):
            groups[str(entry["base"])].append(code)
    owners: dict[str, str] = {}
    for codes in groups.values():
        if len(codes) < 2:
            continue
        counts = dict.fromkeys(codes, 0)
        files = {
            f["path"]: d["title"]
            for d in state[codes[0]]["documents"]  # type: ignore[attr-defined]
            for f in d["files"]
        }
        for path, title in files.items():
            text = unicodedata.normalize("NFC", title + "\n" + read_text(Path(path))[0])
            for code in codes:
                name = re.escape(unicodedata.normalize("NFC", str(state[code]["name"])))
                counts[code] += len(re.findall(rf"(?:xã|phường)\s+{name}(?!\w)", text, re.I))
        best = max(counts.values())
        winners = [c for c, n in counts.items() if n == best]
        owner = winners[0] if best and len(winners) == 1 else ""
        owners.update(dict.fromkeys(codes, owner))
    return owners


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parse_villages")
    parser.add_argument("--province", default="ninh-binh", help="province folder")
    folder = parser.parse_args(argv).province
    state = json.loads((VILLAGES_DIR / folder / "state.json").read_text(encoding="utf-8"))
    rows: list[Row] = []
    report: dict[str, dict[str, object]] = {}
    communes = {str(e["name"]).lower(): c for c, e in state.items()}
    several: set[str] = set()  # documents of several communes, read once
    owners = portal_owners(state)
    for code, entry in sorted(state.items()):
        if code in owners and owners[code] != code:  # the documents of another commune
            entry = dict(entry, documents=[])
        seen: set[str] = set()  # one file listed under several documents is read once
        info: dict[str, object] = {
            "name": entry["name"],
            "platform": entry.get("platform"),
            "documents": len(entry.get("documents", [])),
            "files": 0,
            "scanned_files": 0,
            "best_evidence": "",
            "rows": 0,
            "unread_clauses": [],
        }
        for doc in entry.get("documents", []):
            for file in doc.get("files", []):
                if file["url"] in seen:
                    continue
                seen.add(file["url"])
                info["files"] = int(info["files"]) + 1  # type: ignore[call-overload]
                text, from_ocr = read_text(Path(file["path"]))
                if from_ocr:
                    text = fix_ocr(text, file["url"])
                if from_ocr:
                    info["scanned_files"] = int(info["scanned_files"]) + 1  # type: ignore[call-overload]
                base = {
                    "commune_code": code,
                    "commune_name": entry["name"],
                    "document": doc["title"],
                    "document_url": file["url"],
                }
                parts = commune_sections(text, communes)
                if parts and file["url"] in several:
                    continue
                if parts:
                    several.add(file["url"])
                kind = kind_of(text)
                for part_code, part in parts or [(code, text)]:
                    name = str(state[part_code]["name"])
                    part_base = dict(base, commune_code=part_code, commune_name=name)
                    found, unread = parse_document(part, part_base, kind)
                    if (
                        kind == "resolution"
                        and not parts
                        and not found
                        and APPENDIX_REF.search(article_1(text))
                    ):
                        found, more = parse_tables(pdf_tables(Path(file["path"])), text, part_base)
                        if not found and (rest := appendix(text)):
                            found, more = parse_document(rest, part_base, kind)
                            for row in found:
                                row.clause = f"phụ lục, {row.clause}"
                        unread += more
                    split_repeated(found)
                    if from_ocr:
                        for row in found:
                            row.evidence += "_ocr"
                    rows += found
                    info["unread_clauses"] += unread  # type: ignore[operator]
        report[code] = info
    for row in rows:  # rows of a document of several communes go to the commune they name
        info = report[row.commune_code]
        info["rows"] = int(info["rows"]) + 1  # type: ignore[call-overload]
        if row.evidence.startswith("resolution") or not info["best_evidence"]:
            info["best_evidence"] = row.evidence
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with (PARSED_DIR / f"villages-{folder}.csv").open("w", encoding="utf-8", newline="") as h:
        writer = csv.DictWriter(h, fieldnames=list(Row.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(asdict(r) for r in rows)
    (REPORTS_DIR / f"villages-{folder}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    total = len(report)
    by = {
        k: sum(1 for r in report.values() if str(r["best_evidence"]).startswith(k))
        for k in ("resolution", "plan")
    }
    print(
        f"communes: {total}, with resolution: {by['resolution']}, plan only: {by['plan']}, "
        f"none: {total - by['resolution'] - by['plan']}, rows: {len(rows)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
