from __future__ import annotations

import csv
import json
import time
from typing import Any

import httpx

from ._collect import (
    SCENARIO_ROOT,
    US_STATES,
    fetch_with_retry,
    integrity_json,
    log_decision,
    record_dataset_slice,
    sha16,
    write_last_extracted,
)

NAME_TO_FIPS = {s[2]: s[1] for s in US_STATES}

LAYER = "mortality"


SOURCE_STATE = "cdc_nchs_pi_mortality_state"
URL_STATE = "https://data.cdc.gov/resource/ynw2-4viq.json"
PAGE_SIZE = 50000


def run_state(client: httpx.Client) -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_STATE
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_STATE
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    pivot_rows: list[dict[str, Any]] = []
    offset = 0
    page_idx = 0
    while True:
        slice_key = f"page_{page_idx:04d}"
        raw_path = raw_dir / f"{slice_key}.json"
        if raw_path.exists():
            page = json.loads(raw_path.read_bytes())
        else:
            try:
                resp = fetch_with_retry(client, "GET", URL_STATE, params={
                    "$where": "mmwryear >= '2023'",
                    "$limit": str(PAGE_SIZE),
                    "$offset": str(offset),
                    "$order": "mmwryear, mmwrweek, jurisdiction, age_group",
                })
                if resp.status_code != 200:
                    record_dataset_slice(LAYER, SOURCE_STATE, slice_key, "fail",
                                         http_status=resp.status_code, offset=offset)
                    break
                ok, reason = integrity_json(resp.content)
                if not ok:
                    record_dataset_slice(LAYER, SOURCE_STATE, slice_key, "fail",
                                         reason=reason, offset=offset)
                    break
                raw_path.write_bytes(resp.content)
                page = json.loads(resp.content)
                record_dataset_slice(LAYER, SOURCE_STATE, slice_key, "ok",
                                     offset=offset, rows=len(page),
                                     bytes=len(resp.content), sha16=sha16(resp.content))
                time.sleep(0.5)
            except Exception as exc:
                record_dataset_slice(LAYER, SOURCE_STATE, slice_key, "fail", error=str(exc))
                log_decision("bootstrap", SOURCE_STATE, "page_fail", str(exc))
                break
        if not page:
            break
        for r in page:
            j = r.get("jurisdiction", "")
            if j == "United States":
                sc = "US"
            elif j == "New York City":
                sc = "NYC"
                continue
            elif j == "Puerto Rico":
                continue
            else:
                sc = NAME_TO_FIPS.get(j)
                if sc is None:
                    continue
            pivot_rows.append({
                "state_code": sc,
                "mmwr_year": r.get("mmwryear"),
                "mmwr_week": r.get("mmwrweek"),
                "age_group_code": r.get("age_group"),
                "total_deaths": r.get("total_deaths"),
                "covid_19_deaths": r.get("covid_19_deaths"),
                "pneumonia_deaths": r.get("pneumonia_deaths"),
                "influenza_deaths": r.get("influenza_deaths"),
                "pneumonia_or_influenza": r.get("pneumonia_or_influenza"),
                "pneumonia_influenza_or_covid": r.get("pneumonia_influenza_or_covid"),
                "source_id": SOURCE_STATE,
            })
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        page_idx += 1

    out_csv = tables_dir / "fact_pi_mortality_weekly_state.csv"
    fieldnames = ["state_code", "mmwr_year", "mmwr_week", "age_group_code",
                  "total_deaths", "covid_19_deaths", "pneumonia_deaths",
                  "influenza_deaths", "pneumonia_or_influenza", "pneumonia_influenza_or_covid",
                  "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in pivot_rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    write_last_extracted(SOURCE_STATE)


SOURCE_NATL = "cdc_nchs_pi_mortality_natl"
URL_NATL = "https://data.cdc.gov/resource/53g5-jf7x.json"

PATHOGEN_NORMALIZE = {
    "COVID-19":  "COVID",
    "Influenza": "FLU",
    "RSV":       "RSV",
    "Combined":  "COMBINED",
}


def run_natl(client: httpx.Client) -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_NATL
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_NATL
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    pivot_rows: list[dict[str, Any]] = []
    offset = 0
    page_idx = 0
    while True:
        slice_key = f"page_{page_idx:04d}"
        raw_path = raw_dir / f"{slice_key}.json"
        if raw_path.exists():
            page = json.loads(raw_path.read_bytes())
        else:
            try:
                resp = fetch_with_retry(client, "GET", URL_NATL, params={
                    "$where": "year >= '2023' AND `group` = 'By Week'",
                    "$limit": str(PAGE_SIZE),
                    "$offset": str(offset),
                    "$order": "year, mmwr_week, pathogen, demographic_type, demographic_values",
                })
                if resp.status_code != 200:
                    record_dataset_slice(LAYER, SOURCE_NATL, slice_key, "fail",
                                         http_status=resp.status_code, offset=offset)
                    break
                ok, reason = integrity_json(resp.content)
                if not ok:
                    record_dataset_slice(LAYER, SOURCE_NATL, slice_key, "fail",
                                         reason=reason, offset=offset)
                    break
                raw_path.write_bytes(resp.content)
                page = json.loads(resp.content)
                record_dataset_slice(LAYER, SOURCE_NATL, slice_key, "ok",
                                     offset=offset, rows=len(page),
                                     bytes=len(resp.content), sha16=sha16(resp.content))
                time.sleep(0.5)
            except Exception as exc:
                record_dataset_slice(LAYER, SOURCE_NATL, slice_key, "fail", error=str(exc))
                log_decision("bootstrap", SOURCE_NATL, "page_fail", str(exc))
                break
        if not page:
            break
        for r in page:
            patho = PATHOGEN_NORMALIZE.get(r.get("pathogen", ""))
            if patho is None:
                continue
            pivot_rows.append({
                "state_code": "US",
                "mmwr_year": r.get("year"),
                "mmwr_week": r.get("mmwr_week"),
                "pathogen_code": patho,
                "demographic_type": r.get("demographic_type"),
                "demographic_value": r.get("demographic_values"),
                "deaths": r.get("deaths"),
                "total_deaths": r.get("total_deaths"),
                "percent_deaths": r.get("percent_deaths"),
                "source_id": SOURCE_NATL,
            })
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        page_idx += 1

    out_csv = tables_dir / "fact_pi_mortality_weekly_natl.csv"
    fieldnames = ["state_code", "mmwr_year", "mmwr_week", "pathogen_code",
                  "demographic_type", "demographic_value",
                  "deaths", "total_deaths", "percent_deaths", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in pivot_rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    write_last_extracted(SOURCE_NATL)


def main() -> None:
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    with httpx.Client(headers=headers, timeout=90) as client:
        run_state(client)
        run_natl(client)


if __name__ == "__main__":
    main()
