"""Splitting an address into its units, read from right to left: province, district (before
1 July 2025 only), commune, village, then the street.

Components are separated by commas. A component that is not a unit as a whole is read from its
end, longest suffix first, so "phường 15 tân bình hồ chí minh" without commas is read too."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from vn_addr import matcher
from vn_addr.matcher import Match
from vn_addr.models import AdminUnit
from vn_addr.normalize import _PUNCTUATION, normalize

MAX_WORDS = 6  # longest unit name tried as a suffix of a component
SUFFIX = 0.9  # score factor for a unit matched as the end of a component


@dataclass
class Parsed:
    """An address read in one system: the matches at each level and what was left."""

    system: str  # "legacy" | "2025"
    province: list[Match] = field(default_factory=list)
    district: list[Match] = field(default_factory=list)
    ward: list[Match] = field(default_factory=list)
    ward_text: str = ""  # the commune as written, for the history lookup
    district_text: str = ""
    village_text: str = ""
    street: str = ""
    street_before_commune: str = ""  # the street if ward_text is a commune found elsewhere

    @property
    def province_code(self) -> str | None:
        return self.province[0].code if self.province else None


Finder = Callable[..., list[Match]]


def read(address: str, system: str, fuzzy: float = matcher.FUZZY_CUTOFF) -> Parsed:
    """Read an address in one system ("legacy" or "2025")."""
    parsed = Parsed(system)
    originals = [p.strip() for p in address.split(",") if normalize(p)]
    segments = [normalize(p) for p in originals]
    matched = [""]  # the text the last take() matched

    def take(finder: Finder, *args: str, keep: Callable[[str], bool] = bool) -> list[Match]:
        """Match the last segment as a whole (fuzzy allowed), else its longest suffix (exact
        or without diacritics only); keep(rest) says whether what is left before a suffix
        may stay. The matched text is removed from the segments."""
        if not segments:
            return []
        found: list[Match] = finder(segments[-1], *args, fuzzy=fuzzy)
        if found:
            matched[0] = segments.pop()
            return found
        words = segments[-1].split()
        for n in range(min(len(words) - 1, MAX_WORDS), 0, -1):
            rest, tail = " ".join(words[:-n]), " ".join(words[-n:])
            found = finder(tail, *args, fuzzy=101.0)
            if found and keep(rest):
                segments[-1] = rest
                matched[0] = tail
                # A unit read from the end of a longer text is less sure than a whole one.
                return [Match(m.code, m.score * SUFFIX, m.how) for m in found]
        return []

    parsed.province = take(matcher.find_province, system)
    if not parsed.province:
        return parsed
    province = parsed.province[0].code
    if system == "legacy" and segments:
        last = segments[-1]
        if matcher.split_type(last, matcher.WARD_TYPES)[0] is None:
            parsed.district = take(matcher.find_district, province)
        else:  # "phường 15 tân bình": a district may end it, if a commune name is left
            parsed.district = take(
                lambda t, p, fuzzy: matcher.find_district(t, p, fuzzy) if fuzzy > 100 else [],
                province,
                keep=lambda rest: matcher.split_type(rest + " ", matcher.WARD_TYPES)[1] != "",
            )
        if parsed.district:
            parsed.district_text = matched[0]
        elif matcher.split_type(last, matcher.DISTRICT_TYPES)[0] and segments[-1] == last:
            # A district no longer listed in 2025 ("huyện Mỹ Lộc", merged in 2024): kept for
            # the commune history, not read as a commune.
            parsed.district_text = segments.pop()
    district = parsed.district[0].code if parsed.district else ""
    if segments:
        parsed.ward = take(matcher.find_ward, system, province, district)
        if parsed.ward:
            parsed.ward_text = matched[0]
        elif segments:
            parsed.ward_text = segments[-1]  # not a listed commune: tried in the history
    if parsed.ward and segments:
        parsed.village_text = segments[-1]
    parsed.street = _rest(originals, segments)
    if not parsed.ward and parsed.ward_text:
        parsed.street_before_commune = _rest(originals, segments[:-1])
    return parsed


def _rest(originals: list[str], segments: list[str]) -> str:
    """The segments left, as written: they were not recognised, so they are not rewritten."""
    out = [_as_written(originals[i], segment) for i, segment in enumerate(segments)]
    return ", ".join(p for p in out if p)


def _as_written(original: str, segment: str) -> str:
    """The text of original that segment was read from. A segment is the whole component or,
    after units were read from its end, its start: the shortest start of the component, cut
    before a space or a punctuation mark, that reads as segment."""
    if normalize(original) == segment:
        return original
    for cut in _PUNCTUATION.finditer(original):
        if normalize(original[: cut.start()]) == segment:
            return original[: cut.start()]
    return segment


def unit_of(
    parsed: Parsed, village: str | None = None, street: str | None = None
) -> AdminUnit | None:
    """The AdminUnit of a reading: the first match at each level."""
    if not parsed.province:
        return None
    system = parsed.system
    district = parsed.district[0].code if parsed.district else None
    ward = parsed.ward[0].code if parsed.ward else None
    return AdminUnit(
        province_code=parsed.province[0].code,
        province_name=matcher.province_label(parsed.province[0].code, system),
        ward_code=ward,
        ward_name=matcher.ward_label(ward, system) if ward else None,
        village_name=village,
        street=street if street is not None else parsed.street or None,
        district_code=district,
        district_name=matcher.district_label(district) if district else None,
    )


def parse(address: str, mode: str = "legacy") -> AdminUnit | None:
    """Read an address without converting it. mode: "legacy" (63 provinces, with districts)
    or "2025" (34 provinces). None when no province is found."""
    if mode not in ("legacy", "2025"):
        raise ValueError(f"mode must be 'legacy' or '2025', not {mode!r}")
    try:
        return unit_of(read(address, mode))
    except Exception:  # a dirty input never raises
        return None
