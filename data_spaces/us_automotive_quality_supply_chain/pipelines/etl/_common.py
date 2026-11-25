
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import ssl
import sqlite3
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SCENARIO_ID = "us_automotive_quality_supply_chain"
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


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(SCENARIO_DIR))
    except ValueError:
        return str(path)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stable_id(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode("utf-8", errors="ignore")).hexdigest()[:16]
    return f"{prefix}_{digest}"


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return " ".join(str(value).replace("\x00", " ").split())


def month_from_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y%m%d", "%m/%d/%y", "%Y-%m"):
        try:
            return dt.datetime.strptime(text[:10], fmt).strftime("%Y-%m")
        except ValueError:
            pass
    match = re.search(r"(20\d{2}|19\d{2})[-/](\d{1,2})", text)
    if match:
        return f"{match.group(1)}-{int(match.group(2)):02d}"
    match = re.search(r"(20\d{2}|19\d{2})", text)
    return match.group(1) if match else ""


def norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def row_value(row: dict[str, Any], *names: str) -> str:
    if not row:
        return ""
    lookup = {norm_key(k): v for k, v in row.items()}
    for name in names:
        key = norm_key(name)
        if key in lookup:
            return clean_text(lookup[key])
    return ""


def visible_text_bytes(html: str) -> int:
    text = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = " ".join(text.split())
    return len(text.encode("utf-8"))


class SimpleResponse:
    def __init__(self, url: str, content: bytes, headers: Any, status: int) -> None:
        self.url = url
        self.content = content
        self.headers = headers
        self.status_code = status

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.content.decode("utf-8", errors="replace"))


def http_get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: int = 90,
    retries: int = 3,
) -> requests.Response:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
    }
    full_url = url
    if params:
        sep = "&" if "?" in url else "?"
        full_url = f"{url}{sep}{urlencode(params)}"
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            req = Request(full_url, headers=headers)
            with urlopen(req, timeout=timeout) as resp:
                content = resp.read()
                status = getattr(resp, "status", 200)
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
                return SimpleResponse(resp.geturl(), content, resp.headers, status)
        except Exception as exc:
            if isinstance(exc, Exception) and "CERTIFICATE_VERIFY_FAILED" in repr(exc):
                try:
                    req = Request(full_url, headers=headers)
                    with urlopen(req, timeout=timeout, context=ssl._create_unverified_context()) as resp:
                        content = resp.read()
                        status = getattr(resp, "status", 200)
                        if status >= 400:
                            raise RuntimeError(f"HTTP {status}")
                        return SimpleResponse(resp.geturl(), content, resp.headers, status)
                except Exception as fallback_exc:
                    exc = fallback_exc
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"HTTP fetch failed for {full_url}: {last_exc}")


def http_post_json(
    url: str,
    payload: dict[str, Any],
    *,
    timeout: int = 90,
    retries: int = 3,
) -> requests.Response:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
    }
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            data = json.dumps(payload).encode("utf-8")
            req = Request(url, data=data, headers=headers, method="POST")
            with urlopen(req, timeout=timeout) as resp:
                content = resp.read()
                status = getattr(resp, "status", 200)
                if status >= 400:
                    raise RuntimeError(f"HTTP {status}")
                return SimpleResponse(resp.geturl(), content, resp.headers, status)
        except Exception as exc:
            if isinstance(exc, Exception) and "CERTIFICATE_VERIFY_FAILED" in repr(exc):
                try:
                    data = json.dumps(payload).encode("utf-8")
                    req = Request(url, data=data, headers=headers, method="POST")
                    with urlopen(req, timeout=timeout, context=ssl._create_unverified_context()) as resp:
                        content = resp.read()
                        status = getattr(resp, "status", 200)
                        if status >= 400:
                            raise RuntimeError(f"HTTP {status}")
                        return SimpleResponse(resp.geturl(), content, resp.headers, status)
                except Exception as fallback_exc:
                    exc = fallback_exc
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"HTTP POST failed for {url}: {last_exc}")


