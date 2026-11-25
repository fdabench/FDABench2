from __future__ import annotations

import hashlib
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import httpx

SCENARIO_ROOT = Path(__file__).resolve().parent.parent


def manifest_path(layer: str) -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / layer / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def decisions_path() -> Path:
    p = SCENARIO_ROOT / "output" / "summary" / "decisions.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def bootstrap_path() -> Path:
    p = SCENARIO_ROOT / "output" / "summary" / "bootstrap.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def append_jsonl(path: Path, row: dict) -> None:
    with path.open("a") as fh:
        fh.write(json.dumps(row, default=str) + "\n")


def already_ok(layer: str, source_id: str, slice_key: str) -> bool:
    p = manifest_path(layer)
    if not p.exists():
        return False
    for line in p.read_text().splitlines():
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
    resp: httpx.Response | None = None
    for attempt in range(5):
        try:
            resp = client.request(method, url, timeout=120, **kw)
        except httpx.TimeoutException as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(2 ** attempt)
            continue
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(2 ** attempt)
            continue
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            time.sleep(min(2 ** attempt + random.random(), 120))
            continue
        if 400 <= resp.status_code < 500 and attempt == 0:
            time.sleep(1)
            continue
        return resp
    if last_exc:
        raise last_exc
    if resp is None:
        raise RuntimeError(f"no response after retries: {url}")
    return resp


def stream_download(client: httpx.Client, url: str, dest: Path) -> tuple[int, str]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")

    last_exc: Exception | None = None
    for attempt in range(5):
        h = hashlib.sha256()
        total = 0
        try:
            with client.stream("GET", url, timeout=300) as resp:
                if resp.status_code in (403, 429) or 500 <= resp.status_code < 600:
                    delay = min(2 ** attempt + random.random() * 2, 120)
                    time.sleep(delay)
                    continue
                resp.raise_for_status()
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        fh.write(chunk)
                        h.update(chunk)
                        total += len(chunk)
            tmp.rename(dest)
            return total, h.hexdigest()[:16]
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt >= 4:
                break
            time.sleep(min(2 ** attempt, 60))
    if last_exc:
        raise last_exc
    raise RuntimeError(f"stream_download exhausted retries: {url}")


def iter_months(start: str, end: str) -> Iterator[str]:
    y, m = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    while (y, m) <= (ey, em):
        yield f"{y:04d}-{m:02d}"
        m += 1
        if m > 12:
            y, m = y + 1, 1


def month_bounds(ym: str) -> tuple[str, str]:
    y, m = int(ym[:4]), int(ym[5:7])
    if m == 12:
        ny, nm = y + 1, 1
    else:
        ny, nm = y, m + 1
    from datetime import date, timedelta
    start = date(y, m, 1).isoformat()
    end = (date(ny, nm, 1) - timedelta(days=1)).isoformat()
    return start, end
