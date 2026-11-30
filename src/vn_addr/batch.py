"""Conversion of a column of addresses in a Polars or pandas DataFrame.

Distinct addresses are converted once: rows are grouped by the normalised text of the address,
so "Phường Phúc Xá, Ba Đình" and "phường phúc xá , ba đình" share one conversion."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from vn_addr.converter import convert
from vn_addr.matcher import FUZZY_CUTOFF
from vn_addr.models import ConversionResult
from vn_addr.normalize import normalize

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
)


def columns_of(result: ConversionResult) -> dict[str, str | None]:
    """The new_* columns of one result. new_candidates lists the ward codes considered
    (province codes when no ward was found), separated by ";"."""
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
    }


def batch_key(address: object) -> str:
    """The text two addresses must share to share a conversion."""
    if not isinstance(address, str):
        return ""
    return ",".join(normalize(part) for part in address.split(","))


def convert_values(
    values: Iterable[object], fuzzy_cutoff: float = FUZZY_CUTOFF
) -> list[dict[str, str | None]]:
    """The new_* columns for each value, converting each distinct address once."""
    by_key: dict[str, dict[str, str | None]] = {}
    by_value: dict[object, dict[str, str | None]] = {}  # identical values: no normalising
    out = []
    for value in values:
        hit = by_value.get(value) if isinstance(value, str) or value is None else None
        if hit is None:
            k = batch_key(value)
            hit = by_key.get(k)
            if hit is None:
                text = value if isinstance(value, str) else ""
                hit = by_key[k] = columns_of(convert(text, fuzzy_cutoff))
            if isinstance(value, str) or value is None:
                by_value[value] = hit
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