def save_bytes(
    source_id: str,
    layer: str,
    url: str,
    data: bytes,
    dst: Path,
    *,
    content_type: str = "",
) -> dict[str, Any]:
    ensure_dir(dst.parent)
    dst.write_bytes(data)
    meta = {
        "source_id": source_id,
        "layer": layer,
        "url": url,
        "local_path": rel(dst),
        "bytes": len(data),
        "sha256": sha256_bytes(data),
        "content_type": content_type,
        "retrieved_at": now_utc(),
    }
    if content_type.startswith("text/html") or dst.suffix.lower() in {".html", ".htm"}:
        meta["visible_text_bytes"] = visible_text_bytes(data.decode("utf-8", errors="replace"))
    return meta


def fetch_to_path(
    source_id: str,
    layer: str,
    url: str,
    dst: Path,
    *,
    params: dict[str, Any] | None = None,
    timeout: int = 90,
) -> tuple[dict[str, Any], SimpleResponse]:
    resp = http_get(url, params=params, timeout=timeout)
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


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_model_columns() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    current: str | None = None
    in_columns = False
    in_tables = False
    text = (SCENARIO_DIR / "modeling.yaml").read_text(encoding="utf-8").splitlines()
    for line in text:
        stripped = line.strip()
        if stripped == "tables:":
            in_tables = True
            continue
        if stripped == "join_map:":
            break
        if not in_tables:
            continue
        if stripped.startswith("- name: "):
            name = stripped.split(":", 1)[1].strip()
            if name and not name.startswith("["):
                current = name
                out.setdefault(current, [])
                in_columns = False
            continue
        if current is None:
            continue
        if stripped.startswith("primary_key:"):
            for col in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", stripped.split(":", 1)[1]):
                if col not in out[current]:
                    out[current].append(col)
            in_columns = False
            continue
        if "column:" in stripped and "references:" in stripped:
            match = re.search(r"column:\s*([A-Za-z_][A-Za-z0-9_]*)", stripped)
            if match and match.group(1) not in out[current]:
                out[current].append(match.group(1))
            continue
        if stripped.startswith("columns_minimum:"):
            inline = stripped.split(":", 1)[1].strip()
            if inline.startswith("["):
                for col in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", inline):
                    if col not in out[current]:
                        out[current].append(col)
                in_columns = False
            else:
                in_columns = True
            continue
        if in_columns:
            if stripped.startswith("- "):
                col = stripped[2:].strip()
                if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", col) and col not in out[current]:
                    out[current].append(col)
            elif stripped and not line.startswith("      "):
                in_columns = False
    return out


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
    ensure_dir(path.parent)
    fieldnames: list[str] = []
    for col in columns or []:
        if col not in fieldnames:
            fieldnames.append(col)
    for row in rows:
        for col in row:
            if col not in fieldnames:
                fieldnames.append(col)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: clean_text(v) for k, v in row.items()})


class SimpleTable:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def to_dict(self, orient: str) -> list[dict[str, Any]]:
        if orient != "records":
            raise ValueError("SimpleTable only supports records orient")
        return self.rows


def read_delimited_table(path: Path, *, max_rows: int | None = None) -> SimpleTable:
    data = path.read_bytes()[:8192]
    first_line = data.splitlines()[0].decode("latin1", errors="replace") if data else ""
    sep = "\t"
    if "|" in first_line:
        sep = "|"
    elif "," in first_line:
        sep = ","
    elif "\t" in first_line:
        sep = "\t"
    rows: list[dict[str, Any]] = []
    with path.open(newline="", encoding="latin1", errors="replace") as fh:
        reader = csv.DictReader(fh, delimiter=sep)
        for i, row in enumerate(reader):
            if max_rows is not None and i >= max_rows:
                break
            rows.append({clean_text(k): clean_text(v) for k, v in (row or {}).items() if k is not None})
    return SimpleTable(rows)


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
                safe_cols = [col or f"col_{i}" for i, col in enumerate(header)]
                con.execute(f'DROP TABLE IF EXISTS "{table}"')
                col_sql = ", ".join(f'"{col}" TEXT' for col in safe_cols)
                con.execute(f'CREATE TABLE "{table}" ({col_sql})')
                qmarks = ", ".join(["?"] * len(safe_cols))
                insert_sql = f'INSERT INTO "{table}" VALUES ({qmarks})'
                count = 0
                for row in reader:
                    padded = row[: len(safe_cols)] + [""] * max(0, len(safe_cols) - len(row))
                    con.execute(insert_sql, padded[: len(safe_cols)])
                    count += 1
                row_counts[table] = count
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        con.commit()
        return {"integrity_check": integrity, "row_counts": row_counts}
    finally:
        con.close()
