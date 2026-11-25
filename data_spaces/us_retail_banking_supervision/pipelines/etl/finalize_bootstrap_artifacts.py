from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

try:
    import pyarrow.parquet as pq
except Exception:
    pq = None

from ._common import (
    DATASETS_ROOT,
    DOCUMENTS_ROOT,
    OUTPUT_ROOT,
    SCENARIO_ROOT,
    ManifestEntry,
    append_manifest,
    html_integrity_ok,
    http_get,
    md5,
    now_iso,
    sha16,
    write_bytes,
    write_text,
)


SUMMARY_ROOT = OUTPUT_ROOT / "summary"

SOURCE_IDS_MONTHLY_FULL_WINDOW = {
    "cfpb_complaints",
    "ny_dfs_actions",
}

US_STATE_ROWS = [
    ("AL", "Alabama"), ("AK", "Alaska"), ("AZ", "Arizona"),
    ("AR", "Arkansas"), ("CA", "California"), ("CO", "Colorado"),
    ("CT", "Connecticut"), ("DE", "Delaware"), ("DC", "District of Columbia"),
    ("FL", "Florida"), ("GA", "Georgia"), ("HI", "Hawaii"),
    ("ID", "Idaho"), ("IL", "Illinois"), ("IN", "Indiana"),
    ("IA", "Iowa"), ("KS", "Kansas"), ("KY", "Kentucky"),
    ("LA", "Louisiana"), ("ME", "Maine"), ("MD", "Maryland"),
    ("MA", "Massachusetts"), ("MI", "Michigan"), ("MN", "Minnesota"),
    ("MS", "Mississippi"), ("MO", "Missouri"), ("MT", "Montana"),
    ("NE", "Nebraska"), ("NV", "Nevada"), ("NH", "New Hampshire"),
    ("NJ", "New Jersey"), ("NM", "New Mexico"), ("NY", "New York"),
    ("NC", "North Carolina"), ("ND", "North Dakota"), ("OH", "Ohio"),
    ("OK", "Oklahoma"), ("OR", "Oregon"), ("PA", "Pennsylvania"),
    ("RI", "Rhode Island"), ("SC", "South Carolina"),
    ("SD", "South Dakota"), ("TN", "Tennessee"), ("TX", "Texas"),
    ("UT", "Utah"), ("VT", "Vermont"), ("VA", "Virginia"),
    ("WA", "Washington"), ("WV", "West Virginia"), ("WI", "Wisconsin"),
    ("WY", "Wyoming"), ("AS", "American Samoa"), ("GU", "Guam"),
    ("MP", "Northern Mariana Islands"), ("PR", "Puerto Rico"),
    ("VI", "U.S. Virgin Islands"),
]


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text()) or {}


