"""Find the 2026 village rearrangement resolutions on the portals of every commune, province by
province, in a run that can be stopped at any point and resumed.

Run with: uv run python -m pipeline.villages_scan <step> [--province CODE ...] [--retry-failed]

Steps:
  probe     for each province, tries a few communes against host patterns
            ("<slug>.<domain>", "xa<slug>.<domain>", ...) and writes the pattern that answers to
            pipeline/village_portals.csv; a province without a pattern is left out of the scan
  discover  fetches each commune's home page and records its portal platform
  search    searches the portal's document list for village rearrangement documents
  download  saves the attached files of the documents found
  all       discover, search and download
  status    prints the progress of every province and writes data/reports/villages_scan.md

The communes are the 3,321 of Decision 19/2025 (src/vn_addr/data/ward_new.json). The search
code for the three portal platforms met so far (van-ban-dieu-hanh, vanban, vnpt) is that of
pipeline.villages_ninh_binh; a portal on another platform is recorded as "unknown", with its
page title, so the platforms worth an adapter can be counted.

Checkpoint and resumption:
- each province has one state file, data/raw/villages/<folder>/state.json (the format of the
  Ninh Bình pilot, whose state is reused); it is rewritten atomically after every commune, so
  an interruption loses at most the commune in progress;
- every fetched page is cached under data/raw/villages/<folder>/html/, so the commune in
  progress costs no new request when it is done again;
- a step done for a commune is not done again: "platform" marks discover, "documents" marks
  search, "files" on a document marks its download;
- a commune whose step failed (timeout, server error) gets "error" and "attempts"; the next run
  skips it unless --retry-failed is given, up to MAX_ATTEMPTS;
- Ctrl-C saves the state and exits with 130;
- a refusal (403/429) is never worked around (download policy): the province is marked
  "refused" in pipeline/village_portals.csv with the URL and date, no further request is sent
  to it, and the run goes on with the next province (another server). A refused province is
  skipped by later runs until its "refused" cell is cleared by hand, after checking the
  portal in a browser;
- a lock file keeps two runs from writing the same province.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup

from pipeline.fetch import USER_AGENT, ssl_context
from pipeline.villages_ninh_binh import (
    attachments,
    platform,
    search_van_ban_dieu_hanh,
    search_vanban,
    search_vnpt,
    slugify,
)

PORTALS = Path("pipeline/village_portals.csv")
ROOT = Path("data/raw/villages")
REPORT = Path("data/reports/villages_scan.md")
DELAY = 1.0
MAX_ATTEMPTS = 3
PROBE_SAMPLE = 3
# Host patterns tried by probe, most common first. {slug}: the commune name without diacritics
# or spaces ("phuvinh"); {kind}: "xa", "phuong" or "dackhu".
HOST_PATTERNS = ("{slug}.{domain}", "{kind}{slug}.{domain}", "{kind}-{slug}.{domain}")
KINDS = {"xa": "xa", "phuong": "phuong", "dac_khu": "dackhu"}
SEARCHERS = {
    "van-ban-dieu-hanh": search_van_ban_dieu_hanh,
    "vanban": search_vanban,
    "vnpt": search_vnpt,
}

Entry = dict[str, Any]


class Blocked(RuntimeError):
    pass


class Client:
    """One request per DELAY seconds; pages cached in the province folder."""

    def __init__(self, cache: Path) -> None:
        self.cache = cache
        self.http = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            timeout=40,
            verify=ssl_context(),
        )
        self.last = 0.0

    def _wait(self) -> None:
        wait = DELAY - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        self._wait()
        response = self.http.get(url, params=params)
        if response.status_code in (403, 429):
            raise Blocked(f"{response.status_code} on {response.url}")
        return response

    def post(self, url: str, data: dict[str, str]) -> str:
        self._wait()
        response = self.http.post(url, data=data)
        if response.status_code in (403, 429):
            raise Blocked(f"{response.status_code} on {response.url}")
        return response.text if response.status_code == 200 else ""

    def page(self, url: str, params: dict[str, str] | None = None) -> str:
        key = hashlib.sha256(f"{url}?{json.dumps(params, sort_keys=True)}".encode()).hexdigest()
        path = self.cache / "html" / f"{key[:20]}.html"
        if path.exists():
            return path.read_text(encoding="utf-8")
        response = self.get(url, params)
        text = response.text if response.status_code == 200 else ""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return text


# ---------------------------------------------------------------- configuration and state


def portals() -> list[dict[str, str]]:
    with PORTALS.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row.setdefault("refused", "")
    return rows


def refuse(rows: list[dict[str, str]], row: dict[str, str], exc: Blocked) -> None:
    row["refused"] = f"{_now()[:10]}: {exc}"
    save_portals(rows)
    print(f"{row['province_code']} {row['province']}: REFUSED ({exc}); no more requests to it")


def save_portals(rows: list[dict[str, str]]) -> None:
    tmp = PORTALS.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, PORTALS)


def communes(province: str) -> list[dict[str, str]]:
    from vn_addr._data import table

    return [
        {"code": r["code"], "type": r["type"], "name": r["name"], "slug": slugify(r["name"])}
        for r in table("ward_new")
        if r["province_code"] == province
    ]


class State:
    """The state file of one province, saved atomically, with a lock against a second run."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "state.json"
        self.lock = folder / ".lock"
        folder.mkdir(parents=True, exist_ok=True)
        self.entries: dict[str, Entry] = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        )

    def __enter__(self) -> State:
        if self.lock.exists():
            pid = int(self.lock.read_text() or 0)
            if pid and _alive(pid):
                raise SystemExit(f"{self.folder} is being scanned by process {pid}")
        self.lock.write_text(str(os.getpid()))
        return self

    def __exit__(self, *exc: object) -> None:
        self.save()
        self.lock.unlink(missing_ok=True)

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.entries, ensure_ascii=False, indent=2) + "\n", "utf-8")
        os.replace(tmp, self.path)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _skip_failed(entry: Entry, retry: bool) -> bool:
    """A commune whose last step failed is skipped, unless retried and under MAX_ATTEMPTS."""
    if "error" not in entry:
        return False
    return not retry or int(entry.get("attempts", 0)) >= MAX_ATTEMPTS


