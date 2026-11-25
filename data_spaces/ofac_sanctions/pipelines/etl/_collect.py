from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import httpx

SCENARIO_ROOT = Path(__file__).resolve().parent.parent
SCENARIO_ID = "ofac_sanctions"

WINDOW_START = "2015-01"
WINDOW_END = "2026-04"

UA = "archive ofac_sanctions bootstrap (research)"


def manifest_path(layer: str) -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / layer / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def doc_manifest_path(layer: str, source_id: str) -> Path:
    p = SCENARIO_ROOT / "output" / "documents" / layer / source_id / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def failure_path(layer: str, source_id: str) -> Path:
    p = SCENARIO_ROOT / "output" / "documents" / layer / source_id / "manifest_failures.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def decisions_path() -> Path:
    p = SCENARIO_ROOT / "output" / "summary" / "decisions.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def bootstrap_jsonl_path() -> Path:
    p = SCENARIO_ROOT / "output" / "summary" / "bootstrap.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    with path.open("a") as fh:
        fh.write(json.dumps(row, default=str) + "\n")


def already_ok(mpath: Path, source_id: str, slice_key: str) -> bool:
    if not mpath.exists():
        return False
    for line in mpath.read_text().splitlines():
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


def record_dataset_slice(layer: str, source_id: str, slice_key: str, status: str, **extra: Any) -> None:
    append_jsonl(manifest_path(layer), {
        "source_id": source_id,
        "slice_key": slice_key,
        "status": status,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        **extra,
    })


def record_doc_slice(layer: str, source_id: str, slice_key: str, status: str, **extra: Any) -> None:
    append_jsonl(doc_manifest_path(layer, source_id), {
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


def record_failure(layer: str, source_id: str, url: str, reason: str, **extra: Any) -> None:
    append_jsonl(failure_path(layer, source_id), {
        "url": url,
        "reason": reason,
        "ts": datetime.now(timezone.utc).isoformat(),
        **extra,
    })


def make_client(timeout: float = 60.0) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": UA},
        follow_redirects=True,
        timeout=timeout,
    )


def fetch_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_attempts: int = 5,
    **kw: Any,
) -> httpx.Response:
    last_exc: Exception | None = None
    resp: httpx.Response | None = None
    for attempt in range(max_attempts):
        try:
            resp = client.request(method, url, **kw)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(min(2 ** attempt, 30))
            continue
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            time.sleep(min(2 ** attempt + random.random(), 120))
            continue
        if 400 <= resp.status_code < 500 and attempt == 0 and resp.status_code != 404:
            time.sleep(1)
            continue
        return resp
    if resp is not None:
        return resp
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"fetch_with_retry exhausted: {url}")


def polite_sleep(base: float = 0.5) -> None:
    time.sleep(base + random.random() * 0.5)


_BUFFER_BOUNDS = [512 * 1024, 1024 * 1024, 2 * 1024 * 1024, 4 * 1024 * 1024, 8 * 1024 * 1024]


def check_pdf(content: bytes) -> tuple[bool, str]:
    if len(content) < 1024:
        return False, "pdf_too_small"
    if b"%%EOF" not in content[-1024:]:
        return False, "pdf_missing_eof"
    for b in _BUFFER_BOUNDS:
        if abs(len(content) - b) <= 256:
            return False, f"suspicious_size_{b}"
    return True, ""


def check_html(content: bytes, min_visible_bytes: int = 2048) -> tuple[bool, str]:
    text = content.decode("utf-8", errors="ignore")
    text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    visible = re.sub(r"\s+", " ", text).strip()
    if len(visible.encode("utf-8")) < min_visible_bytes:
        return False, f"html_too_small_{len(visible)}"
    for b in _BUFFER_BOUNDS:
        if abs(len(content) - b) <= 256:
            return False, f"suspicious_size_{b}"
    return True, ""


def check_xml(content: bytes) -> tuple[bool, str]:
    if len(content) < 100:
        return False, "xml_too_small"
    for b in _BUFFER_BOUNDS:
        if abs(len(content) - b) <= 256:
            return False, f"suspicious_size_{b}"
    return True, ""


def check_json(content: bytes) -> tuple[bool, str]:
    try:
        json.loads(content)
    except Exception as exc:
        return False, f"json_parse_fail:{exc}"
    for b in _BUFFER_BOUNDS:
        if abs(len(content) - b) <= 256:
            return False, f"suspicious_size_{b}"
    return True, ""


def sha16(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()[:16]


def md5hex(content: bytes) -> str:
    return hashlib.md5(content).hexdigest()


class Md5Tracker:
    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], dict[str, str]] = {}

    def check(self, source_id: str, kind: str, filename: str, content: bytes) -> tuple[bool, str]:
        key = (source_id, kind)
        m = md5hex(content)
        if key not in self._seen:
            self._seen[key] = {}
        seen = self._seen[key]
        if m in seen and seen[m] != filename:
            return False, f"md5_duplicate_of_{seen[m]}"
        seen[m] = filename
        return True, m


def detect_script(text: str) -> str:
    if not text:
        return "Latin"
    block_counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        if 0x0400 <= cp <= 0x04FF or 0x0500 <= cp <= 0x052F:
            block_counts["Cyrillic"] = block_counts.get("Cyrillic", 0) + 1
        elif 0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F:
            block_counts["Arabic"] = block_counts.get("Arabic", 0) + 1
        elif 0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFF:
            block_counts["Persian"] = block_counts.get("Persian", 0) + 1
        elif (0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF
              or 0x3000 <= cp <= 0x303F or 0xFF00 <= cp <= 0xFFEF):
            block_counts["Chinese"] = block_counts.get("Chinese", 0) + 1
        elif 0x0000 <= cp <= 0x024F:
            block_counts["Latin"] = block_counts.get("Latin", 0) + 1
        else:
            block_counts["other"] = block_counts.get("other", 0) + 1
    if not block_counts:
        return "Latin"
    dominant = max(block_counts, key=lambda k: block_counts[k])
    if dominant == "Arabic" and block_counts.get("Persian", 0) > block_counts.get("Arabic", 0):
        dominant = "Persian"
    return dominant


def iter_years(start: str, end: str) -> Iterator[int]:
    sy, ey = int(start[:4]), int(end[:4])
    for y in range(sy, ey + 1):
        yield y


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = fieldnames or list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def write_parquet(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    import pyarrow as pa
    import pyarrow.parquet as pq
    path.parent.mkdir(parents=True, exist_ok=True)
    tbl = pa.Table.from_pylist(rows)
    pq.write_table(tbl, path, compression="zstd")


def write_tables(
    out_dir: Path,
    stem: str,
    rows: list[dict[str, Any]],
    size_hint_mb: float = 0.0,
) -> None:
    if not rows:
        return
    if size_hint_mb > 50 or len(rows) > 500_000:
        write_parquet(out_dir / f"{stem}.parquet", rows)
    else:
        write_csv(out_dir / f"{stem}.csv", rows)
        write_parquet(out_dir / f"{stem}.parquet", rows)


def record_bootstrap_row(
    source_id: str,
    started_at: str,
    finished_at: str,
    slice_count_expected: int,
    slice_count_ok: int,
    slice_count_failed: int,
    status: str,
    notes: str = "",
) -> None:
    append_jsonl(bootstrap_jsonl_path(), {
        "source_id": source_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "slice_count_expected": slice_count_expected,
        "slice_count_ok": slice_count_ok,
        "slice_count_failed": slice_count_failed,
        "status": status,
        "notes": notes,
    })


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
