"""Find the 2026 village rearrangement resolutions on the portals of every commune, province by
province, in a run that can be stopped at any point and resumed.

Run with: uv run python -m pipeline.villages_scan <step> [--province CODE ...] [--retry-failed]

Steps:
  probe     for each province, tries a few communes against host patterns
            ("<slug>.<domain>", "xa<slug>.<domain>", ...) and writes the pattern that answers to
            pipeline/village_portals.csv; a province without a pattern is left out of the scan
  discover  fetches each commune's home page and records its portal platform; communes whose
            names differ only in their marks share an address, and the portal is given to the
            one its home page names (shared_portals)
  search    searches the portal's document list for village rearrangement documents
  download  saves the attached files of the documents found
  all       discover, search and download
  status    prints the progress of every province and writes data/reports/villages_scan.md

--search-again SINCE (an ISO date or time, UTC) searches again the communes last searched before
SINCE, fetching again the pages cached before it, to find documents published since; a run
stopped part way is resumed by the same command.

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
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from pipeline.fetch import USER_AGENT, ssl_context
from pipeline.villages_ninh_binh import (
    SEARCH_TERMS,
    attachments,
    search_van_ban_dieu_hanh,
    search_vanban,
    search_vnpt,
    slugify,
)
from pipeline.villages_ninh_binh import platform as pilot_platform

PORTALS = Path("pipeline/village_portals.csv")
ROOT = Path("data/raw/villages")
REPORT = Path("data/reports/villages_scan.md")
DELAY = 1.0
MAX_ATTEMPTS = 3
# A portal shared by several communes is of the one its home page names at least this many
# times as often as any other.
SHARED_MARGIN = 3
PROBE_SAMPLE = 3
# Host patterns tried by probe, most common first. {slug}: the commune name without diacritics
# or spaces ("phuvinh"); {kind}: "xa", "phuong" or "dackhu".
HOST_PATTERNS = ("{slug}.{domain}", "{kind}{slug}.{domain}", "{kind}-{slug}.{domain}")
KINDS = {"xa": "xa", "phuong": "phuong", "dac_khu": "dackhu"}


def platform(html: str) -> str:
    """The pilot's platforms, and "desktopmodule": the CMS of the Hà Nội commune portals
    (paths under /DesktopModule/)."""
    kind = pilot_platform(html)
    if kind == "unknown" and "/DesktopModule/" in html:
        return "desktopmodule"
    return kind


def search_desktopmodule(client: Any, base: str) -> dict[str, str]:
    """Two searches: the site search (GET /tim-kiem?query=…, news and notices included), and
    the document page /he-thong-van-ban where a portal has one."""
    found: dict[str, str] = {}
    for term in SCAN_TERMS:
        soup = BeautifulSoup(
            client.page(urljoin(base, "tim-kiem"), {"query": term, "clear": "1"}), "html.parser"
        )
        for link in soup.find_all("a", href=True):
            title = " ".join(link.get_text().split())[:300]
            if len(title) > 20 and TITLE_MATCH.search(title):
                found.setdefault(urljoin(base, str(link["href"])), title)
    found.update({u: t for u, t in _search_document_page(client, base).items() if u not in found})
    return found


def _search_document_page(client: Any, base: str) -> dict[str, str]:
    """The document page /he-thong-van-ban is an ASP.NET form; each search is posted with its
    hidden fields, as a browser submits it. A result row holds the number, date and summary
    of a document and a link to its page. A portal without the page serves its home page
    there, which has no such form."""
    index = base.rstrip("/") + "/he-thong-van-ban"
    found: dict[str, str] = {}
    for term in SEARCH_TERMS:
        form = BeautifulSoup(client.page(index), "html.parser").find("form")
        if form is None:
            return found
        data = {
            str(i["name"]): str(i.get("value", ""))
            for i in form.find_all("input")
            if i.get("name") and i.get("type") not in ("submit", "button")
        }
        box = next((k for k in data if k.endswith("txtkeysearch")), None)
        button = next(
            (
                str(i["name"])
                for i in form.find_all("input")
                if str(i.get("name", "")).endswith("btnSearch")
            ),
            None,
        )
        if not box or not button:
            return found
        for select in form.find_all("select"):
            option = select.find("option", selected=True) or select.find("option")
            data[str(select["name"])] = str(option.get("value", "")) if option else ""
        data[box], data[button] = term, "Tìm kiếm"
        result = BeautifulSoup(client.post(index, data), "html.parser")
        for row in result.find_all("tr"):
            link = row.find("a", href=True)
            title = " ".join(row.get_text().split()).replace("Xem chi tiết", "").strip()
            if link and "Xem chi tiết" in row.get_text() and TITLE_MATCH.search(title):
                found.setdefault(urljoin(base, str(link["href"])), title)
    return found


# The pilot's terms name thôn, xóm and tổ dân phố (Ninh Bình). Elsewhere the units below the
# commune are also bản (north-west), khối (Nghệ An), ấp, khóm, khu vực, khu phố (south), buôn,
# plei, làng (Central Highlands).
UNIT_WORDS = (
    r"thôn|xóm|bản|làng|ấp|khóm|khối|buôn|plei|tổ dân phố|khu phố|khu vực|khu dân cư|tổ dân cư"
)
TITLE_MATCH = re.compile(
    rf"(sắp xếp|tổ chức lại|sáp nhập|hợp nhất|kết thúc hoạt động|thành lập)"
    rf".*\b({UNIT_WORDS})\b",
    re.IGNORECASE,
)
SCAN_TERMS = (
    *SEARCH_TERMS,
    "sắp xếp ấp",
    "sắp xếp khu phố",
    "sắp xếp khóm",
    "sắp xếp khu vực",
    "sắp xếp bản",
    "sắp xếp khối",
    "sắp xếp buôn",
    "tổ chức lại ấp",
    "tổ chức lại khu phố",
)
DOCUMENT_SECTION = re.compile(r"/van-?ban(?:[-/.]|$)|/vbpq|/VAN_BAN", re.IGNORECASE)
MAX_SECTIONS = 4


def search_generic(client: Any, base: str) -> dict[str, str]:
    """Portals on a platform without its own adapter. Two ways, as a reader of the site would:
    - the site's search form, when it is submitted with GET (action?name=term): each term of
      SCAN_TERMS is searched;
    - the document sections linked from the home page (paths with "van-ban", "vbpq"): the
      first page of each is read.
    Every link whose text matches a village rearrangement is kept."""
    home = BeautifulSoup(client.page(base), "html.parser")
    pages: list[tuple[str, dict[str, str] | None]] = []
    # The site search of the VNPT and Hà Nội portals: a text box that a script turns into
    # GET <link>?keyword=…&clear=1 (data-link on the box) or <link>?query=…&clear=1 (a hidden
    # …$hdfLink field).
    box = home.find("input", attrs={"data-link": True})
    hidden_link = home.find("input", attrs={"name": re.compile(r"hdfLink$")})
    if box is not None:
        link, key = str(box["data-link"]), "keyword"
    elif hidden_link is not None and hidden_link.get("value"):
        link, key = str(hidden_link["value"]), "query"
    else:
        link = key = ""
    found: dict[str, str] = {}
    postback = _postback_search(home)
    if not link and postback:
        # A search box submitted by an ASP.NET postback (__doPostBack('…$lnkSearch')): the page
        # form is posted with the box filled in, as the browser does on a click.
        form_url, data, box = postback
        for term in SCAN_TERMS:
            _collect(
                BeautifulSoup(
                    client.post(urljoin(base, form_url), {**data, box: term}), "html.parser"
                ),
                base,
                found,
            )
    if link:
        for term in SCAN_TERMS:
            pages.append((urljoin(base, link), {key: term, "clear": "1"}))
    for form in home.find_all("form"):
        if str(form.get("method", "get")).lower() != "get":
            continue
        action = str(form.get("action") or "")
        if action.startswith("javascript"):
            continue
        fields = [
            i
            for i in form.find_all("input")
            if i.get("name") and str(i.get("type", "text")).lower() in ("text", "search")
        ]
        if len(fields) != 1:
            continue
        hidden = {
            str(i["name"]): str(i.get("value", ""))
            for i in form.find_all("input", type="hidden")
            if i.get("name")
        }
        url = urljoin(base, action or base)
        for term in SCAN_TERMS:
            pages.append((url, {**hidden, str(fields[0]["name"]): term}))
        break
    sections = []
    for link in home.find_all("a", href=True):
        href = urljoin(base, str(link["href"]))
        if href.startswith(base) and DOCUMENT_SECTION.search(href) and href not in sections:
            sections.append(href)
    pages += [(url, None) for url in sections[:MAX_SECTIONS]]
    for url, params in pages:
        _collect(BeautifulSoup(client.page(url, params), "html.parser"), url, found)
    return found


def _collect(soup: BeautifulSoup, url: str, found: dict[str, str]) -> None:
    """Links whose text matches a village rearrangement, added to found."""
    for link in soup.find_all("a", href=True):
        title = " ".join(link.get_text().split())[:300]
        href = urljoin(url, str(link["href"]))
        # The search page links to itself ("Kết quả tìm kiếm: …"): not a document.
        if href.split("?")[0] == url.split("?")[0]:
            continue
        if len(title) > 20 and TITLE_MATCH.search(title):
            found.setdefault(href, title)


def _postback_search(home: BeautifulSoup) -> tuple[str, dict[str, str], str] | None:
    """(form action, form fields, name of the search box) of an ASP.NET search box whose
    button posts the page back, or None."""
    box = home.find("input", attrs={"name": re.compile(r"\$txtSearch$")})
    button = home.find("a", href=re.compile(r"__doPostBack\('[^']*\$(lnk|btn)Search'"))
    form = home.find("form")
    if box is None or button is None or form is None:
        return None
    target = re.search(r"__doPostBack\('([^']+)'", str(button["href"]))
    data = {
        str(i["name"]): str(i.get("value", ""))
        for i in form.find_all("input", type="hidden")
        if i.get("name")
    }
    data.update({"__EVENTTARGET": target.group(1) if target else "", "__EVENTARGUMENT": ""})
    return str(form.get("action") or "/"), data, str(box["name"])


def search_vnpt_portal(client: Any, base: str) -> dict[str, str]:
    """The pilot's search on the document page (found on part of the VNPT portals), then the
    site search and the document sections (search_generic)."""
    found = search_vnpt(client, base)
    found.update({u: t for u, t in search_generic(client, base).items() if u not in found})
    return found


# A commune searched with an older version of its platform's searcher is searched again; the
# documents already found (and their files) are kept.
SEARCH_VERSION = {"vnpt": 3, "unknown": 3, "desktopmodule": 3}

SEARCHERS = {
    "unknown": search_generic,
    "van-ban-dieu-hanh": search_van_ban_dieu_hanh,
    "vanban": search_vanban,
    "vnpt": search_vnpt_portal,
    "desktopmodule": search_desktopmodule,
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
        self.stale_before: float | None = None  # pages cached before this are fetched again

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
        if path.exists() and (
            self.stale_before is None or path.stat().st_mtime >= self.stale_before
        ):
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
    """Mark the province refused. The file is read again and only this row changed, since runs
    on other provinces may have written it meanwhile."""
    row["refused"] = f"{_now()[:10]}: {exc}"
    current = portals()
    for other in current:
        if other["province_code"] == row["province_code"]:
            other["refused"] = row["refused"]
    save_portals(current)
    print(f"{row['province_code']} {row['province']}: REFUSED ({exc}); no more requests to it")


def save_portals(rows: list[dict[str, str]]) -> None:
    tmp = PORTALS.with_suffix(f".{os.getpid()}.tmp")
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
        if entry.get("platform") == "unknown" and "documents" not in entry:
            # A platform recognised since: classified again from the cached page.
            entry["platform"] = platform(client.page(str(entry["base"])))
            if entry["platform"] != "unknown":
                entry.pop("title", None)
                state.save()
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
    shared_portals(client, state, row)


def mentions(html: str, name: str) -> int:
    """How many times a page names a commune, written with its marks."""
    name = re.escape(unicodedata.normalize("NFC", name))
    return len(re.findall(name + r"(?!\w)", unicodedata.normalize("NFC", html)))


def shared_portals(client: Client, state: State, row: dict[str, str]) -> None:
    """Names that differ only in their marks ("Ba Tơ", "Ba Tô") give the same portal address.
    The portal is of the commune its home page names most often, at least SHARED_MARGIN times as
    often as any other; the other communes are marked "shared", with the owner in "shared_with",
    and their documents (the owner's) are dropped. When no commune stands out, all of them are
    marked shared, with no owner.

    A shared commune is then looked for once under the other HOST_PATTERNS ("xa<slug>" where the
    province uses "<slug>"); an address is taken only when its home page names the commune at
    least SHARED_MARGIN times as often as the commune it shared with, and the commune is then
    discovered there on the next run."""
    groups: dict[str, list[str]] = defaultdict(list)
    for code, entry in state.entries.items():
        if entry.get("base") and entry.get("platform") != "shared":
            groups[str(entry["base"])].append(code)
    for base, codes in sorted(groups.items()):
        if len(codes) < 2:
            continue
        html = client.page(base)
        counts = {code: mentions(html, str(state.entries[code]["name"])) for code in codes}
        ranked = sorted(counts.values(), reverse=True)
        owner = ""
        if ranked[0] and ranked[0] >= SHARED_MARGIN * ranked[1]:
            owner = max(counts, key=lambda c: counts[c])
        for code in codes:
            entry = state.entries[code]
            if code == owner:
                continue
            entry["platform"] = "shared"
            entry["shared_with"] = owner
            for key in ("documents", "search_version", "searched_at", "title"):
                entry.pop(key, None)
            print(f"  {code} {entry['name']:<22} shares {base} with {owner or 'another commune'}")
        state.save()
    for code, entry in sorted(state.entries.items()):
        if entry.get("platform") != "shared" or "alternatives_tried" in entry:
            continue
        other = state.entries.get(str(entry["shared_with"]), {})
        commune = {"slug": str(entry["slug"]), "type": str(entry["type"])}
        for pattern in HOST_PATTERNS:
            if pattern == row["host_pattern"]:
                continue
            base = f"https://{host(pattern, commune, row['domain'])}/"
            try:
                html = client.page(base)
            except httpx.HTTPError:
                continue
            own = mentions(html, str(entry["name"]))
            if own and own >= SHARED_MARGIN * mentions(html, str(other.get("name", ""))):
                entry["base"] = base
                entry["platform"] = platform(html)
                entry.pop("shared_with")
                entry.pop("title", None)
                if entry["platform"] == "unknown":
                    entry["title"] = title_of(html)
                print(f"  {code} {entry['name']:<22} own portal {base}")
                break
        entry["alternatives_tried"] = _now()[:10]
        state.save()


def search(client: Client, state: State, retry: bool, again: str = "") -> None:
    for code, entry in sorted(state.entries.items()):
        kind = str(entry.get("platform"))
        searcher = SEARCHERS.get(kind)
        version = SEARCH_VERSION.get(kind, 1)
        done = "documents" in entry and int(entry.get("search_version", 1)) >= version
        if again and str(entry.get("searched_at", "")) < again:
            done = False
        if searcher is None or done or _skip_failed(entry, retry):
            continue
        try:
            docs = searcher(client, str(entry["base"]))
        except httpx.HTTPError as exc:
            _fail(entry, exc)
        else:
            _ok(entry)
            kept = {d["url"]: d for d in entry.get("documents", [])}
            for url, title in docs.items():
                kept.setdefault(url, {"url": url, "title": title})
            entry["documents"] = [kept[u] for u in sorted(kept)]
            entry["search_version"] = version
            entry["searched_at"] = _now()
        state.save()
        print(f"  {code} {entry['name']:<22} {len(entry.get('documents', []))} documents")


def _outside(url: str, domain: str) -> bool:
    """Whether url is on a host outside the province's domain (a file host a page links to)."""
    host = httpx.URL(url).host
    return host != domain and not host.endswith("." + domain)


def download(client: Client, state: State, retry: bool, domain: str) -> None:
    """A refusal by a host outside the province's domain (a file host a page links to) skips
    that file only, recorded on the document; a refusal by the province's own servers stops
    the province (Blocked)."""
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
                        try:
                            response = client.get(url)
                        except Blocked as exc:
                            if not _outside(url, domain):
                                raise
                            doc.setdefault("refused_files", []).append(f"{url} ({exc})")
                            continue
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
    global DELAY
    parser = argparse.ArgumentParser(prog="villages_scan")
    parser.add_argument(
        "step", choices=("probe", "discover", "search", "download", "all", "status")
    )
    parser.add_argument("--province", action="append", default=[], help="province code, e.g. 46")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--probe-again", action="store_true", help="probe provinces already done")
    parser.add_argument(
        "--search-again",
        metavar="SINCE",
        default="",
        help="search again the communes last searched before SINCE (ISO date or time, UTC)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DELAY,
        help="seconds between two requests (default %(default)s); larger for a server that "
        "answered 429 (too many requests)",
    )
    args = parser.parse_args(argv)
    DELAY = max(args.delay, 1.0)
    rows = portals()
    only = set(args.province)
    since = datetime.fromisoformat(args.search_again or "1970-01-01")
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    args.search_again = since.isoformat(timespec="seconds") if args.search_again else ""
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
                        if args.search_again:
                            client.stale_before = since.timestamp()
                        search(client, state, args.retry_failed, args.search_again)
                        client.stale_before = None
                    if args.step in ("download", "all"):
                        download(client, state, args.retry_failed, row["domain"])
            except Blocked as exc:
                refuse(rows, row, exc)
    except KeyboardInterrupt:
        print("interrupted: the state is saved, run the same command again to resume")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
