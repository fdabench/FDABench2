from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import os
import re
import sqlite3
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import yaml


SCENARIO_ID = "uk_gcloud_saas"
SCENARIO_ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_DATE = "2026-05"
USER_AGENT = "Mozilla/5.0 (compatible; archive collector; +https://www.gov.uk/)"
CF_SEARCH_URL = "https://www.contractsfinder.service.gov.uk/api/rest/2/search_notices/json"
CF_DOC_URL = "https://www.contractsfinder.service.gov.uk/apidocumentation/Notices/2/POST-rest-searches-search"

SEARCH_TERMS = [
    "G-Cloud",
    "SaaS",
    "cloud software",
    "Digital Marketplace",
    "software subscription",
    "hosted software",
    "cloud platform",
]

MATCH_PATTERNS = {
    "g_cloud": re.compile(r"\bg[-\s]?cloud\b|\brm1557(?:\.\d+)?\b", re.I),
    "digital_marketplace": re.compile(r"\bdigital marketplace\b", re.I),
    "saas": re.compile(r"\bsaas\b|software as a service", re.I),
    "cloud_software": re.compile(r"cloud[-\s]based|cloud software|cloud service|cloud platform|hosted software", re.I),
    "subscription_software": re.compile(r"software subscription|subscription software|software licen[cs](?:e|ing)", re.I),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _safe(s: str, max_len: int = 120) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s.strip())
    s = s.strip("._-") or "item"
    return s[:max_len]


def _rel(path: Path) -> str:
    return str(path.relative_to(SCENARIO_ROOT))


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=True, default=str) + "\n")


def _manifest_path(layer: str) -> Path:
    return SCENARIO_ROOT / "output" / "datasets" / layer / "_manifest.jsonl"


def record_slice(layer: str, source_id: str, slice_key: str, status: str, **extra: Any) -> None:
    _append_jsonl(
        _manifest_path(layer),
        {
            "source_id": source_id,
            "slice_key": slice_key,
            "status": status,
            "retrieved_at": _now(),
            **extra,
        },
    )


def log_decision(phase: str, source_id: str | None, decision: str, reason: str) -> None:
    _append_jsonl(
        SCENARIO_ROOT / "output" / "summary" / "decisions.jsonl",
        {
            "ts": _now(),
            "phase": phase,
            "source_id": source_id,
            "decision": decision,
            "reason": reason,
        },
    )


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=90, follow_redirects=True)


