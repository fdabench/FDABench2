
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

import requests
import yaml
from bs4 import BeautifulSoup

SCENARIO_ID = "steam_public_user_behavior_foundation"
SCENARIO_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = SCENARIO_DIR / "output"
DATA_DIR = OUTPUT_DIR / "datasets"
TABLES_DIR = DATA_DIR / "tables"
DOCS_DIR = OUTPUT_DIR / "documents"
SCHEMA_DIR = OUTPUT_DIR / "schema"
SQLITE_DIR = OUTPUT_DIR / "sqlite"
SUMMARY_DIR = OUTPUT_DIR / "summary"
CACHE_DIR = SCENARIO_DIR / "cache"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
    "(datacollect; public research dataset; no auth)"
)


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def current_month() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stable_id(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode("utf-8", errors="ignore")).hexdigest()[:16]
    return f"{prefix}_{digest}"


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(SCENARIO_DIR))
    except ValueError:
        return str(path)


def http_get(url: str, *, params: dict[str, Any] | None = None, timeout: int = 60, retries: int = 3) -> requests.Response:
    last_exc: Exception | None = None
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
    }
    for attempt in range(retries):
        try:
            resp = requests.get(url, params=params, timeout=timeout, headers=headers, allow_redirects=True)
            resp.raise_for_status()
            return resp
        except Exception as exc:
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"HTTP fetch failed for {url}: {last_exc}")


def visible_text_bytes(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.extract()
    text = " ".join(soup.get_text(" ").split())
    return len(text.encode("utf-8"))


def save_bytes(source_id: str, layer: str, url: str, data: bytes, dst: Path, *, content_type: str = "") -> dict[str, Any]:
    ensure_dir(dst.parent)
    dst.write_bytes(data)
    sha = sha256_bytes(data)
    visible = ""
    if content_type.startswith("text/html") or dst.suffix.lower() in {".html", ".htm"}:
        visible = str(visible_text_bytes(data.decode("utf-8", errors="replace")))
    return {
        "source_id": source_id,
        "layer": layer,
        "url": url,
        "local_path": rel(dst),
        "bytes": len(data),
        "sha256": sha,
        "content_type": content_type,
        "visible_text_bytes": visible,
        "retrieved_at": now_utc(),
    }


def fetch_to_path(source_id: str, layer: str, url: str, dst: Path, *, params: dict[str, Any] | None = None) -> tuple[dict[str, Any], requests.Response]:
    resp = http_get(url, params=params)
    meta = save_bytes(
        source_id,
        layer,
        resp.url,
        resp.content,
        dst,
        content_type=resp.headers.get("content-type", ""),
    )
    return meta, resp


def write_json(path: Path, payload: Any) -> None:
    ensure_dir(path.parent)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def read_model_columns() -> dict[str, list[str]]:
    modeling = yaml.safe_load((SCENARIO_DIR / "modeling.yaml").read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for table in modeling.get("tables", []):
        cols: list[str] = []
        for c in table.get("primary_key") or []:
            if c not in cols:
                cols.append(c)
        for c in table.get("columns_minimum") or []:
            if c not in cols:
                cols.append(c)
        for fk in table.get("foreign_keys") or []:
            c = fk["column"]
            if c not in cols:
                cols.append(c)
        out[table["name"]] = cols
    return out


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
    ensure_dir(path.parent)
    seen: list[str] = []
    if columns:
        for c in columns:
            if c not in seen:
                seen.append(c)
    for row in rows:
        for c in row.keys():
            if c not in seen:
                seen.append(c)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=seen, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if v is None else v for k, v in row.items()})


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def strip_html(value: Any) -> str:
    if value is None:
        return ""
    soup = BeautifulSoup(str(value), "html.parser")
    return " ".join(soup.get_text(" ").split())


def month_from_unix(value: Any) -> str:
    try:
        ts = int(value)
        return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m")
    except Exception:
        return ""


def appid_from_url(url: str) -> str:
    match = re.search(r"/app/(\d+)", url or "")
    return match.group(1) if match else ""


def create_sqlite_from_csv(csv_paths: list[Path], db_path: Path) -> dict[str, Any]:
    ensure_dir(db_path.parent)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(str(db_path))
    row_counts: dict[str, int] = {}
    try:
        for csv_path in csv_paths:
            table = csv_path.stem
            with csv_path.open(newline="", encoding="utf-8") as fh:
                reader = csv.reader(fh)
                try:
                    header = next(reader)
                except StopIteration:
                    header = ["row_id"]
                if not header:
                    header = ["row_id"]
                safe_cols = [c or f"col_{i}" for i, c in enumerate(header)]
                con.execute(f'DROP TABLE IF EXISTS "{table}"')
                col_sql = ", ".join(f'"{c}" TEXT' for c in safe_cols)
                con.execute(f'CREATE TABLE "{table}" ({col_sql})')
                qmarks = ", ".join("?" for _ in safe_cols)
                rows = [tuple(row + [""] * (len(safe_cols) - len(row))) for row in reader]
                if rows:
                    con.executemany(f'INSERT INTO "{table}" VALUES ({qmarks})', rows)
                row_counts[table] = len(rows)
        con.commit()
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    return {"db_path": rel(db_path), "row_counts": row_counts, "integrity_check": integrity}

