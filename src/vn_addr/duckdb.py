"""DuckDB function vn_addr_convert(address) -> STRUCT of the new_* columns.

    import duckdb, vn_addr.duckdb
    con = duckdb.connect()
    vn_addr.duckdb.register(con)
    con.sql("SELECT vn_addr_convert(address).new_ward_code FROM t")

Each distinct address is converted once per process."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from vn_addr.batch import NEW_COLUMNS, batch_key, columns_of
from vn_addr.converter import convert

FUNCTION = "vn_addr_convert"


@lru_cache(maxsize=1 << 18)
def _convert(key: str, address: str) -> dict[str, str | None]:
    del key  # the cache key: addresses with the same normalised text share one entry
    return columns_of(convert(address))


@lru_cache(maxsize=1 << 18)
def _udf(address: str | None) -> dict[str, str | None]:
    """Cached by the value as written too, so a repeated value is not normalised again."""
    text = address or ""
    return _convert(batch_key(text), text)


def register(con: Any, name: str = FUNCTION) -> None:
    """Register the function on a DuckDB connection."""
    import duckdb

    try:
        from duckdb.sqltypes import VARCHAR  # duckdb >= 1.4
    except ImportError:  # pragma: no cover - older duckdb
        from duckdb.typing import VARCHAR  # type: ignore[import-not-found,no-redef]
    result = duckdb.struct_type(dict.fromkeys(NEW_COLUMNS, VARCHAR))
    con.create_function(name, _udf, [VARCHAR], result, null_handling="special")
