"""Result types of the library."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Status(str, Enum):
    """How an old commune became a new one."""

    UNCHANGED = "unchanged"
    RENAMED = "renamed"
    MERGED_FULL = "merged_full"
    SPLIT_PARTIAL = "split_partial"  # split, and one candidate chosen from other information
    AMBIGUOUS = "ambiguous"  # split, and nothing in the input tells which part
    NOT_FOUND = "not_found"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class AdminUnit:
    """An address resolved to units of one system. Names carry their type ("Phường Tân Sơn")."""

    province_code: str
    province_name: str
    ward_code: str | None
    ward_name: str | None
    village_name: str | None = None
    street: str | None = None
    district_code: str | None = None  # before 1 July 2025 only
    district_name: str | None = None

    def formatted(self, short: bool = False) -> str:
        """The address as one line; short leaves out the type words."""
        parts = [self.street, self.village_name, self.ward_name]
        if self.district_name:
            parts.append(self.district_name)
        parts.append(self.province_name)
        if short:
            parts = [_without_type(p) if p else p for p in parts]
        return ", ".join(p for p in parts if p)


@dataclass(frozen=True, slots=True)
class Candidate:
    unit: AdminUnit
    score: float  # 0..1
    reason: str  # e.g. "exact match (province, district, ward) -> merged_full"
    source: str | None = None  # document and clause of the mapping row


@dataclass(frozen=True, slots=True)
class ConversionResult:
    input: str
    status: Status
    best: AdminUnit | None
    candidates: tuple[Candidate, ...]
    source: str | None  # e.g. "1685/NQ-UBTVQH15, Điều 1, khoản 2"
    village_history: tuple[str, ...]  # village names passed through, old -> new, with sources
    parsed_legacy: AdminUnit | None  # the input as read in the system before 1 July 2025
    notes: tuple[str, ...] = ()  # parts of the input that could not be checked, and why

    def formatted(self, short: bool = False) -> str:
        """The converted address as one line ("" when nothing was found)."""
        return self.best.formatted(short) if self.best else ""


_TYPE_WORDS = (
    "thành phố",
    "tỉnh",
    "quận",
    "huyện",
    "thị xã",
    "phường",
    "xã",
    "thị trấn",
    "đặc khu",
    "thôn",
    "xóm",
    "làng",
    "ấp",
    "bản",
    "tổ dân phố",
    "khu phố",
    "khu vực",
    "tiểu khu",
    "tổ dân cư",
    "khóm",
    "khối",
    "buôn",
    "plei",
)


def _without_type(name: str) -> str:
    lower = name.lower()
    for word in sorted(_TYPE_WORDS, key=len, reverse=True):
        if lower.startswith(word + " "):
            return name[len(word) + 1 :]
    return name
