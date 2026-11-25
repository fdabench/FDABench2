from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import httpx

SCENARIO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = SCENARIO_ROOT / "output"
DATASETS_ROOT = OUTPUT_ROOT / "datasets"
DOCUMENTS_ROOT = OUTPUT_ROOT / "documents"
SUMMARY_ROOT = OUTPUT_ROOT / "summary"

USER_AGENT = (
    "archive us_retail_banking_supervision fetcher / contact: research@example.org"
)

logger = logging.getLogger("us_retail_banking_supervision")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(name)s — %(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)


SUSPICIOUS_SIZES = [512 * 1024, 1024 * 1024, 2 * 1024 * 1024, 4 * 1024 * 1024, 8 * 1024 * 1024]
SUSPICIOUS_TOLERANCE = 256


def is_suspicious_size(n: int) -> bool:
    return any(abs(n - s) <= SUSPICIOUS_TOLERANCE for s in SUSPICIOUS_SIZES)


def pdf_integrity_ok(data: bytes) -> tuple[bool, str]:
    if len(data) < 1024:
        return False, f"pdf_too_small_{len(data)}"
    if b"%%EOF" not in data[-2048:]:
        return False, "pdf_missing_eof"
    if is_suspicious_size(len(data)):
        return False, f"pdf_suspicious_size_{len(data)}"
    return True, "ok"


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.DOTALL | re.IGNORECASE)


def html_integrity_ok(data: bytes, min_visible_bytes: int = 4096) -> tuple[bool, str]:
    if len(data) < 512:
        return False, f"html_too_small_{len(data)}"
    text = data.decode("utf-8", errors="replace")
    text = _HTML_SCRIPT_STYLE_RE.sub("", text)
    visible = _HTML_TAG_RE.sub("", text)
    visible_bytes = len(visible.encode("utf-8"))
    if visible_bytes < min_visible_bytes:
        return False, f"html_visible_text_too_small_{visible_bytes}"
    if is_suspicious_size(len(data)):
        return False, f"html_suspicious_size_{len(data)}"
    return True, "ok"


def md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


@dataclass
class FetchResult:
    url: str
    status: int
    content: bytes
    elapsed_s: float
    error: str | None = None


def http_get(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
    max_retries: int = 4,
    backoff_base: float = 2.0,
    rate_limit_s: float = 0.3,
) -> FetchResult:
    h = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if headers:
        h.update(headers)
    time.sleep(rate_limit_s)
    start = time.monotonic()
    last_err: str | None = None
    for attempt in range(max_retries):
        try:
            with httpx.Client(http2=False, follow_redirects=True, timeout=timeout) as c:
                r = c.get(url, headers=h)
            elapsed = time.monotonic() - start
            if r.status_code in (200, 201):
                return FetchResult(url=url, status=r.status_code, content=r.content, elapsed_s=elapsed)
            if r.status_code in (429, 502, 503, 504):
                last_err = f"http_{r.status_code}"
                time.sleep(backoff_base ** attempt)
                continue
            return FetchResult(url=url, status=r.status_code, content=r.content, elapsed_s=elapsed, error=f"http_{r.status_code}")
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as e:
            last_err = type(e).__name__
            time.sleep(backoff_base ** attempt)
    return FetchResult(url=url, status=0, content=b"", elapsed_s=time.monotonic() - start, error=last_err or "exhausted_retries")


@dataclass
class ManifestEntry:
    source_id: str
    slice_key: str
    status: str
    retrieved_at: str
    url: str
    bytes: int = 0
    sha16: str = ""
    md5: str = ""
    integrity_reason: str | None = None
    binds_demand: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


def manifest_path(layer: str) -> Path:
    p = DATASETS_ROOT / layer / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def append_manifest(entry: ManifestEntry, layer: str) -> None:
    p = manifest_path(layer)
    payload = {k: v for k, v in asdict(entry).items() if v not in (None, [], {}, "")}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def already_done(layer: str, source_id: str, slice_key: str) -> bool:
    p = manifest_path(layer)
    if not p.exists():
        return False
    needle = f'"source_id": "{source_id}"'
    needle2 = f'"slice_key": "{slice_key}"'
    needle3 = '"status": "ok"'
    with p.open("r", encoding="utf-8") as f:
        for line in f:
            if needle in line and needle2 in line and needle3 in line:
                return True
    return False


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def write_decision(decision: str, **extra: Any) -> None:
    p = SUMMARY_ROOT / "decisions.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": now_iso(), "decision": decision, **extra}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def append_bootstrap_log(source_id: str, status: str, **extra: Any) -> None:
    p = SUMMARY_ROOT / "bootstrap.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": now_iso(), "source_id": source_id, "status": status, **extra}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
