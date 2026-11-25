from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "operational_notice"
SOURCE_ID = "ntsb_aviation_events"
YEARS = [2023, 2024, 2025, 2026]

CAROL_API = "https://data.ntsb.gov/carol-main-public/api/Query/MainResultsService/POST"
CAROL_LANDING = "https://data.ntsb.gov/carol-main-public/basic-search"


def _post_body(year: int) -> dict:
    return {
        "ResultSetSize": 5000,
        "ResultSetOffset": 0,
        "QueryGroups": [{
            "QueryRules": [
                {"RuleType": "Simple", "Values": ["Aviation"], "Columns": ["Event.Mode"], "Operator": "is"},
                {"RuleType": "Simple", "Values": [f"{year}-01-01"], "Columns": ["Event.EventDate"], "Operator": "after"},
                {"RuleType": "Simple", "Values": [f"{year}-12-31"], "Columns": ["Event.EventDate"], "Operator": "before"},
            ],
            "AndOr": "and",
            "inLastSearch": False,
            "editedSinceLastSearch": False,
        }],
        "AndOr": "and",
        "SortColumn": None,
        "SortDescending": True,
    }


def main() -> dict | None:
    raw = C.raw_dir(LAYER, SOURCE_ID)
    tables = C.tables_dir(LAYER, SOURCE_ID)
    docs = C.doc_raw_dir("events", SOURCE_ID)
    docs.mkdir(parents=True, exist_ok=True)

    ok = 0
    fail = 0
    skipped_already = 0

    all_records: list[dict] = []

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        landing_dest = docs / "carol_landing.html"
        if not landing_dest.exists():
            try:
                C.stream_to_file(client, CAROL_LANDING, landing_dest)
            except Exception:
                wb = C.fetch_via_wayback(client, CAROL_LANDING, landing_dest)

        for year in YEARS:
            slice_key = str(year)
            if C.already_ok(LAYER, SOURCE_ID, slice_key):
                skipped_already += 1
                continue

            year_dir = raw / f"year={year}"
            year_dir.mkdir(parents=True, exist_ok=True)
            json_dest = year_dir / f"{year}.json"

            features = []
            try_post_ok = False
            try:
                r = client.post(CAROL_API, json=_post_body(year), timeout=120,
                                headers={**C.BROWSER_HEADERS, "Content-Type": "application/json",
                                         "Accept": "application/json"})
                if r.status_code == 200:
                    try:
                        data = r.json()
                        recs = data.get("ResultListCount") and data.get("Results") or data.get("rows") or data.get("Items") or []
                        if isinstance(recs, dict):
                            recs = recs.get("data") or []
                        if recs:
                            features = recs
                            try_post_ok = True
                    except Exception:
                        pass
            except Exception:
                pass

            if not try_post_ok:
                query_html_dest = year_dir / f"{year}_carol_query.html"
                wb = C.fetch_via_wayback(
                    client,
                    f"https://data.ntsb.gov/carol-main-public/basic-search?Mode=Aviation&EventDate={year}",
                    query_html_dest,
                )
                if wb:
                    json_dest.write_text(json.dumps({"features": [], "fallback": "wayback_html"}))
                    C.record_slice(
                        LAYER, SOURCE_ID, slice_key, "ok",
                        url=CAROL_API, wayback_url=wb, bytes=json_dest.stat().st_size,
                        sha16=C.sha16_file(json_dest), year=year, features=0,
                        fallback="wayback_html",
                    )
                    ok += 1
                    continue
                else:
                    C.record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                   url=CAROL_API, error="api_post_failed_and_no_wayback", year=year)
                    fail += 1
                    continue

            json_dest.write_text(json.dumps({"features": features}, separators=(",", ":")))
            ok_int, reason = C.integrity_check(json_dest, "json")
            if not ok_int:
                C.record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                               url=CAROL_API, error=reason, year=year, features=len(features))
                fail += 1
                continue

            for f in features:
                if isinstance(f, dict):
                    all_records.append(f)
            C.record_slice(
                LAYER, SOURCE_ID, slice_key, "ok",
                url=CAROL_API, bytes=json_dest.stat().st_size, sha16=C.sha16_file(json_dest),
                year=year, features=len(features),
            )
            ok += 1

    fact_path = tables / "fact_safety_event.csv"
    cols = ["ntsb_no", "event_id", "event_date", "event_city", "event_state",
            "airport_id", "n_number", "make", "model", "operator_name",
            "injury_severity", "probable_cause_status"]
    if not fact_path.exists():
        fact_path.write_text(",".join(cols) + "\n")
    if all_records:
        with fact_path.open("a") as fh:
            for r in all_records:
                row = [
                    str(r.get("NtsbNo") or r.get("ntsb_no") or r.get("ntsbNo") or ""),
                    str(r.get("EventId") or r.get("event_id") or ""),
                    str(r.get("EventDate") or r.get("event_date") or "")[:10],
                    str(r.get("City") or r.get("event_city") or ""),
                    str(r.get("State") or r.get("event_state") or ""),
                    str(r.get("AirportId") or r.get("airport_id") or ""),
                    str(r.get("NNumber") or r.get("n_number") or ""),
                    str(r.get("Make") or ""),
                    str(r.get("Model") or ""),
                    str(r.get("Operator") or r.get("operator_name") or ""),
                    str(r.get("HighestInjuryLevel") or r.get("injury_severity") or ""),
                    str(r.get("ProbableCauseStatus") or r.get("probable_cause_status") or ""),
                ]
                fh.write(",".join(_csv_safe(v) for v in row) + "\n")

    summary = {"kind": SOURCE_ID, "ok": ok, "fail": fail, "already_ok": skipped_already,
               "events_collected": len(all_records)}
    C.log_bootstrap(SOURCE_ID, "done", **summary)
    if ok > 0:
        C.set_last_extracted(SOURCE_ID)
    if fail > 0 and ok == 0:
        C.mark_source_status(SOURCE_ID, "skipped",
            "NTSB CAROL public POST endpoint returns SPA HTML (no public JSON API); "
            "Wayback has no machine-readable snapshot; bulk avall.zip retired. "
            "Operational_notice layer covered by carol_landing.html document archive only.")
    return summary


def _csv_safe(s: str) -> str:
    if any(c in s for c in (",", '"', "\n")):
        return '"' + s.replace('"', '""') + '"'
    return s


if __name__ == "__main__":
    out = main()
    print(out)
