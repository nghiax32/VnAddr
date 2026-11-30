"""Normalisation of address text: Unicode form, accent placement, case, spacing, abbreviations."""

from __future__ import annotations

import re
import unicodedata

# The two placements of the tone mark ("hoà"/"hòa", "thuỷ"/"thủy") are the same name; the
# mark is moved to the main vowel.
ACCENT_STYLE = {
    "oà": "òa",
    "oá": "óa",
    "oả": "ỏa",
    "oã": "õa",
    "oạ": "ọa",
    "oè": "òe",
    "oé": "óe",
    "oẻ": "ỏe",
    "oẽ": "õe",
    "oẹ": "ọe",
    "uỳ": "ùy",
    "uý": "úy",
    "uỷ": "ủy",
    "uỹ": "ũy",
    "uỵ": "ụy",
}
_ACCENT = re.compile("|".join(ACCENT_STYLE))

# Abbreviations of a type word, expanded only at the start of an address component, after
# punctuation has become spaces ("p.15" -> "p 15" -> "phường 15").
ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), word)
    for pattern, word in (
        (r"^(?:ph|p|f)(?:\s+|(?=\d))", "phường "),
        (r"^q(?:\s+|(?=\d))", "quận "),
        (r"^h\s+", "huyện "),
        (r"^x\s+", "xã "),
        (r"^tt\s+", "thị trấn "),
        (r"^tx\s+", "thị xã "),
        (r"^(?:tp|t p)\s+", "thành phố "),
        (r"^tdp(?:\s+|(?=\d))", "tổ dân phố "),
        (r"^kp(?:\s+|(?=\d))", "khu phố "),
    )
)
_PUNCTUATION = re.compile("[\\s\\-_/.,;:()\"'\u2019`]+")


def normalize(text: str) -> str:
    """One address component in a single form: NFC, one accent placement, lower case,
    punctuation turned into single spaces, type abbreviations expanded at the start.

    normalize(normalize(x)) == normalize(x)."""
    # NFC again after lower(): a few characters lower-case to a decomposed form ("İ").
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).lower())
    text = _ACCENT.sub(lambda m: ACCENT_STYLE[m.group(0)], text)
    text = _PUNCTUATION.sub(" ", text).strip()
    for pattern, word in ABBREVIATIONS:
        expanded = pattern.sub(word, text, count=1)
        if expanded != text:
            return expanded.strip()
    return text


def strip_accents(text: str) -> str:
    """The text without diacritics ("đ" -> "d"), as a second key for matching."""
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
