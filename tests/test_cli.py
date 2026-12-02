"""Tests for the vn-addr command line."""

import csv
import json
from pathlib import Path

import pytest

from vn_addr.cli import main


def test_convert(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["convert", "Phường Phúc Xá, Quận Ba Đình, Hà Nội"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("merged_full: Phường Hồng Hà, Thành phố Hà Nội")
    assert "1656/NQ-UBTVQH15, Điều 1, khoản 14" in out


def test_convert_lists_the_candidates_of_a_split_ward(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["convert", "Phường Đa Kao, Quận 1, TP.HCM"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("ambiguous: -")
    assert out.count("candidate:") == 2


def test_convert_shows_what_was_not_checked(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["convert", "Xóm Không Có, Phường Phúc Xá, Quận Ba Đình, Hà Nội"]) == 0
    out = capsys.readouterr().out
    assert "  kept as written, not checked: Xóm Không Có\n" in out
    assert (
        '  note: the village data does not cover Phường Phúc Xá yet: "Xóm Không Có" is kept as'
        " written, not checked\n"
    ) in out


def test_convert_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["convert", "Phúc Xá, Ba Đình, Hà Nội", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "merged_full"
    assert data["best"]["ward_code"] == "00097"


def test_info(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["info"]) == 0
    assert capsys.readouterr().out.startswith("data version: ")


def test_batch(tmp_path: Path) -> None:
    source = tmp_path / "in.csv"
    source.write_text(
        'id,address\n1,"Phúc Xá, Ba Đình, Hà Nội"\n2,"Phúc Xá, Ba Đình, Hà Nội"\n3,xyz\n',
        encoding="utf-8",
    )
    target = tmp_path / "out.csv"
    assert main(["batch", str(source), "--column", "address", "-o", str(target)]) == 0
    with target.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["new_status"] for r in rows] == ["merged_full", "merged_full", "not_found"]
    assert rows[0]["new_ward_code"] == "00097"


def test_batch_rejects_an_unknown_column(tmp_path: Path) -> None:
    source = tmp_path / "in.csv"
    source.write_text("address\nHà Nội\n", encoding="utf-8")
    assert main(["batch", str(source), "--column", "addr", "-o", str(tmp_path / "o.csv")]) == 2
    assert main(["batch", str(source), "--column", "address", "-o", str(tmp_path / "o.pq")]) == 2


def test_batch_to_parquet(tmp_path: Path) -> None:
    import polars as pl

    source = tmp_path / "in.csv"
    source.write_text('code,address\n00001,"Phúc Xá, Ba Đình, Hà Nội"\n', encoding="utf-8")
    target = tmp_path / "out.parquet"
    assert main(["batch", str(source), "--column", "address", "-o", str(target)]) == 0
    out = pl.read_parquet(target)
    assert out.get_column("code").to_list() == ["00001"]  # codes keep their leading zeros
    assert out.get_column("new_ward_code").to_list() == ["00097"]
    again = tmp_path / "again.csv"
    assert main(["batch", str(target), "--column", "address", "-o", str(again)]) == 0
    assert main(["batch", str(target), "--column", "addr", "-o", str(again)]) == 2
