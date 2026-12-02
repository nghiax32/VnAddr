"""Tests for convert_batch (Polars, pandas) and the DuckDB function."""

import duckdb
import pandas as pd
import polars as pl
import pytest

import vn_addr.duckdb
from vn_addr import convert_batch
from vn_addr.batch import NEW_COLUMNS, convert_values

ADDRESSES = [
    "Phúc Xá, Ba Đình, Hà Nội",
    "phúc xá , ba đình , hà nội",
    "Phường Đa Kao, Quận 1, TP.HCM",
    None,
    "xyz",
]


def test_polars() -> None:
    out = convert_batch(pl.DataFrame({"id": [1, 2, 3, 4, 5], "address": ADDRESSES}))
    assert out.columns == ["id", "address", *NEW_COLUMNS]
    assert out.get_column("new_status").to_list() == [
        "merged_full",
        "merged_full",
        "ambiguous",
        "not_found",
        "not_found",
    ]
    assert out.get_column("new_ward_code").to_list()[:3] == ["00097", "00097", None]
    assert out.get_column("new_candidates").to_list()[2] == "26737;26740"


def test_the_notes_column() -> None:
    out = convert_batch(
        pl.DataFrame({"address": ["Tổ 5, Phường Phúc Xá, Quận Ba Đình, Hà Nội", ADDRESSES[0]]})
    )
    assert out.get_column("new_notes").to_list() == [
        'the village data does not cover Phường Phúc Xá yet: "Tổ 5" is kept as written,'
        " not checked",
        None,
    ]


def test_polars_replaces_earlier_new_columns() -> None:
    once = convert_batch(pl.DataFrame({"address": ADDRESSES[:1]}))
    twice = convert_batch(once)
    assert twice.columns == once.columns
    assert twice.equals(once)


def test_pandas() -> None:
    out = convert_batch(pd.DataFrame({"address": ADDRESSES}), column="address")
    assert list(out.columns) == ["address", *NEW_COLUMNS]
    assert out["new_status"].tolist()[:3] == ["merged_full", "merged_full", "ambiguous"]
    assert out["new_ward_code"].tolist()[0] == "00097"


def test_other_types_are_refused() -> None:
    with pytest.raises(TypeError):
        convert_batch({"address": ADDRESSES})


def test_each_distinct_address_is_converted_once(monkeypatch: pytest.MonkeyPatch) -> None:
    import vn_addr.batch

    calls: list[str] = []
    real = vn_addr.batch.convert

    def counting(text: str, fuzzy_cutoff: float = 88.0):  # type: ignore[no-untyped-def]
        calls.append(text)
        return real(text, fuzzy_cutoff)

    monkeypatch.setattr(vn_addr.batch, "convert", counting)
    convert_values(ADDRESSES * 3)
    assert len(calls) == 5  # each distinct text once; None is the empty address


def test_rows_keep_their_own_street_as_written() -> None:
    rows = convert_values(
        [
            "số 5, Phường Phúc Xá, Quận Ba Đình, Hà Nội",
            "Số 5, Phường Phúc Xá, Quận Ba Đình, Hà Nội",
        ]
    )
    assert [r["new_address"] for r in rows] == [
        "số 5, Phường Hồng Hà, Thành phố Hà Nội",
        "Số 5, Phường Hồng Hà, Thành phố Hà Nội",
    ]


def test_duckdb() -> None:
    con = duckdb.connect()
    vn_addr.duckdb.register(con)
    con.execute(
        "CREATE TABLE t AS SELECT * FROM (VALUES (?), (?), (NULL)) v(address)",
        ADDRESSES[:1] + ADDRESSES[2:3],
    )
    rows = con.sql(
        "SELECT vn_addr_convert(address).new_status, vn_addr_convert(address).new_ward_code FROM t"
    ).fetchall()
    assert rows == [("merged_full", "00097"), ("ambiguous", None), ("not_found", None)]