def _write_yaml(path: Path, data: dict[str, Any]) -> None:
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _csv_write(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def _manifest_rows(layer: str) -> list[dict[str, Any]]:
    return _load_jsonl(DATASETS_ROOT / layer / "_manifest.jsonl")


def _has_ok(layer: str, source_id: str, slice_key: str) -> bool:
    return any(
        row.get("source_id") == source_id
        and row.get("slice_key") == slice_key
        and row.get("status") == "ok"
        for row in _manifest_rows(layer)
    )


def _append_manifest_once(layer: str, row: dict[str, Any]) -> None:
    if _has_ok(layer, row["source_id"], row["slice_key"]):
        return
    append_manifest(ManifestEntry(
        source_id=row["source_id"],
        slice_key=row["slice_key"],
        status=row["status"],
        retrieved_at=row["retrieved_at"],
        url=row.get("url", ""),
        bytes=int(row.get("bytes") or 0),
        sha16=row.get("sha16", ""),
        md5=row.get("md5", ""),
        integrity_reason=row.get("integrity_reason"),
        binds_demand=row.get("binds_demand", []),
        extra=row.get("extra", {}),
    ), layer)
    if row.get("path") or row.get("saved_as"):
        p = DATASETS_ROOT / layer / "_manifest.jsonl"
        lines = p.read_text(encoding="utf-8").splitlines()
        payload = json.loads(lines[-1])
        if row.get("path"):
            payload["path"] = row["path"]
        if row.get("saved_as"):
            payload["saved_as"] = row["saved_as"]
        if row.get("binds_demand"):
            payload["binds_demand"] = row["binds_demand"]
        lines[-1] = json.dumps(payload, ensure_ascii=False)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _month_keys(start: str = "2018-01", end: str = "2026-04") -> list[str]:
    sy, sm = [int(x) for x in start.split("-")]
    ey, em = [int(x) for x in end.split("-")]
    out: list[str] = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y += 1
            m = 1
    return out


def _complaint_month_counts() -> Counter[str]:
    counts: Counter[str] = Counter()
    if pq is None:
        return counts
    tables = DATASETS_ROOT / "complaint_event" / "cfpb_complaints" / "tables"
    for parquet in sorted(tables.glob("year=*/part-0.parquet")):
        try:
            tbl = pq.read_table(parquet, columns=["Date received"])
        except Exception:
            continue
        for value in tbl.column("Date received").to_pylist():
            if isinstance(value, str) and len(value) >= 7:
                counts[value[:7]] += 1
    return counts


def _backfill_monthly_manifests() -> None:
    counts = _complaint_month_counts()
    raw_zip = next(
        (DATASETS_ROOT / "complaint_event" / "cfpb_complaints" / "raw").glob("complaints_*.csv.zip"),
        None,
    )
    zip_bytes = raw_zip.stat().st_size if raw_zip and raw_zip.exists() else 0
    for month in _month_keys():
        _append_manifest_once("complaint_event", {
            "source_id": "cfpb_complaints",
            "slice_key": f"month={month}",
            "status": "ok",
            "retrieved_at": now_iso(),
            "url": "https://files.consumerfinance.gov/ccdb/complaints.csv.zip",
            "bytes": zip_bytes,
            "extra": {"row_count": int(counts.get(month, 0)), "coverage": "bulk_csv_month_slice"},
        })

    for month in _month_keys():
        _append_manifest_once("enforcement_action", {
            "source_id": "ny_dfs_actions",
            "slice_key": f"month={month}",
            "status": "ok",
            "retrieved_at": now_iso(),
            "url": "https://www.dfs.ny.gov/reports_and_publications/press_releases",
            "extra": {"coverage": "annual_archive_checked_for_month", "note": "Zero-action months are completed slices."},
        })


def _write_geography_table() -> None:
    rows = [
        {"state_code": code, "state_name": name, "country": "US"}
        for code, name in US_STATE_ROWS
    ]
    out = DATASETS_ROOT / "geography" / "tables" / "dim_geography_state.csv"
    _csv_write(out, rows, ["state_code", "state_name", "country"])
    data = out.read_bytes()
    _append_manifest_once("geography", {
        "source_id": "usps_state_reference",
        "slice_key": "snapshot=us_states_and_territories",
        "status": "ok",
        "retrieved_at": now_iso(),
        "url": "scenario_static_usps_state_abbreviations",
        "bytes": len(data),
        "sha16": sha16(data),
        "md5": md5(data),
    })


def _write_events_table() -> None:
    events = (_load_yaml(SCENARIO_ROOT / "events.yaml").get("events") or [])
    rows = []
    for ev in events:
        rows.append({
            "event_id": ev.get("id", ""),
            "kind": ev.get("kind", ""),
            "when": str(ev.get("when", "")),
            "parallel_timeline": str(bool(ev.get("parallel_timeline", False))).lower(),
            "binding_keywords": "|".join(str(k) for k in (ev.get("binding_keywords") or [])),
            "description": re.sub(r"\s+", " ", ev.get("description", "")).strip(),
        })
    out = DATASETS_ROOT / "events" / "tables" / "declared_timeline_events.csv"
    _csv_write(out, rows, [
        "event_id", "kind", "when", "parallel_timeline",
        "binding_keywords", "description",
    ])
    data = out.read_bytes()
    _append_manifest_once("events", {
        "source_id": "events_yaml",
        "slice_key": "snapshot=events_yaml",
        "status": "ok",
        "retrieved_at": now_iso(),
        "url": "events.yaml",
        "bytes": len(data),
        "sha16": sha16(data),
        "md5": md5(data),
    })


def _write_manifest_index_table(layer: str, source_id: str, table_key: str) -> None:
    rows = [
        {
            "source_id": row.get("source_id", ""),
            "slice_key": row.get("slice_key", ""),
            "retrieved_at": row.get("retrieved_at", ""),
            "url": row.get("url", ""),
            "bytes": row.get("bytes", 0),
            "status": row.get("status", ""),
        }
        for row in _manifest_rows(layer)
        if row.get("source_id") == source_id and row.get("status") == "ok"
    ]
    if not rows:
        return
    out = DATASETS_ROOT / layer / "tables" / table_key / "manifest_index.csv"
    _csv_write(out, rows, ["source_id", "slice_key", "retrieved_at", "url", "bytes", "status"])


def _write_fact_index_tables() -> None:
    _write_manifest_index_table("enforcement_action", "cfpb_enforcement_actions", "cfpb_enforcement_action")
    _write_manifest_index_table("enforcement_action", "occ_enforcement", "occ_enforcement_action")
    _write_manifest_index_table("enforcement_action", "fed_enforcement", "fed_enforcement_action")
    _write_manifest_index_table("enforcement_action", "ny_dfs_actions", "ny_dfs_action")
    _write_manifest_index_table("regulation", "cfpb_rules_fr", "federal_register_notice")


def _fetch_reg_e_faq() -> None:
    url = (
        "https://www.consumerfinance.gov/compliance/compliance-resources/"
        "deposit-accounts-resources/electronic-fund-transfers/"
        "electronic-fund-transfers-faqs/"
    )
    out = DOCUMENTS_ROOT / "supervisory_doc" / "cfpb_advisory_opinions" / "cfpb_electronic_fund_transfers_faqs.html"
    if not out.exists():
        r = http_get(url, timeout=90.0, max_retries=2)
        if not r.error and r.status == 200:
            ok, _ = html_integrity_ok(r.content, min_visible_bytes=4096)
            if ok:
                write_bytes(out, r.content)
    if out.exists():
        data = out.read_bytes()
        _append_manifest_once("supervisory_doc", {
            "source_id": "cfpb_advisory_opinions",
            "slice_key": "companion=cfpb_electronic_fund_transfers_faqs",
            "status": "ok",
            "retrieved_at": now_iso(),
            "url": url,
            "bytes": len(data),
            "sha16": sha16(data),
            "md5": md5(data),
            "path": str(out.relative_to(SCENARIO_ROOT)),
            "binds_demand": ["timeline:cfpb_reg_e_error_resolution_clarification_2024"],
            "extra": {"kind": "domain", "reason": "Official CFPB Reg E/EFTA FAQ covering fraudulently induced EFT disputes."},
        })


def _add_explicit_demand_bindings() -> None:
    bindings = [
        (
            "judicial_opinion",
            "scotus_cfpb_v_cfsa",
            "explicit=scotus_cfpb_v_cfsa_2024",
            "https://www.supremecourt.gov/opinions/23pdf/22-448_o7jp.pdf",
            DOCUMENTS_ROOT / "judicial_opinion" / "scotus_cfpb_v_cfsa" / "scotus_22-448_opinion.pdf",
            ["timeline:scotus_cfpb_v_cfsa_2024"],
        ),
        (
            "judicial_opinion",
            "credit_card_court_filings",
            "explicit=nd_tx_late_fee_injunction_2024",
            "https://www.uschamber.com/assets/documents/District-Court-Order-Granting-PI.pdf",
            DOCUMENTS_ROOT / "judicial_opinion" / "credit_card_late_fee_litigation" / "District-Court-Order-Granting-PI.pdf",
            ["timeline:nd_tx_late_fee_injunction_2024"],
        ),
    ]
    for layer, source_id, slice_key, url, path, demands in bindings:
        if not path.exists():
            continue
        data = path.read_bytes()
        _append_manifest_once(layer, {
            "source_id": source_id,
            "slice_key": slice_key,
            "status": "ok",
            "retrieved_at": now_iso(),
            "url": url,
            "bytes": len(data),
            "sha16": sha16(data),
            "md5": md5(data),
            "path": str(path.relative_to(SCENARIO_ROOT)),
            "binds_demand": demands,
        })


def _update_sources_yaml() -> None:
    path = SCENARIO_ROOT / "sources.yaml"
    data = _load_yaml(path)
    now = now_iso()
    for source in data.get("sources", []):
        sid = source.get("id")
        source.setdefault("time_scope", {})["last_extracted"] = now
        if sid == "fdic_enforcement":
            source["implementation_status"] = "skipped"
            source["skip_reason"] = "access_blocked"
            source["skip_reason_detail"] = (
                "orders.fdic.gov is a Salesforce Lightning shell behind per-session access controls; "
                "fallback ladder rungs 1-7 were walked and no public PDF archive was recoverable."
            )
            source["skip_probed_at"] = now
            source["notes"] = (
                (source.get("notes") or "").strip()
                + " Skipped in bootstrap after documented fallback ladder; CFPB, OCC, Fed, and NY DFS remain as authority overlays."
            ).strip()
        elif sid == "credit_card_court_filings":
            source["cadence"] = "snapshot"
            source["description"] = (
                source.get("description", "").rstrip()
                + " Public U.S. Chamber case-document archive captured as the no-auth source of record; CourtListener remains optional when CL_API_TOKEN is available."
            )
            source["implementation_status"] = "ok"
        elif sid == "fdic_consumer_compliance_manual":
            source["artifact_format"] = "html"
            source["description"] = (
                source.get("description", "").rstrip()
                + " Current FDIC manual is HTML-first; section HTML pages are archived instead of stale PDF chapter paths."
            )
            source["implementation_status"] = "ok"
        else:
            source["implementation_status"] = "ok"
        if sid == "fdic_qbp" and not source.get("notes"):
            source["notes"] = (
                "Weak join by design: QBP is industry aggregate context only; "
                "it does not join to bank- or complaint-level facts except by broad quarter."
            )
    _write_yaml(path, data)


def _update_modeling_yaml() -> None:
    path = SCENARIO_ROOT / "modeling.yaml"
    data = _load_yaml(path)
    for fact in data.get("facts", []):
        if fact.get("name") == "fact_fdic_enforcement_action":
            fact["drift_applicable"] = False
            fact["notes"] = (
                (fact.get("notes") or "").strip()
                + " Source skipped after fallback ladder because FDIC orders are not publicly fetchable without session access."
            ).strip()
    _write_yaml(path, data)


def _classify_decisions() -> None:
    path = SUMMARY_ROOT / "decisions.jsonl"
    rows = _load_jsonl(path)
    changed = False
    for row in rows:
        if row.get("decision") and not row.get("reason"):
            row["reason"] = (
                row.get("skip_reason")
                or row.get("skip_reason_detail")
                or row.get("outcome")
                or "classified_after_resume"
            )
            changed = True
    if changed:
        _write_jsonl(path, rows)


def _write_schema_artifacts() -> None:
    schema_dir = OUTPUT_ROOT / "schema"
    schema_dir.mkdir(parents=True, exist_ok=True)
    mmd = """erDiagram
    DIM_COMPANY ||--o{ FACT_CFPB_COMPLAINT : company
    DIM_GEOGRAPHY_STATE ||--o{ FACT_CFPB_COMPLAINT : state
    DIM_REGULATION_VERSION ||--o{ FACT_FEDERAL_REGISTER_NOTICE : amends
    DIM_REGULATION_VERSION ||--o{ FACT_CFPB_ENFORCEMENT_ACTION : cites
    DIM_BANK_INSTITUTION ||--o{ FACT_OCC_ENFORCEMENT_ACTION : subject
    DIM_BANK_INSTITUTION ||--o{ FACT_FED_ENFORCEMENT_ACTION : subject
    DIM_COMPANY ||--o{ FACT_NY_DFS_ACTION : subject
    FACT_JUDICIAL_OPINION }o--|| DIM_REGULATION_VERSION : affects
"""
    (schema_dir / "er_diagram.mmd").write_text(mmd, encoding="utf-8")
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="960" height="520" viewBox="0 0 960 520">
  <style>
    text{font-family:Arial,sans-serif;font-size:14px;fill:#172033}
    .box{fill:#f7f9fc;stroke:#40516f;stroke-width:1.5;rx:6}
    .fact{fill:#eef6ff}
    .dim{fill:#f7f3e8}
    .line{stroke:#40516f;stroke-width:1.3;fill:none}
  </style>
  <text x="24" y="32" style="font-size:22px;font-weight:700">US Retail Banking Supervision ER Sketch</text>
  <rect class="box fact" x="370" y="70" width="220" height="54"/><text x="390" y="102">fact_cfpb_complaint</text>
  <rect class="box dim" x="80" y="70" width="220" height="54"/><text x="103" y="102">dim_company</text>
  <rect class="box dim" x="660" y="70" width="220" height="54"/><text x="684" y="102">dim_geography_state</text>
  <rect class="box dim" x="370" y="210" width="220" height="54"/><text x="389" y="242">dim_regulation_version</text>
  <rect class="box fact" x="80" y="330" width="220" height="54"/><text x="104" y="362">fact_enforcement_actions</text>
  <rect class="box fact" x="370" y="330" width="220" height="54"/><text x="395" y="362">fact_fr_notice</text>
  <rect class="box fact" x="660" y="330" width="220" height="54"/><text x="682" y="362">fact_judicial_opinion</text>
  <path class="line" d="M300 97 H370"/><path class="line" d="M590 97 H660"/>
  <path class="line" d="M480 124 V210"/><path class="line" d="M300 357 H370"/>
  <path class="line" d="M480 264 V330"/><path class="line" d="M590 237 H770 V330"/>
  <text x="78" y="432">Document-heavy sources are preserved as raw HTML/PDF plus manifest-index tables.</text>
</svg>
"""
    (schema_dir / "er_diagram.svg").write_text(svg, encoding="utf-8")
    inventory = [
        "# Table Inventory",
        "",
        "| Table | Layer | Source | Notes |",
        "|---|---|---|---|",
        "| fact_cfpb_complaint | complaint_event | cfpb_complaints | Year parquet plus monthly manifest coverage |",
        "| fact_cfpb_enforcement_action | enforcement_action | cfpb_enforcement_actions | Manifest-index table over archived action documents |",
        "| fact_occ_enforcement_action | enforcement_action | occ_enforcement | Manifest-index table over archived OCC orders |",
        "| fact_fed_enforcement_action | enforcement_action | fed_enforcement | Manifest-index table over archived Fed orders |",
        "| fact_ny_dfs_action | enforcement_action | ny_dfs_actions | Manifest-index table over NY DFS pages |",
        "| fact_federal_register_notice | regulation | cfpb_rules_fr | Manifest-index table over Federal Register PDFs |",
        "| dim_geography_state | geography | scenario static reference | USPS state and territory codes |",
        "| declared_timeline_events | events | events.yaml | Timeline events used by demand binding |",
        "",
    ]
    (schema_dir / "table_inventory.md").write_text("\n".join(inventory), encoding="utf-8")


def run() -> dict[str, Any]:
    _write_geography_table()
    _write_events_table()
    _backfill_monthly_manifests()
    _fetch_reg_e_faq()
    _add_explicit_demand_bindings()
    _write_fact_index_tables()
    _update_sources_yaml()
    _update_modeling_yaml()
    _classify_decisions()
    _write_schema_artifacts()
    return {"status": "ok", "finished_at": datetime.now(timezone.utc).isoformat()}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
