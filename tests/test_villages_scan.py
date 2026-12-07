"""Tests for the checkpoint of pipeline.villages_scan, with a fake client and made-up communes
(no network)."""

import json
import os
from pathlib import Path

import httpx
import pytest

from pipeline import villages_scan
from pipeline.villages_scan import State

# Made-up communes and portal: test data, not from any document.
COMMUNES = [
    {"code": f"9990{i}", "type": "xa", "name": f"Thử {i}", "slug": f"thu{i}"} for i in range(5)
]
ROW = {"province_code": "99", "folder": "thu", "domain": "example.gov.vn"}
ROW["host_pattern"] = "{slug}.{domain}"
PAGE = '<a href="/van-ban-dieu-hanh/12">x</a>'


class FakeClient:
    def __init__(self, fail: set[str] = frozenset(), stop_after: int | None = None) -> None:
        self.fail, self.stop_after, self.calls = fail, stop_after, []

    def page(self, url: str, params: dict[str, str] | None = None) -> str:
        if self.stop_after is not None and len(self.calls) == self.stop_after:
            raise KeyboardInterrupt
        self.calls.append(url)
        if any(slug in url for slug in self.fail):
            raise httpx.ConnectTimeout("timed out")
        return PAGE


@pytest.fixture(autouse=True)
def fake_communes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(villages_scan, "communes", lambda province: COMMUNES)


def run(folder: Path, client: FakeClient, retry: bool = False) -> dict[str, dict[str, object]]:
    try:
        with State(folder) as state:
            villages_scan.discover(client, state, ROW, retry)  # type: ignore[arg-type]
    except KeyboardInterrupt:
        pass
    return json.loads((folder / "state.json").read_text(encoding="utf-8"))


def test_an_interrupted_run_resumes_where_it_stopped(tmp_path: Path) -> None:
    first = run(tmp_path, FakeClient(stop_after=2))
    assert sum("platform" in e for e in first.values()) == 2
    assert not (tmp_path / ".lock").exists()  # released on the interruption
    second = FakeClient()
    done = run(tmp_path, second)
    assert all(e["platform"] == "van-ban-dieu-hanh" for e in done.values())
    assert len(second.calls) == 3  # only the communes not done yet
    assert not list(tmp_path.glob("*.tmp"))


def test_a_failed_commune_is_skipped_then_retried(tmp_path: Path) -> None:
    first = run(tmp_path, FakeClient(fail={"thu1"}))
    assert first["99901"]["attempts"] == 1 and "error" in first["99901"]
    again = FakeClient()
    run(tmp_path, again)
    assert again.calls == []  # not retried without --retry-failed
    retried = run(tmp_path, FakeClient(), retry=True)
    assert retried["99901"]["platform"] == "van-ban-dieu-hanh"
    assert "error" not in retried["99901"] and "attempts" not in retried["99901"]


def test_retries_stop_after_max_attempts(tmp_path: Path) -> None:
    for _ in range(villages_scan.MAX_ATTEMPTS + 2):
        state = run(tmp_path, FakeClient(fail={"thu1"}), retry=True)
    assert state["99901"]["attempts"] == villages_scan.MAX_ATTEMPTS


def test_a_second_run_on_the_same_province_is_refused(tmp_path: Path) -> None:
    (tmp_path / ".lock").write_text(str(os.getpid()))
    with pytest.raises(SystemExit):
        State(tmp_path).__enter__()
    (tmp_path / ".lock").write_text("999999999")  # a process that no longer runs
    with State(tmp_path) as state:
        assert state.entries == {}