def _fail(entry: Entry, exc: Exception) -> None:
    entry["error"] = f"{type(exc).__name__}: {exc}"[:300]
    entry["attempts"] = int(entry.get("attempts", 0)) + 1
    entry["failed_at"] = _now()


def _ok(entry: Entry) -> None:
    entry.pop("error", None)
    entry.pop("attempts", None)
    entry.pop("failed_at", None)


# ---------------------------------------------------------------- steps


def host(pattern: str, commune: dict[str, str], domain: str) -> str:
    return pattern.format(slug=commune["slug"], kind=KINDS[commune["type"]], domain=domain)


def title_of(html: str) -> str:
    tag = BeautifulSoup(html, "html.parser").title
    return " ".join(tag.get_text().split())[:120] if tag else ""


def probe(rows: list[dict[str, str]], only: set[str], again: bool) -> None:
    """Find, for each province, the host pattern of its commune portals."""
    for row in rows:
        code = row["province_code"]
        if (only and code not in only) or row["refused"] or (row["host_pattern"] and not again):
            continue
        try:
            _probe_one(row)
        except Blocked as exc:
            refuse(rows, row, exc)
            continue
        save_portals(rows)
        print(f"{code} {row['province']:<15} {row['host_pattern'] or 'no pattern found'}")


def _probe_one(row: dict[str, str]) -> None:
    code = row["province_code"]
    client = Client(ROOT / row["folder"])
    sample = communes(code)[:: max(1, len(communes(code)) // PROBE_SAMPLE)][:PROBE_SAMPLE]
    found = ""
    tried = []
    for pattern in HOST_PATTERNS:
        answered = 0
        for commune in sample:
            url = f"https://{host(pattern, commune, row['domain'])}/"
            try:
                html = client.page(url)
            except httpx.HTTPError as exc:
                tried.append(f"{url} {type(exc).__name__}")
                continue
            kind = platform(html)
            tried.append(f"{url} {kind}")
            answered += kind != "unreachable"
        if answered:
            found = pattern
            break
    row["host_pattern"] = found
    row["probe"] = f"{_now()[:10]}: " + ("; ".join(tried) if not found else f"{found} ok")


def discover(client: Client, state: State, row: dict[str, str], retry: bool) -> None:
    for commune in communes(row["province_code"]):
        entry = state.entries.setdefault(commune["code"], dict(commune))
        if "platform" in entry or _skip_failed(entry, retry):
            continue
        base = f"https://{host(row['host_pattern'], commune, row['domain'])}/"
        entry["base"] = base
        try:
            html = client.page(base)
        except httpx.HTTPError as exc:
            _fail(entry, exc)
        else:
            _ok(entry)
            entry["platform"] = platform(html)
            if entry["platform"] == "unknown":
                entry["title"] = title_of(html)
        state.save()
        print(
            f"  {commune['code']} {commune['name']:<22} {entry.get('platform', entry.get('error'))}"
        )


def search(client: Client, state: State, retry: bool) -> None:
    for code, entry in sorted(state.entries.items()):
        searcher = SEARCHERS.get(str(entry.get("platform")))
        if searcher is None or "documents" in entry or _skip_failed(entry, retry):
            continue
        try:
            docs = searcher(client, str(entry["base"]))
        except httpx.HTTPError as exc:
            _fail(entry, exc)
        else:
            _ok(entry)
            entry["documents"] = [{"url": u, "title": t} for u, t in sorted(docs.items())]
            entry["searched_at"] = _now()
        state.save()
        print(f"  {code} {entry['name']:<22} {len(entry.get('documents', []))} documents")


def download(client: Client, state: State, retry: bool) -> None:
    for code, entry in sorted(state.entries.items()):
        if _skip_failed(entry, retry):
            continue
        for doc in entry.get("documents", []):
            if "files" in doc:
                continue
            try:
                html = client.page(doc["url"])
                files = []
                for url in attachments(html, doc["url"]):
                    name = re.sub(r"[^\w.\-]+", "_", Path(httpx.URL(url).path).name)
                    path = state.folder / code / name
                    if not path.exists():
                        response = client.get(url)
                        if response.status_code != 200:
                            continue
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(response.content)
                    files.append(
                        {
                            "url": url,
                            "path": path.as_posix(),
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        }
                    )
            except httpx.HTTPError as exc:
                _fail(entry, exc)
                break
            doc["files"] = files
            _ok(entry)
            state.save()
            print(f"  {code} {entry['name']:<22} {len(files)} files  {doc['title'][:60]}")


# ---------------------------------------------------------------- status


def status(rows: list[dict[str, str]]) -> str:
    lines = [
        "# Village resolutions: scan of the commune portals",
        "",
        "Written by `pipeline/villages_scan.py status`. A commune counts as searched once its",
        "portal's document list has been searched; documents are those whose title matches a",
        "village rearrangement.",
        "",
        "| Code | Province | Host pattern | Communes | Reached | Platforms | Searched | "
        "With documents | Documents | Downloaded | Failed |",
        "|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        path = ROOT / row["folder"] / "state.json"
        entries: dict[str, Entry] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )
        total = len(communes(row["province_code"]))
        kinds = Counter(str(e["platform"]) for e in entries.values() if "platform" in e)
        reached = sum(n for k, n in kinds.items() if k != "unreachable")
        docs = [d for e in entries.values() for d in e.get("documents", [])]
        lines.append(
            f"| {row['province_code']} | {row['province']} "
            f"| {'refused' if row['refused'] else row['host_pattern'] or '-'} "
            f"| {total} | {reached} | "
            + (", ".join(f"{k} {n}" for k, n in kinds.most_common()) or "-")
            + f" | {sum('documents' in e for e in entries.values())}"
            f" | {sum(bool(e.get('documents')) for e in entries.values())}"
            f" | {len(docs)} | {sum('files' in d for d in docs)}"
            f" | {sum('error' in e for e in entries.values())} |"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="villages_scan")
    parser.add_argument(
        "step", choices=("probe", "discover", "search", "download", "all", "status")
    )
    parser.add_argument("--province", action="append", default=[], help="province code, e.g. 46")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--probe-again", action="store_true", help="probe provinces already done")
    args = parser.parse_args(argv)
    rows = portals()
    only = set(args.province)
    if args.step == "status":
        report = status(rows)
        REPORT.write_text(report, encoding="utf-8")
        print(report)
        return 0
    try:
        if args.step == "probe":
            probe(rows, only, args.probe_again)
            return 0
        for row in rows:
            if (only and row["province_code"] not in only) or not row["host_pattern"]:
                continue
            if row["refused"]:
                print(
                    f"{row['province_code']} {row['province']}: skipped, refused {row['refused']}"
                )
                continue
            print(f"{row['province_code']} {row['province']}")
            client = Client(ROOT / row["folder"])
            try:
                with State(ROOT / row["folder"]) as state:
                    if args.step in ("discover", "all"):
                        discover(client, state, row, args.retry_failed)
                    if args.step in ("search", "all"):
                        search(client, state, args.retry_failed)
                    if args.step in ("download", "all"):
                        download(client, state, args.retry_failed)
            except Blocked as exc:
                refuse(rows, row, exc)
    except KeyboardInterrupt:
        print("interrupted: the state is saved, run the same command again to resume")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
