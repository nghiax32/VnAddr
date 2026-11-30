"""Lazy access to the tables in vn_addr/data/ (written by pipeline.export).

Nothing is read at import time; each table is read once, on first use."""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from typing import Any

Row = dict[str, Any]


@cache
def table(name: str) -> tuple[Row, ...]:
    """The rows of one table, as dicts keyed by column name."""
    text = (files("vn_addr") / "data" / f"{name}.json").read_text(encoding="utf-8")
    data = json.loads(text)
    columns = data["columns"]
    return tuple(dict(zip(columns, row, strict=True)) for row in data["rows"])


@cache
def version() -> str:
    return (files("vn_addr") / "data" / "VERSION").read_text(encoding="utf-8").strip()


@cache
def manifest() -> dict[str, Any]:
    text = (files("vn_addr") / "data" / "manifest.json").read_text(encoding="utf-8")
    result: dict[str, Any] = json.loads(text)
    return result