def _quarter_slices(start: str = "2018-07", end: str = "2026-05") -> list[tuple[str, date, date]]:
    sy, sm = map(int, start.split("-")[:2])
    ey, em = map(int, end.split("-")[:2])
    q_start = ((sm - 1) // 3) * 3 + 1
    cur_y, cur_m = sy, q_start
    out: list[tuple[str, date, date]] = []
    while (cur_y, cur_m) <= (ey, em):
        start_date = date(cur_y, cur_m, 1)
        end_m = cur_m + 2
        end_y = cur_y
        if end_m > 12:
            end_m -= 12
            end_y += 1
        next_m = end_m + 1
        next_y = end_y
        if next_m > 12:
            next_m = 1
            next_y += 1
        end_date = date(next_y, next_m, 1) - pd.Timedelta(days=1)
        label = f"{cur_y}-Q{((cur_m - 1) // 3) + 1}"
        out.append((label, start_date, min(end_date, date(ey, em, 28))))
        cur_m += 3
        if cur_m > 12:
            cur_m = 1
            cur_y += 1
    return out


def _month_slices(start: date, end: date) -> list[tuple[str, date, date]]:
    cur_y, cur_m = start.year, start.month
    out: list[tuple[str, date, date]] = []
    while (cur_y, cur_m) <= (end.year, end.month):
        month_start = max(date(cur_y, cur_m, 1), start)
        next_m = cur_m + 1
        next_y = cur_y
        if next_m > 12:
            next_m = 1
            next_y += 1
        month_end = min(date(next_y, next_m, 1) - pd.Timedelta(days=1), end)
        out.append((f"{cur_y}-{cur_m:02d}", month_start, month_end))
        cur_y, cur_m = next_y, next_m
    return out


def _post_json(client: httpx.Client, url: str, payload: dict[str, Any]) -> dict[str, Any]:
    last_exc: Exception | None = None
    for attempt in range(5):
        try:
            resp = client.post(url, json=payload)
            if resp.status_code == 403:
                time.sleep(30)
                continue
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                time.sleep(min(2 ** attempt, 20))
                continue
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            last_exc = exc
            time.sleep(min(2 ** attempt, 20))
    raise RuntimeError(str(last_exc) if last_exc else "contracts_finder_post_failed")


def _contracts_finder_query(client: httpx.Client, term: str, start: date, end: date, size: int) -> dict[str, Any]:
    payload = {
        "searchCriteria": {
            "types": ["Contract"],
            "statuses": ["Awarded"],
            "keyword": term,
            "publishedFrom": start.isoformat(),
            "publishedTo": end.isoformat(),
            "isSubcontract": False,
        },
        "size": size,
    }
    return _post_json(client, CF_SEARCH_URL, payload)


def _get_bytes(client: httpx.Client, url: str) -> bytes:
    last_exc: Exception | None = None
    for attempt in range(5):
        try:
            resp = client.get(url, headers={"Accept": "text/html,application/xhtml+xml"})
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                time.sleep(min(2 ** attempt, 20))
                continue
            resp.raise_for_status()
            return resp.content
        except httpx.HTTPError as exc:
            last_exc = exc
            time.sleep(min(2 ** attempt, 20))
    raise RuntimeError(str(last_exc) if last_exc else "get_failed")


def _text_for_match(item: dict[str, Any]) -> str:
    keys = [
        "title",
        "description",
        "cpvDescription",
        "cpvDescriptionExpanded",
        "noticeIdentifier",
        "organisationName",
        "awardedSupplier",
        "cpvCodes",
        "cpvCodesExtended",
    ]
    return " ".join(html.unescape(str(item.get(k) or "")) for k in keys)


def _matched_terms(item: dict[str, Any]) -> list[str]:
    text = _text_for_match(item)
    terms = [name for name, pat in MATCH_PATTERNS.items() if pat.search(text)]
    cpv = str(item.get("cpvCodes") or "")
    cpv_extended = str(item.get("cpvCodesExtended") or "")
    if terms:
        return terms
    if (cpv.startswith("48") or cpv.startswith("72") or cpv_extended.startswith("48") or cpv_extended.startswith("72")) and re.search(
        r"subscription|hosted|platform|cloud|saas", text, re.I
    ):
        return ["it_cpv_with_saas_context"]
    return []


def _months_between(start: str, end: str) -> float | None:
    try:
        if not start or not end:
            return None
        s = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        e = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
        days = max((e - s).days, 0)
        if days <= 0:
            return None
        return round(days / 30.4375, 2)
    except Exception:
        return None


def _annualized_value(value: Any, start: str, end: str) -> str:
    try:
        amount = float(value)
    except Exception:
        return ""
    months = _months_between(start, end)
    if not months:
        return ""
    return f"{amount / months * 12:.2f}"


def _write_table(layer: str, table: str, slice_key: str, rows: list[dict[str, Any]]) -> Path:
    out_dir = SCENARIO_ROOT / "output" / "datasets" / layer / "tables" / table
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"{slice_key}.csv"
    fields: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                fields.append(key)
    if not fields:
        fields = ["slice_key"]
        rows = [{"slice_key": slice_key}]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    try:
        pd.read_csv(csv_path, dtype=str, keep_default_na=False).to_parquet(
            csv_path.with_suffix(".parquet"), index=False, compression="zstd"
        )
    except Exception as exc:
        log_decision("bootstrap", table, "parquet_write_failed", str(exc))
    return csv_path


def _fetch_contracts_finder_slice(client: httpx.Client, slice_key: str, start: date, end: date) -> list[dict[str, Any]]:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / "procurement" / "raw" / "contracts_finder_saas_awards" / slice_key
    raw_dir.mkdir(parents=True, exist_ok=True)
    size = int(os.environ.get("UK_GCLOUD_CF_SEARCH_SIZE", "1000"))
    slice_rows_by_notice: dict[str, dict[str, Any]] = {}
    total_hits = 0
    total_returned = 0
    for term in SEARCH_TERMS:
        data = _contracts_finder_query(client, term, start, end, size)
        hit_count = int(data.get("hitCount") or 0)
        notices = data.get("noticeList") or []
        query_batches = [(slice_key, data)]
        if hit_count > len(notices) and (end - start).days > 35:
            log_decision(
                "bootstrap",
                "contracts_finder_saas_awards",
                "fallback_split_monthly",
                f"{slice_key} term={term!r} hitCount={hit_count} returned={len(notices)}; splitting by month",
            )
            query_batches = []
            for month_key, month_start, month_end in _month_slices(start, end):
                month_data = _contracts_finder_query(client, term, month_start, month_end, size)
                query_batches.append((month_key, month_data))
                time.sleep(0.15)
        for batch_key, batch_data in query_batches:
            encoded = json.dumps(batch_data, ensure_ascii=False).encode("utf-8")
            raw_path = raw_dir / f"{_safe(term)}__{_safe(batch_key)}.json"
            raw_path.write_bytes(encoded)
            notices = batch_data.get("noticeList") or []
            total_hits += int(batch_data.get("hitCount") or 0)
            total_returned += len(notices)
            if int(batch_data.get("hitCount") or 0) > len(notices):
                log_decision(
                    "bootstrap",
                    "contracts_finder_saas_awards",
                    "search_result_truncated",
                    f"{slice_key}/{batch_key} term={term!r} hitCount={batch_data.get('hitCount')} returned={len(notices)}",
                )
            for hit in notices:
                item = (hit or {}).get("item") or {}
                matched = _matched_terms(item)
                if not matched:
                    continue
                notice_id = str(item.get("id") or "")
                if not notice_id:
                    continue
                start_date = str(item.get("start") or "")
                end_date = str(item.get("end") or "")
                row = slice_rows_by_notice.get(notice_id)
                if row:
                    queries = set(filter(None, row.get("source_queries", "").split("|")))
                    queries.add(term)
                    terms = set(filter(None, row.get("matched_terms", "").split("|")))
                    terms.update(matched)
                    row["source_queries"] = "|".join(sorted(queries))
                    row["matched_terms"] = "|".join(sorted(terms))
                    continue
                row = {
                    "snapshot_date": SNAPSHOT_DATE,
                    "slice_key": slice_key,
                    "source_platform": "contracts_finder",
                    "notice_id": notice_id,
                    "parent_notice_id": item.get("parentId") or "",
                    "notice_identifier": item.get("noticeIdentifier") or "",
                    "notice_url": f"https://www.contractsfinder.service.gov.uk/Notice/{notice_id}",
                    "title": html.unescape(str(item.get("title") or "")),
                    "description": html.unescape(str(item.get("description") or "")),
                    "published_date": item.get("publishedDate") or "",
                    "awarded_date": item.get("awardedDate") or "",
                    "contract_start_date": start_date,
                    "contract_end_date": end_date,
                    "duration_months": _months_between(start_date, end_date) or "",
                    "buyer_name": item.get("organisationName") or "",
                    "supplier_name": item.get("awardedSupplier") or "",
                    "award_value_gbp": item.get("awardedValue") or "",
                    "annualized_value_gbp_proxy": _annualized_value(item.get("awardedValue"), start_date, end_date),
                    "value_low_gbp": item.get("valueLow") or "",
                    "value_high_gbp": item.get("valueHigh") or "",
                    "cpv_codes": item.get("cpvCodes") or "",
                    "cpv_codes_extended": item.get("cpvCodesExtended") or "",
                    "cpv_description": item.get("cpvDescription") or "",
                    "cpv_description_expanded": item.get("cpvDescriptionExpanded") or "",
                    "region": item.get("regionText") or item.get("region") or "",
                    "notice_type": item.get("noticeType") or "",
                    "notice_status": item.get("noticeStatus") or "",
                    "suitable_for_sme": item.get("isSuitableForSme"),
                    "awarded_to_sme": item.get("awardedToSme"),
                    "awarded_to_vcse": item.get("awardedToVcse"),
                    "source_queries": term,
                    "matched_terms": "|".join(sorted(matched)),
                }
                slice_rows_by_notice[notice_id] = row
        time.sleep(0.25)
    rows = list(slice_rows_by_notice.values())
    _write_table("procurement", "fact_procurement_award", slice_key, rows)
    record_slice(
        "procurement",
        "contracts_finder_saas_awards",
        slice_key,
        "ok",
        rows=len(rows),
        search_terms=len(SEARCH_TERMS),
        total_hits=total_hits,
        total_returned=total_returned,
    )
    return rows


def _build_parties(all_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    parties: dict[tuple[str, str], dict[str, Any]] = {}
    for row in all_rows:
        buyer = str(row.get("buyer_name") or "").strip()
        if buyer:
            parties.setdefault(
                ("buyer", buyer.lower()),
                {
                    "snapshot_date": SNAPSHOT_DATE,
                    "party_role": "buyer",
                    "party_name": buyer,
                    "source_platforms": "contracts_finder",
                    "first_seen_date": row.get("published_date") or "",
                },
            )
        supplier = str(row.get("supplier_name") or "").strip()
        if supplier:
            parties.setdefault(
                ("supplier", supplier.lower()),
                {
                    "snapshot_date": SNAPSHOT_DATE,
                    "party_role": "supplier",
                    "party_name": supplier,
                    "source_platforms": "contracts_finder",
                    "first_seen_date": row.get("awarded_date") or row.get("published_date") or "",
                },
            )
    return list(parties.values())


def _write_docs(client: httpx.Client) -> int:
    data = _get_bytes(client, CF_DOC_URL)
    out_dir = SCENARIO_ROOT / "output" / "documents" / "procurement" / "contracts_finder_saas_awards" / "schema"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "contracts_finder_search_api.html"
    path.write_bytes(data)
    record_slice(
        "procurement",
        "contracts_finder_saas_awards",
        "companion:schema:contracts_finder_search_api",
        "ok",
        url=CF_DOC_URL,
        bytes=len(data),
        sha16=_sha16(data),
        saved_as=_rel(path),
        kind="schema",
    )
    return 1


def _update_sqlite_and_schema() -> None:
    tables_root = SCENARIO_ROOT / "output" / "datasets"
    sqlite_dir = SCENARIO_ROOT / "output" / "sqlite"
    sqlite_dir.mkdir(parents=True, exist_ok=True)
    db_path = sqlite_dir / f"{SCENARIO_ID}.sqlite"
    conn = sqlite3.connect(db_path)
    try:
        for csv_path in sorted(tables_root.glob("*/tables/*/*.csv")):
            table_name = csv_path.parent.name
            try:
                df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
                if list(df.columns) == ["slice_key"] and len(df) == 1:
                    continue
                df.to_sql(table_name, conn, if_exists="replace", index=False)
            except Exception as exc:
                log_decision("bootstrap", "sqlite", "table_load_failed", f"{csv_path}: {exc}")
        conn.execute("PRAGMA integrity_check;").fetchone()
    finally:
        conn.close()

    schema_dir = SCENARIO_ROOT / "output" / "schema"
    schema_dir.mkdir(parents=True, exist_ok=True)
    lines = ["# Table Inventory", ""]
    for csv_path in sorted(tables_root.glob("*/tables/*/*.csv")):
        try:
            with csv_path.open(encoding="utf-8", errors="replace", newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, [])
                row_count = sum(1 for _ in reader)
            lines.append(f"- `{csv_path.relative_to(SCENARIO_ROOT)}`: {row_count} rows; columns: {', '.join(header[:12])}")
        except Exception as exc:
            lines.append(f"- `{csv_path.relative_to(SCENARIO_ROOT)}`: unreadable ({exc})")
    (schema_dir / "table_inventory.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    join_map = {
        "joins": [
            {"left": "fact_procurement_award.supplier_name", "right": "dim_supplier.supplier_name", "strength": "weak", "caveat": "name-only supplier bridge"},
            {"left": "fact_procurement_award.supplier_name", "right": "dim_procurement_party.party_name", "strength": "strong", "caveat": "role=supplier"},
            {"left": "fact_gcloud_sales_pre2019.Supplier Name", "right": "dim_procurement_party.party_name", "strength": "weak", "caveat": "name-only bridge across older sales rows"},
            {"left": "fact_service_document.service_id", "right": "dim_service.service_id", "strength": "strong"},
            {"left": "fact_framework_event.framework_id", "right": "dim_framework.framework_id", "strength": "strong"},
        ]
    }
    (schema_dir / "join_map.yaml").write_text(yaml.safe_dump(join_map, sort_keys=False), encoding="utf-8")
    er = """erDiagram
  DIM_PROCUREMENT_PARTY ||--o{ FACT_PROCUREMENT_AWARD : "party_name"
  DIM_SUPPLIER ||--o{ FACT_PROCUREMENT_AWARD : "supplier_name_name_only"
  DIM_FRAMEWORK ||--o{ FACT_FRAMEWORK_EVENT : "framework_id"
  DIM_SERVICE ||--o{ FACT_SERVICE_DOCUMENT : "service_id"
  DIM_SUPPLIER ||--o{ DIM_SERVICE : "supplier_name"
"""
    (schema_dir / "er_diagram.mmd").write_text(er, encoding="utf-8")
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="980" height="245">
<rect width="100%" height="100%" fill="white"/>
<text x="20" y="35" font-family="monospace" font-size="18">uk_gcloud_saas ER sketch</text>
<text x="20" y="75" font-family="monospace" font-size="14">DIM_PROCUREMENT_PARTY -> FACT_PROCUREMENT_AWARD</text>
<text x="20" y="105" font-family="monospace" font-size="14">DIM_SUPPLIER -> FACT_PROCUREMENT_AWARD, DIM_SERVICE</text>
<text x="20" y="135" font-family="monospace" font-size="14">DIM_SERVICE -> FACT_SERVICE_DOCUMENT</text>
<text x="20" y="165" font-family="monospace" font-size="14">DIM_FRAMEWORK -> FACT_FRAMEWORK_EVENT</text>
</svg>
"""
    (schema_dir / "er_diagram.svg").write_text(svg, encoding="utf-8")


def _update_yaml_metadata() -> None:
    ts = _now()
    for name in ("scenario.yaml", "modeling.yaml"):
        path = SCENARIO_ROOT / name
        data = yaml.safe_load(path.read_text()) or {}
        data.setdefault("time_scope", {})["last_extracted"] = ts
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    sources_path = SCENARIO_ROOT / "sources.yaml"
    data = yaml.safe_load(sources_path.read_text()) or {}
    for src in data.get("sources", []):
        if src.get("id") == "contracts_finder_saas_awards":
            src.setdefault("time_scope", {})["last_extracted"] = ts
            src["implementation_status"] = "implemented"
    sources_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def bootstrap() -> dict[str, Any]:
    all_rows: list[dict[str, Any]] = []
    with _client() as client:
        docs = _write_docs(client)
        slices = _quarter_slices()
        for idx, (slice_key, start, end) in enumerate(slices, start=1):
            rows = _fetch_contracts_finder_slice(client, slice_key, start, end)
            all_rows.extend(rows)
            if idx % 4 == 0:
                print(f"contracts finder transaction slices fetched: {idx}/{len(slices)}", flush=True)
    party_rows = _build_parties(all_rows)
    _write_table("procurement", "dim_procurement_party", SNAPSHOT_DATE, party_rows)
    _write_table("procurement", "fact_procurement_award_panel", SNAPSHOT_DATE, all_rows)
    record_slice("procurement", "contracts_finder_saas_awards", "award_panel_snapshot", "ok", rows=len(all_rows))
    _update_sqlite_and_schema()
    _update_yaml_metadata()
    _append_jsonl(
        SCENARIO_ROOT / "output" / "summary" / "bootstrap.jsonl",
        {
            "ts": _now(),
            "scenario_id": SCENARIO_ID,
            "component": "procurement_transactions",
            "status": "ok",
            "details": {"award_rows": len(all_rows), "party_rows": len(party_rows), "docs": docs},
        },
    )
    return {"kind": "module", "award_rows": len(all_rows), "party_rows": len(party_rows), "docs": docs}


def run_sync() -> dict[str, Any]:
    return bootstrap()


def main() -> None:
    print(json.dumps(bootstrap(), indent=2))


if __name__ == "__main__":
    main()
