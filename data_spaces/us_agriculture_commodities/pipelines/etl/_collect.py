from __future__ import annotations

import hashlib
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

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
    written = 0
    last_exc = None
    for attempt in range(3):
        try:
            with client.stream("GET", url, timeout=300, follow_redirects=True) as r:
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


def iter_weeks(start_date: str, end_date: str, weekday: int = 1) -> Iterator[str]:
    from datetime import date, timedelta
    sy, sm, sd = (int(x) for x in start_date.split("-"))
    ey, em, ed = (int(x) for x in end_date.split("-"))
    cur = date(sy, sm, sd)
    end = date(ey, em, ed)
    while cur.weekday() != weekday:
        cur += timedelta(days=1)
    while cur <= end:
        yield cur.isoformat()
        cur += timedelta(days=7)


def integrity_check_pdf(path: Path) -> tuple[bool, str]:
    try:
        size = path.stat().st_size
        if size < 1024:
            return False, f"pdf_too_small_{size}"
        with path.open("rb") as fh:
            fh.seek(max(0, size - 1024))
            tail = fh.read()
        if b"%%EOF" not in tail:
            return False, "pdf_missing_eof"
        for boundary in (512 * 1024, 1024 * 1024, 2 * 1024 * 1024, 4 * 1024 * 1024, 8 * 1024 * 1024):
            if abs(size - boundary) <= 256:
                return False, f"pdf_suspicious_size_{size}_near_{boundary}"
        return True, "ok"
    except OSError as exc:
        return False, f"pdf_io_{exc}"


def integrity_check_html(path: Path, min_visible_bytes: int = 4096) -> tuple[bool, str]:
    import re as _re
    try:
        b = path.read_bytes()
        s = b.decode("utf-8", errors="replace")
        s = _re.sub(r"<script[^>]*>.*?</script>", "", s, flags=_re.DOTALL | _re.IGNORECASE)
        s = _re.sub(r"<style[^>]*>.*?</style>", "", s, flags=_re.DOTALL | _re.IGNORECASE)
        s = _re.sub(r"<[^>]+>", "", s)
        visible = s.encode("utf-8", errors="replace")
        if len(visible) < min_visible_bytes:
            return False, f"html_visible_only_{len(visible)}"
        return True, "ok"
    except OSError as exc:
        return False, f"html_io_{exc}"


CURATED_COMMODITIES_NASS = [
    "CORN", "SOYBEANS", "WHEAT", "COTTON", "RICE", "SORGHUM",
    "CATTLE", "HOGS", "MILK",
]

CURATED_CFTC_MARKET_CODES = {
    "002602": ("CORN", "CME-CBT"),
    "007601": ("SOYBEAN_OIL", "CME-CBT"),
    "026603": ("SOYBEANS", "CME-CBT"),
    "001602": ("WHEAT_SRW", "CME-CBT"),
    "001626": ("WHEAT_HRSPRING", "MGEX"),
    "033661": ("COTTON_NO2", "ICE-US"),
    "039601": ("ROUGH_RICE", "CME-CBT"),
    "057642": ("LIVE_CATTLE", "CME"),
    "061641": ("FEEDER_CATTLE", "CME"),
    "054642": ("LEAN_HOGS", "CME"),
    "052641": ("MILK_CL3", "CME"),
}


def raw_dir(layer: str, source_id: str) -> Path:
    p = DATASETS / layer / "raw" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def tables_dir(layer: str, source_id: str) -> Path:
    p = DATASETS / layer / "tables" / source_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def doc_raw_dir(layer: str, source_id: str) -> Path:
    p = DOCUMENTS / layer / source_id / "raw"
    p.mkdir(parents=True, exist_ok=True)
    return p
