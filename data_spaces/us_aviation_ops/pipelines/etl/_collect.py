from __future__ import annotations

import hashlib
import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Sequence

import httpx

SCENARIO_ROOT = Path(__file__).resolve().parent.parent

DATASETS = SCENARIO_ROOT / "output" / "datasets"
DOCUMENTS = SCENARIO_ROOT / "output" / "documents"
SUMMARY = SCENARIO_ROOT / "output" / "summary"
SCHEMA = SCENARIO_ROOT / "output" / "schema"
SQLITE = SCENARIO_ROOT / "output" / "sqlite"
NOTES = SCENARIO_ROOT / "notes"

for p in (SUMMARY, SCHEMA, SQLITE, NOTES):
    p.mkdir(parents=True, exist_ok=True)

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:122.0) Gecko/20100101 Firefox/122.0",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.5",
}


def manifest_path(layer: str) -> Path:
    p = DATASETS / layer / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def decisions_path() -> Path:
    p = SUMMARY / "decisions.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def bootstrap_path() -> Path:
    p = SUMMARY / "bootstrap.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def append_jsonl(path: Path, row: dict) -> None:
    with path.open("a") as fh:
        fh.write(json.dumps(row) + "\n")


def already_ok(layer: str, source_id: str, slice_key: str) -> bool:
    path = manifest_path(layer)
    if not path.exists():
        return False
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("source_id") == source_id and r.get("slice_key") == slice_key and r.get("status") == "ok":
            return True
    return False


def record_slice(layer: str, source_id: str, slice_key: str, status: str, **extra) -> None:
    append_jsonl(manifest_path(layer), {
        "source_id": source_id,
        "slice_key": slice_key,
        "status": status,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        **extra,
    })


def log_decision(phase: str, source_id: str | None, decision: str, reason: str) -> None:
    append_jsonl(decisions_path(), {
        "ts": datetime.now(timezone.utc).isoformat(),
        "phase": phase,
        "source_id": source_id,
        "decision": decision,
        "reason": reason,
    })


def log_bootstrap(source_id: str, status: str, **extra) -> None:
    append_jsonl(bootstrap_path(), {
        "ts": datetime.now(timezone.utc).isoformat(),
        "source_id": source_id,
        "status": status,
        **extra,
    })


def _sources_yaml_path() -> Path:
    return SCENARIO_ROOT / "sources.yaml"


def _load_sources_yaml() -> dict:
    import yaml
    p = _sources_yaml_path()
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text()) or {}


def _save_sources_yaml(doc: dict) -> None:
    import yaml
    _sources_yaml_path().write_text(yaml.safe_dump(doc, sort_keys=False))


def set_last_extracted(source_id: str, ts: str | None = None) -> None:
    ts = ts or datetime.now(timezone.utc).isoformat()
    doc = _load_sources_yaml()
    changed = False
    for s in doc.get("sources", []) or []:
        if s.get("id") == source_id:
            scope = s.setdefault("time_scope", {})
            if scope.get("last_extracted") != ts:
                scope["last_extracted"] = ts
                changed = True
            break
    if changed:
        _save_sources_yaml(doc)


def mark_source_status(source_id: str, status: str, reason: str | None = None) -> None:
    doc = _load_sources_yaml()
    changed = False
    for s in doc.get("sources", []) or []:
        if s.get("id") == source_id:
            if s.get("implementation_status") != status:
                s["implementation_status"] = status
                changed = True
            if reason:
                notes = s.setdefault("notes", []) or []
                tagline = f"[{status}] {reason}"
                if not any(tagline in (str(n) or "") for n in notes):
                    notes.append(tagline)
                    changed = True
            break
    if changed:
        _save_sources_yaml(doc)
    log_decision("bootstrap", source_id, status, reason or status)


def fetch_with_retry(client: httpx.Client, method: str, url: str, **kw) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(5):
        try:
            resp = client.request(method, url, timeout=120, **kw)
        except httpx.TimeoutException as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(2 ** attempt)
            continue
        except httpx.RequestError as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(min(2 ** attempt + random.random(), 30))
            continue
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            time.sleep(min(2 ** attempt + random.random(), 120))
            last_exc = httpx.HTTPStatusError(f"{resp.status_code}", request=resp.request, response=resp)
            continue
        if 400 <= resp.status_code < 500 and attempt == 0:
            time.sleep(1)
            last_exc = httpx.HTTPStatusError(f"{resp.status_code}", request=resp.request, response=resp)
            continue
        return resp
    if last_exc:
        raise last_exc
    return resp


