"""Conversion of a column of addresses in a Polars or pandas DataFrame.

Distinct addresses are converted once: rows with the same text share one conversion. Only
identical texts are grouped, since the text that is not recognised (a street, a village not in
the data) is kept as written in new_address and new_notes."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from vn_addr.converter import convert
from vn_addr.matcher import FUZZY_CUTOFF
from vn_addr.models import ConversionResult

NEW_COLUMNS = (
    "new_status",
    "new_address",
    "new_province_code",
    "new_province_name",
    "new_ward_code",
    "new_ward_name",
    "new_village_name",
    "new_candidates",
    "new_source",
    "new_notes",
)


def columns_of(result: ConversionResult) -> dict[str, str | None]:
    """The new_* columns of one result. new_candidates lists the ward codes considered
    (province codes when no ward was found), separated by ";"; new_notes are the notes of the
    result (parts of the address that could not be checked), separated by " | "."""
    best = result.best
    return {
        "new_status": result.status.value,
        "new_address": result.formatted() or None,
        "new_province_code": best.province_code if best else None,
        "new_province_name": best.province_name if best else None,
        "new_ward_code": best.ward_code if best else None,
        "new_ward_name": best.ward_name if best else None,
        "new_village_name": best.village_name if best else None,
        "new_candidates": ";".join(
            c.unit.ward_code or c.unit.province_code for c in result.candidates
        )
        or None,
        "new_source": result.source,
        "new_notes": " | ".join(result.notes) or None,
    }


def convert_values(
    values: Iterable[object], fuzzy_cutoff: float = FUZZY_CUTOFF
) -> list[dict[str, str | None]]:
    """The new_* columns for each value, converting each distinct address once. A value that
    is not text (None, NaN) is read as an empty address."""
    by_text: dict[str, dict[str, str | None]] = {}
    out = []
    for value in values:
        text = value if isinstance(value, str) else ""
        hit = by_text.get(text)
        if hit is None:
            hit = by_text[text] = columns_of(convert(text, fuzzy_cutoff))
        out.append(hit)
    return out


def convert_batch(df: Any, column: str = "address", fuzzy_cutoff: float = FUZZY_CUTOFF) -> Any:
    """Convert the addresses in df[column]. df is a Polars or a pandas DataFrame; the result
    is a DataFrame of the same kind with the new_* columns added (an existing column of the
    same name is replaced)."""
    module = type(df).__module__.split(".")[0]
    if module == "polars":
        import polars as pl

        rows = convert_values(df.get_column(column).to_list(), fuzzy_cutoff)
        new = pl.DataFrame(
            {name: [r[name] for r in rows] for name in NEW_COLUMNS},
            schema=dict.fromkeys(NEW_COLUMNS, pl.String),
        )
        return df.drop([c for c in NEW_COLUMNS if c in df.columns]).hstack(new)
    if module == "pandas":
        rows = convert_values(df[column].tolist(), fuzzy_cutoff)
        return df.assign(**{name: [r[name] for r in rows] for name in NEW_COLUMNS})
    raise TypeError(f"convert_batch expects a Polars or pandas DataFrame, not {type(df)!r}")
