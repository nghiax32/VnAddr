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
    r"thôn|xóm|làng|t[ổôo] d[âa]n ph[ốôóo]|TDP|t[ổôo] d[âa]n cư|khu phố|khu dân cư|khu vực|"
    r"khu ph[ôóế]|tiểu khu|khu|đội|tổ|ấp|bản|khóm|khối|buôn|plei"
)
TYPE_WORD = re.compile(rf"^(?P<type>{VILLAGE_TYPES})\s+(?P<name>.+)$", re.IGNORECASE)
# OCR sometimes drops the full stop or reads it as a comma ("1 Thành lập", "7, Thành lập").
CLAUSE = re.compile(
    r"^(?P<num>\d+(?:\.\d+)*)(?:[.,]\s+|\s+(?=Thành lập|Giữ nguyên|Đổi tên))(?P<text>.*)$"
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
SPLIT_LIST = re.compile(r",\s*|\s+với\s+|\s+và\s+")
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
_AMOUNT = r"[\d.,]+\s*(?:hộ gia đình|hộ dân|hộ|nhân kh[ẩâấa]u|khẩu|người|ha|km[2²°]?|%)(?!\w)"
_MEASURE_WORD = (
    r"(?:có\s+)?(?:(?:t[ổôo]ng\s+)?số\s+(?:hộ(?:\s+gia đình)?|nhân kh[ẩâấa]u|dân)|"
    r"diện tích(?:\s+đất)?(?:\s+tự nhiên)?|"
    r"quy mô(?:\s+dân số|\s+số hộ gia đình)?|dân số|hộ gia đình|nhân khẩu|vị trí địa lý)"
    r"(?:\s+là|\s*:)?"
)
MEASURE = re.compile(
    rf"(?:\s+với)?\s*(?:{_MEASURE_WORD}|{_AMOUNT})"
    rf"(?:[\s,;:]+(?:và\s+)?(?:{_MEASURE_WORD}|{_AMOUNT}))*(?:\s+của(?!\w))?",
    re.IGNORECASE,
)
NAME_AT = re.compile(
    r"[,.]?\s*(?:và\s+)?(?:dự kiến\s+)?(?:có\s+)?(?:tên gọi|lấy tên|tên)(?!\w)(?P<mid>[^:]{0,60}?)"
    # "dự kiến tên gọi thôn Nam Am 1" has no "là", but "Tên gọi Tổ dân phố mới ...:" is not a name
    rf"(?:\s+là(?!\w)|:|(?<=gọi)(?=\s+(?:{VILLAGE_TYPES})\s)(?!\s+[^:]{{0,20}}?(?<!\w)mới(?!\w)))"
    r"\s*:?\s*(?P<name>.+)$",
    re.IGNORECASE,
)
_VERB = r"(?:sắp xếp,?\s+)?(?:sáp nhập|nhập|hợp nhất|sắp xếp)"
GENERAL_FOUND = re.compile(r"^Thành lập\s+(?P<new>.+?)\s+trên cơ sở\s+(?P<old>.+)$", re.I)
GENERAL_INTO = re.compile(
    rf"^{_VERB}\s+(?P<old>.+?)\s+vào\s+(?P<into>.+?)(?:\s+thành\s+(?P<new>.+))?$", re.I
)
GENERAL_MERGE = re.compile(
    rf"^{_VERB}\s+(?P<old>.+?)\s+(?:để\s+)?(?:thành lập|thành)\s+(?P<new>.+)$", re.I
)
GENERAL_RENAME = re.compile(
    rf"^Đổi tên\s+(?:(?:{VILLAGE_TYPES})\s+)?(?:từ\s+)?(?P<old>.+?)\s+thành\s*:?\s+(?P<new>.+)$",
    re.I,
)
GENERAL_NAMED = re.compile(rf"^{_VERB}\s+(?P<old>.+)$", re.I)
# "Giữ nguyên xóm 1 (gồm 460 hộ và 1.732 nhân khẩu), nhưng đổi tên xóm thành thôn theo quy định
# Tên gọi mới: thôn Lục Thuỷ."
KEEP_RENAMED = re.compile(
    r"^Giữ nguyên\s+(?P<old>.+?),?\s+nhưng đổi tên\b.*?Tên gọi(?: mới)?\s*:\s*(?P<new>[^.;]+)",
    re.I,
)
GENERAL_KEEP = re.compile(
    r"^Giữ nguyên(?:\s+(?:hiện trạng|nguyên trạng|trạng|toàn bộ))*"
    r"(?:\s+không\s+(?:thực hiện\s+)?sắp xếp)?(?:\s+đối với)?\s+(?P<list>.+)$",
    re.I,
)
# Words of a sentence, not of a village name.
NOT_NAME = re.compile(
    r"(?<!\w)(?:đã|được|theo|gồm|thuộc|của|là|có|khi|hộ|khẩu|người|ha|và|với|"
    r"diện tích|dân số|quy mô|sắp xếp|thành lập|tiêu chuẩn|quy định|lý do|đảm bảo|bảo đảm|"
    r"t[ổô] chức|trong đó)(?!\w)|^(?:phường|xã|thị trấn)(?!\w)",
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


def general_sentence(clause: str) -> str:
    """The clause up to its first sub-point ("a) Về đặc điểm"), "Sau sắp xếp", a list line
    ("- Ranh giới") or a full stop before a capitalised word, keeping "Tên gọi ..." that follows
    a full stop."""
    cuts = [len(clause)]
    for pattern in (
        r"\s+(?:[a-zđ]|\d)\)\s",
        r"\s+[a-zđ],\s+(?=[A-ZĐ])",
        r"[.,]?\s+Sau (?:khi )?sắp xếp",
        r"\s+Trong đó\b",
        r"\s+Số lượng cử tri",
        r"\s+-\s+(?:Ranh giới|Địa điểm|Phía|Vị trí|Quy mô|Diện tích|Số hộ|Nhà)",
        r"\s+(?:Số hộ|Số lượng|Tổng số hộ)\s",
    ):
        if match := re.search(pattern, clause):
            cuts.append(match.start())
    for match in re.finditer(r"\.\s*([^\W\d]\S*)", clause):
        if match.group(1)[0].isupper() and not match.group(1).lower().startswith("tên"):
            cuts.append(match.start())
            break
    sentence = clause[: min(cuts)]
    # A name given in a sub-point: "... thành thôn mới a, Về đặc điểm ...: - Tên gọi của thôn sau
    # khi sáp nhập là: Thôn An Tập."
    later = re.search(r"Tên gọi[^.:;]{0,60}?(?:\slà|:)\s*:?\s*[^.;]+", clause[len(sentence) :])
    if later and re.search(r"\smới\W*$", sentence) and not NAME_AT.search(sentence):
        sentence += ", " + later.group()
    return sentence


def clean_name(text: str) -> str:
    text = re.sub(r"\(\s*cũ\s*\)|[“”\"()]", " ", text)
    text = re.sub(r"\s+cũ$", "", text.strip(" .;,:-_|"))
    return re.sub(r"\s+", " ", text).strip(" .;,:-_|")


def general_name(text: str) -> bool:
    words = len(text.split())
    odd = re.search(r"[^\w\s'\u2013-]", text)  # ":", "%", "|", "°" and other marks of a sentence
    return 0 < words <= 6 and not NOT_NAME.search(text) and not odd


# A village named with the commune it belonged to before 2025: "Khu phố 3, Phường 5 cũ".
FORMER_COMMUNE = re.compile(
    r"[,(]\s*(?:phường|xã|thị trấn)\s+[^,;()]{1,25}?\s+(?:cũ|trước đây)(?!\w)", re.IGNORECASE
)


def old_units(text: str) -> list[tuple[str, str, str]] | None:
    """(type, name, action) of each old village in a list, or None when an item is not a
    village name."""
    text = re.sub(
        r"^(?:(?:sắp xếp|t[ổôo] chức(?: lại)?|điều chỉnh|sáp nhập|nhập|hợp nhất)[,:\s]+)+",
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
    for item in re.split(r"\s*;\s*|,?\s+(?:với|và)\s+|,\s*", text):
        item = item.strip(" .:-")
        if not item:
            continue
        action = "merged"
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
            if lead.group("part"):
                action = "split_partial"
            item = item[lead.end() :]
        if re.match(r"^(?:phường|xã|thị trấn)(?!\w)", item, re.I):
            continue  # "Khu phố 1, Phường 5 cũ": the former commune of the village before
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
    text = NOTE.sub(" ", MEASURE.sub(" ", sentence))
    text = re.sub(r"\s+", " ", text).strip(" .;,")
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
            r",?\s*(?:(?:giữ nguyên\s+|đặt\s+)?tên(?: gọi)?|do\s+(?:đã|đạt|chưa))\b.*$",
            "",
            match.group("list"),
        )
        olds = old_units(kept)
        if olds is None:
            return None
        return [("unchanged", t, n, t, n) for t, n, _ in olds]
    named, mid = "", ""
    if at := NAME_AT.search(text):
        named, mid, text = clean_name(at.group("name")), at.group("mid"), text[: at.start()]
        text = text.strip(" .;,")
    into = ""
    if match := GENERAL_FOUND.match(text):
        new, old = (
            re.sub(r"\s+thuộc\s+(?:xã|phường|thị trấn)\s.*$", "", match.group("new")),
            match.group("old"),
        )
        old = re.sub(rf",?\s*(?:thành\s+)?(?:{VILLAGE_TYPES})\s+mới$", "", old, flags=re.I)
    elif match := GENERAL_INTO.match(text):
        new, old, into = match.group("new") or "", match.group("old"), match.group("into")
    elif match := GENERAL_MERGE.match(text):
        new, old = match.group("new"), match.group("old")
    elif named and (match := GENERAL_NAMED.match(text)):
        new, old = "", match.group("old")
    else:
        return None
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
        with pdfplumber.open(path) as pdf:
            pages = [page.extract_text() or "" for page in pdf.pages]
    except PdfminerException:  # not a PDF despite the name
        return "", False
    if sum(len(p.strip()) for p in pages) >= SCAN_THRESHOLD * len(pages):
        return unicodedata.normalize("NFC", "\n".join(pages)), False
    return (ocr_pdf(path), True) if ocr else ("", True)


def clauses(text: str) -> list[tuple[str, str]]:
    found: list[list[str]] = []
    for line in text.splitlines():
        line = line.strip()
        if line.isdigit():  # page number
            continue
        match = CLAUSE.match(line)
        if match:
            found.append([match.group("num"), match.group("text")])
        elif found and line and not re.match(r"^(Điều \d+|[IVX]+\.|-(?!\s*Tên gọi)|\+)", line):
            found[-1][1] += " " + line
        elif found and re.match(r"^(Điều \d+|[IVX]+\.)", line):
            found.append(["", ""])
    return [(n, re.sub(r"\s+", " ", t)) for n, t in found if n]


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


def parse_document(text: str, base: dict[str, str], kind: str = "") -> tuple[list[Row], list[str]]:
    kind = kind or kind_of(text)
    adopted, effective = dates(text)
    rows: list[Row] = []
    unread: list[str] = []
    body = article_1(text) if kind == "resolution" else text
    for number, clause in clauses(body):
        common = dict(base, evidence=kind, adopted=adopted, effective=effective, clause=number)
        source = f"{number}. {clause}"
        sentence = NOTE.sub("", COUNTS.sub("", first_sentence(clause)))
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
        if FORMER_COMMUNE.search(clause):
            # "Khu phố 3, Phường 5 cũ" and "Khu phố 3, phường Đông Lương cũ" are two villages;
            # the village data has no former commune of a village to tell them apart.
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
        elif re.match(
            r"^(Thành lập|Sắp xếp,? (hợp nhất|sáp nhập|nhập)|Giữ nguyên|Đổi tên|Nhập|Sáp nhập|"
            r"Hợp nhất)\s",
            clause,
            re.IGNORECASE,
        ) and not NOT_VILLAGE.match(clause):
            unread.append(source)
    return rows, unread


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parse_villages")
    parser.add_argument("--province", default="ninh-binh", help="province folder")
    folder = parser.parse_args(argv).province
    state = json.loads((VILLAGES_DIR / folder / "state.json").read_text(encoding="utf-8"))
    rows: list[Row] = []
    report: dict[str, dict[str, object]] = {}
    communes = {str(e["name"]).lower(): c for c, e in state.items()}
    several: set[str] = set()  # documents of several communes, read once
    for code, entry in sorted(state.items()):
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