def stream_to_file(client: httpx.Client, url: str, dest: Path, chunk_size: int = 1024 * 1024) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_exc = None
    for attempt in range(3):
        try:
            with client.stream("GET", url, timeout=600, follow_redirects=True, headers=BROWSER_HEADERS) as r:
                r.raise_for_status()
                tmp = dest.with_suffix(dest.suffix + ".part")
                written = 0
                with tmp.open("wb") as fh:
                    for chunk in r.iter_bytes(chunk_size):
                        fh.write(chunk)
                        written += len(chunk)
                tmp.replace(dest)
                return written
        except (httpx.HTTPError, OSError) as exc:
            last_exc = exc
            time.sleep(2 ** attempt)
    raise last_exc


def sha16(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha16_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def iter_months(start: str, end: str) -> Iterator[str]:
    y, m = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    while (y, m) <= (ey, em):
        yield f"{y:04d}-{m:02d}"
        m += 1
        if m > 12:
            y, m = y + 1, 1


def iter_years(start: str | int, end: str | int) -> Iterator[int]:
    s = int(str(start)[:4])
    e = int(str(end)[:4])
    yield from range(s, e + 1)


def raw_dir(layer: str, source_id: str) -> Path:
    p = DATASETS / layer / "raw" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def tables_dir(layer: str, source_id: str) -> Path:
    p = DATASETS / layer / "tables" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def doc_raw_dir(layer: str, source_id: str) -> Path:
    p = DOCUMENTS / layer / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


SUSPICIOUS_BOUNDARY_BYTES = (512 * 1024, 1024 * 1024, 2 * 1024 * 1024, 4 * 1024 * 1024, 8 * 1024 * 1024)


def check_pdf_eof(path: Path) -> bool:
    try:
        size = path.stat().st_size
        if size < 16:
            return False
        with path.open("rb") as fh:
            fh.seek(max(0, size - 1024))
            tail = fh.read()
        return b"%%EOF" in tail
    except OSError:
        return False


_TAG_RE = re.compile(rb"<[^>]+>")
_SCRIPT_RE = re.compile(rb"<script[^>]*>.*?</script>", re.DOTALL | re.IGNORECASE)
_STYLE_RE = re.compile(rb"<style[^>]*>.*?</style>", re.DOTALL | re.IGNORECASE)


def check_html_visible_text_bytes(path: Path, min_bytes: int = 4 * 1024) -> int:
    try:
        data = path.read_bytes()
    except OSError:
        return 0
    data = _SCRIPT_RE.sub(b"", data)
    data = _STYLE_RE.sub(b"", data)
    data = _TAG_RE.sub(b" ", data)
    return len(data.strip())


def is_suspicious_size(size: int, tolerance: int = 256) -> bool:
    return any(abs(size - b) <= tolerance for b in SUSPICIOUS_BOUNDARY_BYTES)


def integrity_check(path: Path, kind: str) -> tuple[bool, str]:
    if not path.exists():
        return False, "missing_file"
    size = path.stat().st_size
    if size == 0:
        return False, "empty_file"
    if is_suspicious_size(size):
        return False, f"suspicious_boundary_size_{size}"
    if kind == "pdf":
        if not check_pdf_eof(path):
            return False, "pdf_no_eof"
    elif kind == "html":
        vt = check_html_visible_text_bytes(path)
        if vt < 4 * 1024:
            return False, f"html_low_visible_text_{vt}"
    elif kind == "zip":
        with path.open("rb") as fh:
            head = fh.read(4)
        if head[:2] != b"PK":
            return False, "zip_no_PK_magic"
    elif kind == "json":
        try:
            with path.open("rb") as fh:
                first = fh.read(1)
            if first not in (b"{", b"["):
                return False, "json_no_brace_start"
        except OSError:
            return False, "json_unreadable"
    elif kind == "csv":
        with path.open("rb") as fh:
            head = fh.read(64 * 1024)
        if b"\n" not in head:
            return False, "csv_no_newline_in_head"
    return True, "ok"


WAYBACK_AVAILABLE = "https://archive.org/wayback/available"


def wayback_lookup(client: httpx.Client, url: str, target_date: str | None = None) -> str | None:
    params: dict[str, str] = {"url": url}
    if target_date:
        params["timestamp"] = target_date
    try:
        resp = client.get(WAYBACK_AVAILABLE, params=params, timeout=30, headers=BROWSER_HEADERS)
        resp.raise_for_status()
        data = resp.json()
        snap = (data.get("archived_snapshots") or {}).get("closest") or {}
        if snap.get("available") and snap.get("url"):
            wb = str(snap["url"])
            return re.sub(r"(/web/\d+)/", r"\1id_/", wb, count=1)
    except (httpx.HTTPError, ValueError):
        pass
    return None


def fetch_via_wayback(client: httpx.Client, url: str, dest: Path, target_date: str | None = None) -> str | None:
    wb_url = wayback_lookup(client, url, target_date)
    if not wb_url:
        return None
    try:
        n = stream_to_file(client, wb_url, dest)
        if n > 0:
            return wb_url
    except (httpx.HTTPError, OSError):
        pass
    return None


HUB_AIRPORTS: list[dict] = [
    {"icao": "KATL", "iata": "ATL", "name": "Hartsfield-Jackson Atlanta",   "station_id": "72219013874"},
    {"icao": "KORD", "iata": "ORD", "name": "Chicago O'Hare",               "station_id": "72530094846"},
    {"icao": "KDFW", "iata": "DFW", "name": "Dallas/Fort Worth",            "station_id": "72259003927"},
    {"icao": "KDEN", "iata": "DEN", "name": "Denver International",         "station_id": "72565003017"},
    {"icao": "KLAX", "iata": "LAX", "name": "Los Angeles International",    "station_id": "72295023174"},
    {"icao": "KCLT", "iata": "CLT", "name": "Charlotte Douglas",            "station_id": "72314013881"},
    {"icao": "KMCO", "iata": "MCO", "name": "Orlando International",        "station_id": "72205012815"},
    {"icao": "KLAS", "iata": "LAS", "name": "Harry Reid (Las Vegas)",       "station_id": "72386023169"},
    {"icao": "KPHX", "iata": "PHX", "name": "Phoenix Sky Harbor",           "station_id": "72278023183"},
    {"icao": "KMIA", "iata": "MIA", "name": "Miami International",          "station_id": "72202012839"},
    {"icao": "KSEA", "iata": "SEA", "name": "Seattle-Tacoma",               "station_id": "72793024233"},
    {"icao": "KIAH", "iata": "IAH", "name": "Houston George Bush",          "station_id": "72243012960"},
    {"icao": "KJFK", "iata": "JFK", "name": "New York JFK",                 "station_id": "74486094789"},
    {"icao": "KEWR", "iata": "EWR", "name": "Newark Liberty",               "station_id": "72502014734"},
    {"icao": "KSFO", "iata": "SFO", "name": "San Francisco International",  "station_id": "72494023234"},
    {"icao": "KBOS", "iata": "BOS", "name": "Boston Logan",                 "station_id": "72509014739"},
    {"icao": "KMSP", "iata": "MSP", "name": "Minneapolis-St Paul",          "station_id": "72658014922"},
    {"icao": "KFLL", "iata": "FLL", "name": "Fort Lauderdale-Hollywood",    "station_id": "72203412849"},
    {"icao": "KDTW", "iata": "DTW", "name": "Detroit Metropolitan",         "station_id": "72537094847"},
    {"icao": "KLGA", "iata": "LGA", "name": "New York LaGuardia",           "station_id": "72503014732"},
    {"icao": "KPHL", "iata": "PHL", "name": "Philadelphia International",   "station_id": "72408013739"},
    {"icao": "KBWI", "iata": "BWI", "name": "Baltimore-Washington",         "station_id": "72406093721"},
    {"icao": "KSLC", "iata": "SLC", "name": "Salt Lake City",               "station_id": "72572024127"},
    {"icao": "KIAD", "iata": "IAD", "name": "Washington Dulles",            "station_id": "72403093738"},
    {"icao": "KDCA", "iata": "DCA", "name": "Reagan National",              "station_id": "72405013743"},
]
