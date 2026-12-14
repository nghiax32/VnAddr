"""Conversion of an address from the units before 1 July 2025 to the units in force.

The commune mapping is the Statistics Office conversion table; the document and clause of each
row come from the Standing Committee resolutions. A commune split between new communes gives
all of them as candidates (AMBIGUOUS) unless the village of the address tells which one."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from functools import cache
from typing import Any

from vn_addr import matcher, villages
from vn_addr._data import table
from vn_addr.matcher import VILLAGE_TYPES, WARD_TYPES, Match, key, split_type
from vn_addr.models import AdminUnit, Candidate, ConversionResult, Status
from vn_addr.normalize import normalize
from vn_addr.parser import Parsed, read, unit_of

STATUS_OF = {
    "unchanged": Status.UNCHANGED,
    "renamed": Status.RENAMED,
    "merged_full": Status.MERGED_FULL,
    "split_partial": Status.SPLIT_PARTIAL,
}


@cache
def _ward_mapping() -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in table("ward_mapping"):
        out[r["old_ward_code"]].append(r)
    return dict(out)


@cache
def _old_communes() -> dict[str, set[str]]:
    """2025 commune code -> the old communes it was formed from."""
    out: dict[str, set[str]] = defaultdict(set)
    for r in table("ward_mapping"):
        out[r["new_ward_code"]].add(r["old_ward_code"])
    return dict(out)


def _numbered_in_joined(text: str, target: str) -> bool:
    """Whether a numbered village ("Thôn 1", "Xóm 3") is looked for in a 2025 commune formed
    from several old communes: each old commune may have had its own, so the one the 2025
    commune lists is not known to be the one of the address."""
    name = split_type(normalize(text), VILLAGE_TYPES)[1]
    return bool(villages.NUMBERED.fullmatch(name)) and len(_old_communes().get(target, ())) > 1


@cache
def _province_mapping() -> dict[str, str]:
    return {r["old_province_code"]: r["new_province_code"] for r in table("province_mapping")}


@cache
def _district_mapping() -> dict[str, dict[str, Any]]:
    return {r["old_district_code"]: r for r in table("district_mapping")}


@cache
def _entity_changes() -> dict[str, dict[str, Any]]:
    return {r["code"]: r for r in table("entity_changes") if r["level"] == "commune"}


@cache
def _history() -> dict[tuple[str, str], list[dict[str, Any]]]:
    """(old province, commune name) -> commune_lookup rows."""
    out: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in table("commune_lookup"):
        out[(r["old_province_code"], key(r["commune"]))].append(r)
    return dict(out)


@cache
def _steps() -> dict[tuple[str, str, str], list[list[dict[str, Any]]]]:
    """(old province, district, commune) of 2019 -> the steps of commune_history."""
    out: dict[tuple[str, str, str], list[list[dict[str, Any]]]] = defaultdict(list)
    for r in table("commune_history"):
        district = split_type(normalize(r["old_district"]), matcher.DISTRICT_TYPES)[1]
        out[(r["old_province_code"], key(district), key(r["old_commune"]))].append(r["steps"])
    return dict(out)


def _source(doc: str, clause: str) -> str | None:
    if not doc:
        return None
    return f"{doc}, {clause}" if clause else doc


def _new_unit(ward_code: str, village: str | None, street: str | None) -> AdminUnit:
    ward = matcher.units("ward_new")[ward_code]
    province = str(ward["province_code"])
    return AdminUnit(
        province_code=province,
        province_name=matcher.province_label(province, "2025"),
        ward_code=ward_code,
        ward_name=matcher.ward_label(ward_code, "2025"),
        village_name=village,
        street=street,
    )


def _levels(parsed: Parsed) -> str:
    return ", ".join(
        name
        for name, found in (
            ("province", parsed.province),
            ("district", parsed.district),
            ("ward", parsed.ward),
        )
        if found
    )


def _how(matches: list[Match]) -> str:
    worst = min(matches, key=lambda m: m.score)
    return {"exact": "exact match", "no_accent": "match without diacritics"}.get(
        worst.how, "fuzzy match"
    )


def _village_and_street(
    parsed: Parsed,
    old_code: str | None,
    district: str = "",
    commune: str = "",
    targets: tuple[str, ...] = (),
) -> tuple[list[villages.Village], tuple[str, ...], str | None]:
    """The villages the village text of the address leads to, the steps, and the street (the
    village text joins the street when it is not a known village). A village not listed under
    the old commune is looked for in its 2025 communes (targets): a village of the 2025 units
    written with the old commune."""
    street = parsed.street or None
    text = parsed.village_text
    if not text:
        return [], (), street
    found = villages.find(text, "legacy", old_code or "", district, commune)
    if found:
        reached, steps = villages.follow(found[0])
    else:
        reached = []
        all_steps: list[str] = []
        for target in targets:
            if _numbered_in_joined(text, target):
                continue
            current = villages.find(text, "2025", target)
            if current:
                more, more_steps = villages.follow(current[0])
                reached += more
                all_steps += more_steps
        if not reached:
            return [], (), street
        steps = tuple(dict.fromkeys(all_steps))
    rest = parsed.street.rsplit(", ", 1)[0] if ", " in parsed.street else ""
    return reached, steps, rest or None


def _split_note(parsed: Parsed, reached: list[villages.Village]) -> tuple[str, ...]:
    """A note when the village of the address was split: its new village is not chosen."""
    by_ward: dict[str, list[str]] = defaultdict(list)
    for v in reached:
        by_ward[v.ward_code].append(v.name)
    split = [names for names in by_ward.values() if len(names) > 1]
    if not split:
        return ()
    written = parsed.street.rsplit(", ", 1)[-1]
    names = ", ".join(n for names in split for n in names)
    return (f'the village "{written}" was split between {names}: the village is not chosen',)


def _village_note(
    parsed: Parsed,
    code: str,
    district: str = "",
    commune: str = "",
    targets: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """A note when the address names a village (with its type word: thôn, xóm, tổ dân phố, ...)
    that the data does not list. targets are the 2025 communes of an old commune."""
    text = parsed.village_text
    if not text or not split_type(text, VILLAGE_TYPES)[0]:
        return ()
    written = parsed.street.rsplit(", ", 1)[-1]
    name = matcher.ward_label(code, parsed.system)
    joined = [t for t in targets if _numbered_in_joined(text, t) and villages.find(text, "2025", t)]
    if joined:
        return (
            f'{matcher.ward_label(joined[0], "2025")} lists a "{written}" but was formed from'
            " several old communes, each of which may have had one: the village is kept as"
            " written, not followed",
        )
    if villages.known(parsed.system, code, district, commune) or any(
        villages.known("2025", t) for t in targets
    ):
        return (
            f"the village data of {name} does not list this village (it lists only the"
            f' villages named in a published resolution): "{written}" is kept as written,'
            " not checked",
        )
    return (
        f'the village data does not cover {name} yet: "{written}" is kept as written, not checked',
    )


def _from_old_communes(parsed: Parsed, original: str) -> ConversionResult:
    old_codes = [m.code for m in parsed.ward]
    old = matcher.units("ward_old")[old_codes[0]]
    district_name = str(matcher.units("district_old")[str(old["district_code"])]["name"])
    targets = tuple(
        dict.fromkeys(r["new_ward_code"] for r in _ward_mapping().get(old_codes[0], []))
    )
    reached, steps, street = _village_and_street(
        parsed, old_codes[0], district_name, str(old["name"]), targets
    )
    notes = (
        _split_note(parsed, reached)
        if reached
        else _village_note(parsed, old_codes[0], district_name, str(old["name"]), targets)
    )
    per_ward: dict[str, list[str]] = defaultdict(list)
    for v in reached:
        if v.ward_system == "2025":
            per_ward[v.ward_code].append(v.name)
    # A ward listed with no single village still decides a split between communes.
    village_names = {w: names[0] if len(names) == 1 else None for w, names in per_ward.items()}
    # A village reached in a 2025 commune is not given to the other communes of a split.
    final_village = reached[0].name if len(reached) == 1 and not per_ward else None
    candidates: list[Candidate] = []
    rows_by_old = {c: _ward_mapping().get(c, []) for c in old_codes}
    for code in old_codes:
        for r in rows_by_old[code]:
            unit = _new_unit(
                r["new_ward_code"], village_names.get(r["new_ward_code"], final_village), street
            )
            reason = (
                f"{_how(parsed.ward)} ({_levels(parsed)}) -> {r['mapping_type']}"
                + (f"; {r['table_note']}" if r["table_note"] else "")
                + (f"; {r['note']}" if r.get("note") else "")
            )
            candidates.append(
                Candidate(
                    unit, parsed.ward[0].score, reason, _source(r["source_doc"], r["source_clause"])
                )
            )
    unique = list({c.unit.ward_code: c for c in candidates}.values())
    legacy_unit = unit_of(parsed, None, street)
    if not unique:
        return _result(original, Status.NOT_FOUND, None, (), None, steps, legacy_unit, notes)
    if len(old_codes) > 1:
        return _result(original, Status.AMBIGUOUS, None, unique, None, steps, legacy_unit, notes)
    rows = rows_by_old[old_codes[0]]
    if len(rows) == 1:
        status = STATUS_OF[rows[0]["mapping_type"]]
        return _result(
            original, status, unique[0], unique, unique[0].source, steps, legacy_unit, notes
        )
    # Split between new communes: the village decides when it leads to one of them.
    chosen = [c for c in unique if c.unit.ward_code in village_names]
    if len(chosen) == 1:
        best = Candidate(
            chosen[0].unit,
            chosen[0].score,
            chosen[0].reason + "; chosen by the village",
            chosen[0].source,
        )
        return _result(
            original, Status.SPLIT_PARTIAL, best, unique, best.source, steps, legacy_unit, notes
        )
    return _result(original, Status.AMBIGUOUS, None, unique, None, steps, legacy_unit, notes)


def _from_history(parsed: Parsed, original: str) -> ConversionResult | None:
    """A commune of 2019, 2020 or 2024 that the 2025 table no longer lists."""
    province = parsed.province_code or ""
    kind, name = split_type(parsed.ward_text, WARD_TYPES)
    rows = _history().get((province, key(name)), [])
    district = split_type(parsed.district_text, matcher.DISTRICT_TYPES)[1]
    elsewhere = False
    if district:
        within = [r for r in rows if key(r["district"]) == key(district)]
        # A district merged later (Mỹ Lộc into thành phố Nam Định in 2024) is known only under
        # the district it merged into: the commune is then looked up in the whole province.
        # A district still listed in 2025 is not: the commune is simply not in it.
        elsewhere = not within and not parsed.district
        rows = within if within or parsed.district else rows
    if kind:
        rows = [r for r in rows if r["commune_type"] == kind] or rows
    if not rows:
        return None
    street = parsed.street_before_commune or None
    steps = [
        chain
        for d in dict.fromkeys(key(r["district"]) for r in rows)
        for chain in _steps().get((province, d, key(name)), [])
    ]
    source = (
        "; ".join(
            dict.fromkeys(
                f"{s['doc']}, {s['clause']}" if s["clause"] else s["doc"]
                for chain in steps
                for s in chain
            )
        )
        or None
    )
    as_of = sorted({r["as_of"] for r in rows})
    codes = tuple(dict.fromkeys(r["new_ward_code"] for r in rows))
    # The village is the last part before the commune: "Thôn Cổ Am 5, xã Cổ Am, huyện Vĩnh Bảo"
    # is a village of the 2025 commune that xã Cổ Am joined in 2024.
    written = replace(
        parsed, village_text=street.rsplit(", ", 1)[-1] if street else "", street=street or ""
    )
    reached, village_steps, rest = _village_and_street(written, None, district or "", name, codes)
    if reached:
        street = rest
    per_ward: dict[str, list[str]] = defaultdict(list)
    for v in reached:
        per_ward[v.ward_code].append(v.name)
    village_names = {w: names[0] if len(names) == 1 else None for w, names in per_ward.items()}
    notes = _split_note(written, reached) if reached else ()
    candidates = []
    for code in codes:
        partial = any(r["partial"] for r in rows if r["new_ward_code"] == code)
        reason = f"commune as of {'/'.join(as_of)} followed to 2025" + (
            " (part)" if partial else ""
        )
        if elsewhere:
            reason += f"; listed under another district than {district}"
        unit = _new_unit(code, village_names.get(code), street)
        candidates.append(Candidate(unit, 0.9, reason, source))
    legacy_unit = unit_of(parsed, None, street)
    if len(candidates) > 1:
        # Split between new communes: the village decides when it leads to one of them.
        chosen = [c for c in candidates if c.unit.ward_code in village_names]
        if len(chosen) == 1:
            best = replace(chosen[0], reason=chosen[0].reason + "; chosen by the village")
            return _result(
                original,
                Status.SPLIT_PARTIAL,
                best,
                candidates,
                source,
                village_steps,
                legacy_unit,
                notes,
            )
        return _result(
            original, Status.AMBIGUOUS, None, candidates, None, village_steps, legacy_unit, notes
        )
    partial = any(r["partial"] for r in rows)
    status = Status.SPLIT_PARTIAL if partial else Status.MERGED_FULL
    return _result(
        original, status, candidates[0], candidates, source, village_steps, legacy_unit, notes
    )


def _already_new(parsed: Parsed, original: str) -> ConversionResult:
    code = parsed.ward[0].code
    reached: list[villages.Village] = []
    steps: tuple[str, ...] = ()
    street = parsed.street or None
    if parsed.village_text:
        found = villages.find(parsed.village_text, "2025", code)
        if found:
            reached, steps = villages.follow(found[0])
            rest = parsed.street.rsplit(", ", 1)[0] if ", " in parsed.street else ""
            street = rest or None
    notes = _split_note(parsed, reached) if reached else _village_note(parsed, code)
    village = reached[0].name if len(reached) == 1 else None
    reason = f"{_how(parsed.ward)} (province, ward) in the 2025 units"
    change = _entity_changes().get(code)
    source = None
    if change:
        reason += f"; {change['old_type']} -> {change['new_type']} from {change['effective']}"
        source = _source(change["source_doc"], change["source_clause"])
    best = Candidate(_new_unit(code, village, street), parsed.ward[0].score, reason, source)
    others = [Candidate(_new_unit(m.code, None, street), m.score, reason) for m in parsed.ward[1:]]
    status = Status.UNCHANGED if not others else Status.AMBIGUOUS
    chosen = best if not others else None
    return _result(original, status, chosen, [best, *others], source, steps, None, notes)


def _province_only(parsed: Parsed, original: str, system: str) -> ConversionResult:
    old = parsed.province[0].code
    new = old if system == "2025" else _province_mapping().get(old, "")
    if not new:
        return _not_found(original)
    unit = AdminUnit(
        new, matcher.province_label(new, "2025"), None, None, street=parsed.street or None
    )
    same = system == "2025" or (
        matcher.province_label(old, "legacy") == matcher.province_label(new, "2025")
    )
    status = Status.UNCHANGED if same else Status.MERGED_FULL
    best = Candidate(unit, parsed.province[0].score, f"{_how(parsed.province)} (province only)")
    legacy_unit = unit_of(parsed) if system == "legacy" else None
    if split_type(parsed.ward_text, WARD_TYPES)[0]:
        # A commune was written ("xã Bìnj Văn") but not found: not a province-only address.
        found = Candidate(
            replace(unit, street=parsed.street_before_commune or None),
            best.score,
            f"commune not found: {parsed.ward_text}; province only",
        )
        return _result(original, Status.NOT_FOUND, None, [found], None, (), legacy_unit)
    return _result(original, status, best, [best], None, (), legacy_unit)


def _island_district(parsed: Parsed, original: str) -> ConversionResult | None:
    row = _district_mapping().get(parsed.district[0].code) if parsed.district else None
    if not row or split_type(parsed.ward_text, WARD_TYPES)[0]:
        return None  # these districts had no communes: a commune written is not there
    unit = _new_unit(row["new_ward_code"], None, parsed.street or None)
    best = Candidate(
        unit,
        parsed.district[0].score,
        f"{_how(parsed.district)} (province, district) -> {row['mapping_type']}"
        "; district without communes",
        _source(row["source_doc"], row["source_clause"]),
    )
    return _result(
        original, STATUS_OF[row["mapping_type"]], best, [best], best.source, (), unit_of(parsed)
    )


def _result(
    original: str,
    status: Status,
    best: Candidate | None,
    candidates: list[Candidate] | tuple[Candidate, ...],
    source: str | None,
    steps: tuple[str, ...],
    legacy: AdminUnit | None,
    notes: tuple[str, ...] = (),
) -> ConversionResult:
    if best is None and status is Status.AMBIGUOUS:
        source = "; ".join(dict.fromkeys(c.source for c in candidates if c.source)) or None
    return ConversionResult(
        input=original,
        status=status,
        best=best.unit if best else None,
        candidates=tuple(candidates),
        source=source,
        village_history=steps,
        parsed_legacy=legacy,
        notes=notes,
    )


def _not_found(original: str) -> ConversionResult:
    return ConversionResult(original, Status.NOT_FOUND, None, (), None, (), None)


def convert(address: str, fuzzy_cutoff: float = matcher.FUZZY_CUTOFF) -> ConversionResult:
    """Convert a free-text address to the units in force. Never raises on a dirty input: an
    address that cannot be read gives NOT_FOUND."""
    try:
        return _convert(address, fuzzy_cutoff)
    except Exception:
        return _not_found(address)


def _convert(address: str, fuzzy: float) -> ConversionResult:
    if not isinstance(address, str) or not normalize(address):
        return _not_found(str(address))
    result = _convert_in_order(address, fuzzy)
    if result.status is Status.NOT_FOUND or (result.best and not result.best.ward_code):
        # "Tỉnh Nghệ An, Huyện Anh Sơn, Xã Cao Sơn": the components in the other order.
        parts = [p for p in address.split(",") if p.strip()]
        if len(parts) > 1:
            reversed_result = _convert_in_order(", ".join(reversed(parts)), fuzzy)
            if any(c.unit.ward_code for c in reversed_result.candidates):
                return replace(reversed_result, input=address)
    return result


def _best_score(matches: list[Match]) -> float:
    return max((m.score for m in matches), default=0.0)


def _convert_in_order(address: str, fuzzy: float) -> ConversionResult:
    legacy = read(address, "legacy", fuzzy)
    new = read(address, "2025", fuzzy)
    if (
        new.ward
        and not legacy.ward
        and legacy.district_text
        and key(new.ward_text) == key(f"{legacy.ward_text} {legacy.district_text}")
    ):
        # "Phường Nam Đông Hà": the end of a 2025 commune name read as an old district.
        return _already_new(new, address)
    if new.ward and not legacy.district and not legacy.district_text:
        # No district: the address may already be in the 2025 units. The better match wins;
        # equally good matches leading to different communes are both given (AMBIGUOUS).
        if not legacy.ward or _best_score(new.ward) > _best_score(legacy.ward):
            return _already_new(new, address)
        old = _from_old_communes(legacy, address)
        if _best_score(legacy.ward) > _best_score(new.ward):
            return old
        current = _already_new(new, address)
        targets = {c.unit.ward_code for c in old.candidates}
        if targets <= {c.unit.ward_code for c in current.candidates}:
            return current
        # The village decides: "Thôn 5, xã Kiến Hưng" names a village listed in the 2025
        # commune, and the old commune of the same name leads there by the village too (or
        # does not know the village); a village found only through the old commune decides
        # for it.
        by_village = current.best.ward_code if current.best and current.best.village_name else None
        if by_village and (
            (old.best and old.best.ward_code == by_village)
            or not any(c.unit.village_name for c in old.candidates)
        ):
            return current
        if not by_village and old.best and old.best.village_name:
            return old
        both = list({c.unit.ward_code: c for c in (*current.candidates, *old.candidates)}.values())
        notes = tuple(dict.fromkeys((*current.notes, *old.notes)))
        return _result(address, Status.AMBIGUOUS, None, both, None, (), old.parsed_legacy, notes)
    if legacy.ward:
        return _from_old_communes(legacy, address)
    if legacy.ward_text and (found := _from_history(legacy, address)):
        return found
    if legacy.district and (island := _island_district(legacy, address)):
        return island
    if new.province and not legacy.province:
        return _province_only(new, address, "2025")
    if legacy.province:
        return _province_only(legacy, address, "legacy")
    if new.province:
        return _province_only(new, address, "2025")
    return _not_found(address)
