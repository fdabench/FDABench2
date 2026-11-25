from __future__ import annotations

import hashlib
import json
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

import httpx

SCENARIO_ROOT = Path(__file__).resolve().parent.parent

DATASETS = SCENARIO_ROOT / "output" / "datasets"
DOCUMENTS = SCENARIO_ROOT / "output" / "documents"
SUMMARY = SCENARIO_ROOT / "output" / "summary"
SCHEMA = SCENARIO_ROOT / "output" / "schema"
SQLITE = SCENARIO_ROOT / "output" / "sqlite"
NOTES = SCENARIO_ROOT / "notes"

for p in (SUMMARY, SCHEMA, SQLITE, NOTES, DATASETS, DOCUMENTS):
    p.mkdir(parents=True, exist_ok=True)

USER_AGENT = "archive-ny_labor_market/1.0 (research; contact: research@example.org)"

DEFAULT_HEADERS = {"User-Agent": USER_AGENT}


def manifest_path(layer: str) -> Path:
    p = DATASETS / layer / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def doc_manifest_path(layer: str) -> Path:
    p = DOCUMENTS / layer / "_manifest.jsonl"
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


def already_ok(layer: str, source_id: str, slice_key: str, *, doc: bool = False) -> bool:
    path = doc_manifest_path(layer) if doc else manifest_path(layer)
    if not path.exists():
        return False
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (r.get("source_id") == source_id
                and r.get("slice_key") == slice_key
                and r.get("status") == "ok"):
            return True
    return False


def record_slice(layer: str, source_id: str, slice_key: str, status: str,
                 *, doc: bool = False, **extra) -> None:
    path = doc_manifest_path(layer) if doc else manifest_path(layer)
    append_jsonl(path, {
        "source_id": source_id,
        "slice_key": slice_key,
        "status": status,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        **extra,
    })


def log_decision(phase: str, source_id: str | None, decision: str, reason: str) -> None:
    append_jsonl(decisions_path(), {
        "ts": datetime.now(timezone.utc).isoformat(),
        "phase": phase, "source_id": source_id,
        "decision": decision, "reason": reason,
    })


def log_bootstrap(source_id: str, status: str, **extra) -> None:
    append_jsonl(bootstrap_path(), {
        "ts": datetime.now(timezone.utc).isoformat(),
        "source_id": source_id, "status": status, **extra,
    })


def fetch_with_retry(client: httpx.Client, method: str, url: str, **kw) -> httpx.Response:
    last_exc: Exception | None = None
    last_resp: httpx.Response | None = None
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
        last_resp = resp
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            time.sleep(min(2 ** attempt + random.random(), 120))
            last_exc = httpx.HTTPStatusError(f"{resp.status_code}", request=resp.request, response=resp)
            continue
        if 400 <= resp.status_code < 500:
            return resp
        return resp
    if last_resp is not None:
        return last_resp
    if last_exc:
        raise last_exc
    raise RuntimeError(f"fetch_with_retry exhausted: {url}")


def stream_to_file(client: httpx.Client, url: str, dest: Path, *, chunk_size: int = 1024 * 1024) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    last_exc = None
    for attempt in range(3):
        try:
            with client.stream("GET", url, timeout=300, follow_redirects=True,
                               headers=DEFAULT_HEADERS) as r:
                r.raise_for_status()
                tmp = dest.with_suffix(dest.suffix + ".part")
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


def sha16_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


_BUFFER_BOUNDARIES = [512 * 1024, 1024 * 1024, 2 * 1024 * 1024,
                      4 * 1024 * 1024, 8 * 1024 * 1024]


def integrity_pdf(path: Path) -> tuple[bool, str]:
    size = path.stat().st_size
    if size < 1024:
        return False, "pdf_too_small"
    with path.open("rb") as fh:
        fh.seek(max(0, size - 1024))
        tail = fh.read()
    if b"%%EOF" not in tail:
        return False, "pdf_no_eof"
    for boundary in _BUFFER_BOUNDARIES:
        if abs(size - boundary) <= 256:
            return False, f"size_at_buffer_boundary_{boundary}"
    return True, "ok"


_TAG_RE = re.compile(rb"<[^>]+>", re.DOTALL)
_SCRIPT_RE = re.compile(rb"<script.*?</script>", re.DOTALL | re.IGNORECASE)
_STYLE_RE = re.compile(rb"<style.*?</style>", re.DOTALL | re.IGNORECASE)


def integrity_html(path: Path, *, min_visible_bytes: int = 4096) -> tuple[bool, str]:
    raw = path.read_bytes()
    if len(raw) < 1024:
        return False, "html_too_small"
    body = _SCRIPT_RE.sub(b"", raw)
    body = _STYLE_RE.sub(b"", body)
    body = _TAG_RE.sub(b"", body)
    visible = b" ".join(body.split())
    if len(visible) < min_visible_bytes:
        return False, f"html_visible_only_{len(visible)}b"
    return True, "ok"


def iter_months(start: str, end: str) -> Iterator[str]:
    y, m = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    while (y, m) <= (ey, em):
        yield f"{y:04d}-{m:02d}"
        m += 1
        if m > 12:
            y, m = y + 1, 1


def iter_years(start, end) -> Iterator[int]:
    s = int(str(start)[:4])
    e = int(str(end)[:4])
    yield from range(s, e + 1)


def iter_quarters(start: str, end: str) -> Iterator[tuple[int, int]]:
    def parse(s):
        if "Q" in s:
            y, q = s.split("-Q")
            return int(y), int(q)
        y, m = s.split("-")
        return int(y), (int(m) - 1) // 3 + 1
    sy, sq = parse(start)
    ey, eq = parse(end)
    while (sy, sq) <= (ey, eq):
        yield sy, sq
        sq += 1
        if sq > 4:
            sy += 1
            sq = 1


def iter_weeks_ending_saturday(start: str, end: str) -> Iterator[str]:
    def parse(s):
        if len(s) == 7:
            return datetime.strptime(s + "-01", "%Y-%m-%d").date()
        return datetime.strptime(s, "%Y-%m-%d").date()
    sd = parse(start)
    ed = parse(end)
    while sd.weekday() != 5:
        sd += timedelta(days=1)
    while sd <= ed:
        yield sd.isoformat()
        sd += timedelta(days=7)


def raw_dir(layer: str, source_id: str) -> Path:
    p = DATASETS / layer / "raw" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def tables_dir(layer: str, source_id: str) -> Path:
    p = DATASETS / layer / "tables" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def doc_dir(layer: str, source_id: str) -> Path:
    p = DOCUMENTS / layer / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def http_client(*, headers: dict | None = None) -> httpx.Client:
    h = dict(DEFAULT_HEADERS)
    if headers:
        h.update(headers)
    return httpx.Client(headers=h, follow_redirects=True)
