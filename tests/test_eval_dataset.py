"""eval/dataset.csv is the output of eval/make_dataset.py: generated again, it is the same."""

import importlib.util
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parent.parent / "eval"


def test_the_dataset_is_reproducible(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = importlib.util.spec_from_file_location("make_dataset", EVAL / "make_dataset.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUT", tmp_path / "dataset.csv")
    assert module.main() == 0
    assert (tmp_path / "dataset.csv").read_bytes() == (EVAL / "dataset.csv").read_bytes()