def test_a_refused_province_is_left_and_the_next_one_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    portals = tmp_path / "portals.csv"
    portals.write_text(
        "province_code,province,folder,domain,host_pattern,probe,refused\n"
        "98,Một,mot,mot.gov.vn,{slug}.{domain},,\n"
        "99,Hai,hai,hai.gov.vn,{slug}.{domain},,\n",
        encoding="utf-8",
    )

    class Refusing(FakeClient):
        def __init__(self, cache: Path) -> None:
            super().__init__()
            self.cache = cache

        def page(self, url: str, params: dict[str, str] | None = None) -> str:
            if "mot.gov.vn" in url:
                raise villages_scan.Blocked(f"403 on {url}")
            return super().page(url, params)

    monkeypatch.setattr(villages_scan, "PORTALS", portals)
    monkeypatch.setattr(villages_scan, "ROOT", tmp_path)
    monkeypatch.setattr(villages_scan, "Client", Refusing)
    assert villages_scan.main(["discover"]) == 0
    rows = villages_scan.portals()
    assert rows[0]["refused"].endswith("403 on https://thu0.mot.gov.vn/")
    assert rows[1]["refused"] == ""
    second = json.loads((tmp_path / "hai" / "state.json").read_text(encoding="utf-8"))
    assert len(second) == len(COMMUNES)
    # The refused province is not asked again by a later run.
    assert villages_scan.main(["discover"]) == 0
    assert villages_scan.portals()[0]["refused"] == rows[0]["refused"]


def test_a_refused_file_outside_the_province_is_skipped(tmp_path: Path) -> None:
    class Files(FakeClient):
        def page(self, url: str, params: dict[str, str] | None = None) -> str:
            return (
                '<a href="https://files.example.com/a.pdf">a</a>'
                '<a href="https://thu0.example.gov.vn/b.pdf">b</a>'
            )

        def get(self, url: str) -> httpx.Response:
            if "files.example.com" in url:
                raise villages_scan.Blocked(f"403 on {url}")
            return httpx.Response(200, content=b"%PDF-1.4")

    with State(tmp_path) as state:
        state.entries["99900"] = {
            "name": "Thử 0",
            "documents": [{"url": "https://thu0.example.gov.vn/vb", "title": "t"}],
        }
        villages_scan.download(Files(), state, False, "example.gov.vn")  # type: ignore[arg-type]
        doc = state.entries["99900"]["documents"][0]
        assert [f["url"] for f in doc["files"]] == ["https://thu0.example.gov.vn/b.pdf"]
        assert doc["refused_files"][0].startswith("https://files.example.com/a.pdf")

    class OwnServer(Files):
        def get(self, url: str) -> httpx.Response:
            raise villages_scan.Blocked(f"403 on {url}")

    with State(tmp_path / "own") as state:
        state.entries["99900"] = {
            "name": "Thử 0",
            "documents": [{"url": "https://thu0.example.gov.vn/vb", "title": "t"}],
        }
        with pytest.raises(villages_scan.Blocked):
            villages_scan.download(OwnServer(), state, False, "example.gov.vn")  # type: ignore[arg-type]


def test_search_again_finds_documents_published_since(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    published = {"https://thu0.example.gov.vn/vb/1": "Nghị quyết 1"}
    monkeypatch.setitem(villages_scan.SEARCHERS, "thu", lambda client, base: dict(published))
    with State(tmp_path) as state:
        state.entries["99900"] = {"name": "Thử 0", "platform": "thu", "base": "x"}
        villages_scan.search(FakeClient(), state, False)  # type: ignore[arg-type]
        first = state.entries["99900"]["searched_at"]
        published["https://thu0.example.gov.vn/vb/2"] = "Nghị quyết 2"
        villages_scan.search(FakeClient(), state, False)  # type: ignore[arg-type]
        assert len(state.entries["99900"]["documents"]) == 1  # searched already
        villages_scan.search(FakeClient(), state, False, "9999-01-01T00:00:00+00:00")  # type: ignore[arg-type]
        assert len(state.entries["99900"]["documents"]) == 2
        assert state.entries["99900"]["searched_at"] >= first


def test_a_page_cached_before_the_mark_is_fetched_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = villages_scan.Client(tmp_path)
    answers = iter(["old", "new"])
    monkeypatch.setattr(
        client, "get", lambda url, params=None: httpx.Response(200, text=next(answers))
    )
    assert client.page("https://thu0.example.gov.vn/") == "old"
    assert client.page("https://thu0.example.gov.vn/") == "old"  # from the cache
    client.stale_before = 4102444800.0  # 2100-01-01
    assert client.page("https://thu0.example.gov.vn/") == "new"
