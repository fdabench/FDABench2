from __future__ import annotations

import hashlib
import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Iterator
from urllib.parse import urlsplit

import httpx


SCENARIO_ROOT = Path(__file__).resolve().parent.parent
SCENARIO_ID = "eu_electricity_market"


def output_root() -> Path:
    return SCENARIO_ROOT / "output"


def manifest_path(layer: str) -> Path:
    p = output_root() / "datasets" / layer / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def decisions_path() -> Path:
    p = output_root() / "summary" / "decisions.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def bootstrap_path() -> Path:
    p = output_root() / "summary" / "bootstrap.jsonl"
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
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (
            r.get("source_id") == source_id
            and r.get("slice_key") == slice_key
            and r.get("status") == "ok"
        ):
            return True
    return False


def record_slice(
    layer: str,
    source_id: str,
    slice_key: str,
    status: str,
    **extra,
) -> None:
    append_jsonl(
        manifest_path(layer),
        {
            "source_id": source_id,
            "slice_key": slice_key,
            "status": status,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            **extra,
        },
    )


def log_decision(
    phase: str,
    source_id: str | None,
    decision: str,
    reason: str,
    **extra,
) -> None:
    append_jsonl(
        decisions_path(),
        {
            "ts": datetime.now(timezone.utc).isoformat(),
            "phase": phase,
            "source_id": source_id,
            "decision": decision,
            "reason": reason,
            **extra,
        },
    )


def log_bootstrap(source_id: str, status: str, **extra) -> None:
    append_jsonl(
        bootstrap_path(),
        {
            "ts": datetime.now(timezone.utc).isoformat(),
            "source_id": source_id,
            "status": status,
            **extra,
        },
    )


_RATE_LIMITS_PER_SEC: dict[str, float] = {
    "api.energy-charts.info": 0.25,
    "archive-api.open-meteo.com": 2.0,
    "ec.europa.eu": 1.0,
    "eur-lex.europa.eu": 0.5,
    "www.acer.europa.eu": 0.5,
    "www.cre.fr": 0.5,
    "www.bundesnetzagentur.de": 0.5,
    "www.ofgem.gov.uk": 0.5,
    "www.cnmc.es": 0.5,
}
_DEFAULT_RPS = 1.0
_LAST_HIT: dict[str, float] = {}


def _wait_for_host(host: str) -> None:
    rps = _RATE_LIMITS_PER_SEC.get(host, _DEFAULT_RPS)
    min_interval = 1.0 / rps
    now = time.monotonic()
    last = _LAST_HIT.get(host, 0.0)
    elapsed = now - last
    if elapsed < min_interval:
        time.sleep(min_interval - elapsed)
    _LAST_HIT[host] = time.monotonic()


def fetch_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_attempts: int = 8,
    timeout: float = 60.0,
    **kw,
) -> httpx.Response:
    host = urlsplit(url).hostname or ""
    last_exc: Exception | None = None
    last_resp: httpx.Response | None = None
    for attempt in range(max_attempts):
        if host:
            _wait_for_host(host)
        try:
            resp = client.request(method, url, timeout=timeout, **kw)
        except httpx.TimeoutException as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(min(2 ** attempt, 30))
            continue
        except httpx.RequestError as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(min(2 ** attempt, 30))
            continue
        last_resp = resp
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            time.sleep(min(2 ** attempt + random.random(), 120))
            continue
        if resp.status_code == 202:
            time.sleep(min(3 + 2 ** attempt, 60))
            continue
        if 400 <= resp.status_code < 500 and attempt == 0 and resp.status_code != 401 and resp.status_code != 403:
            time.sleep(1)
            continue
        return resp
    if last_exc is not None and last_resp is None:
        raise last_exc
    if last_resp is None:
        raise RuntimeError(f"no response from {url}")
    return last_resp


def iter_months(start: str, end: str) -> Iterator[str]:
    y, m = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    while (y, m) <= (ey, em):
        yield f"{y:04d}-{m:02d}"
        m += 1
        if m > 12:
            y, m = y + 1, 1


def iter_years(start: str, end: str) -> Iterator[str]:
    sy = int(str(start)[:4])
    ey = int(str(end)[:4])
    for y in range(sy, ey + 1):
        yield str(y)


def month_bounds_utc(month_str: str) -> tuple[str, str]:
    y, m = int(month_str[:4]), int(month_str[5:7])
    start = datetime(y, m, 1, tzinfo=timezone.utc)
    if m == 12:
        end = datetime(y + 1, 1, 1, tzinfo=timezone.utc)
    else:
        end = datetime(y, m + 1, 1, tzinfo=timezone.utc)
    return start.isoformat().replace("+00:00", "Z"), end.isoformat().replace("+00:00", "Z")


def month_bounds_dates(month_str: str) -> tuple[str, str]:
    y, m = int(month_str[:4]), int(month_str[5:7])
    start = datetime(y, m, 1)
    if m == 12:
        end = datetime(y + 1, 1, 1) - timedelta(days=1)
    else:
        end = datetime(y, m + 1, 1) - timedelta(days=1)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


COUNTRIES: list[dict] = [
    {"iso2": "DE", "ec_country": "de", "bidding_zone": "DE-LU", "zone_label": "DE-LU",  "capital": ("Berlin",     52.520, 13.405)},
    {"iso2": "FR", "ec_country": "fr", "bidding_zone": "FR",    "zone_label": "FR",     "capital": ("Paris",      48.8566, 2.3522)},
    {"iso2": "NL", "ec_country": "nl", "bidding_zone": "NL",    "zone_label": "NL",     "capital": ("Amsterdam",  52.3676, 4.9041)},
    {"iso2": "BE", "ec_country": "be", "bidding_zone": "BE",    "zone_label": "BE",     "capital": ("Brussels",   50.8503, 4.3517)},
    {"iso2": "IT", "ec_country": "it", "bidding_zone": "IT-North", "zone_label": "IT-NORD", "capital": ("Rome", 41.9028, 12.4964)},
    {"iso2": "ES", "ec_country": "es", "bidding_zone": "ES",    "zone_label": "ES",     "capital": ("Madrid",     40.4168, -3.7038)},
    {"iso2": "PL", "ec_country": "pl", "bidding_zone": "PL",    "zone_label": "PL",     "capital": ("Warsaw",     52.2297, 21.0122)},
    {"iso2": "AT", "ec_country": "at", "bidding_zone": "AT",    "zone_label": "AT",     "capital": ("Vienna",     48.2082, 16.3738)},
    {"iso2": "NO", "ec_country": "no", "bidding_zone": "NO2",   "zone_label": "NO2",    "capital": ("Oslo",       59.9139, 10.7522)},
    {"iso2": "SE", "ec_country": "se", "bidding_zone": "SE3",   "zone_label": "SE3",    "capital": ("Stockholm",  59.3293, 18.0686)},
]


def country_index() -> dict[str, dict]:
    return {c["iso2"]: c for c in COUNTRIES}


def sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
