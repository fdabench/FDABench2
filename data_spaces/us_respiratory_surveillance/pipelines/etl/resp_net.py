from __future__ import annotations

import csv
import json
import time
from pathlib import Path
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

LAYER = "hospitalization"
SOURCE = "cdc_resp_net"
SODA_URL = "https://data.cdc.gov/resource/kvib-3txy.json"
PAGE_SIZE = 50000

POSTAL_TO_FIPS = {s[0]: s[1] for s in US_STATES}
NAME_TO_FIPS = {s[2]: s[1] for s in US_STATES}

NETWORK_TO_PATHOGEN = {
    "FluSurv-NET": "FLU",
    "COVID-NET":   "COVID",
    "RSV-NET":     "RSV",
}

NETWORK_TO_AGE_SOURCE = {
    "FluSurv-NET": "cdc_resp_net_flu",
    "COVID-NET":   "cdc_resp_net_covid",
    "RSV-NET":     "cdc_resp_net_rsv",
}


def _site_to_state_code(site: str) -> str | None:
    if not site:
        return None
    if site == "Overall":
        return "US"
    if site in NAME_TO_FIPS:
        return NAME_TO_FIPS[site]
    if site.upper() in POSTAL_TO_FIPS:
        return POSTAL_TO_FIPS[site.upper()]
    return None


def run(client: httpx.Client) -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    pivot_rows: list[dict[str, Any]] = []
    offset = 0
    page_idx = 0
    while True:
        slice_key = f"page_{page_idx:04d}"
        raw_path = raw_dir / f"{slice_key}.json"
        if raw_path.exists():
            content = raw_path.read_bytes()
            page = json.loads(content)
        else:
            try:
                resp = fetch_with_retry(client, "GET", SODA_URL, params={
                    "$where": "mmwr_year >= '2023'",
                    "$limit": str(PAGE_SIZE),
                    "$offset": str(offset),
                    "$order": "mmwr_year, mmwr_week, surveillance_network, site, age_group",
                })
                if resp.status_code != 200:
                    record_dataset_slice(LAYER, SOURCE, slice_key, "fail",
                                         http_status=resp.status_code, offset=offset)
                    log_decision("bootstrap", SOURCE, "page_fail", f"{slice_key}: http {resp.status_code}")
                    break
                ok, reason = integrity_json(resp.content)
                if not ok:
                    record_dataset_slice(LAYER, SOURCE, slice_key, "fail",
                                         reason=reason, offset=offset)
                    break
                raw_path.write_bytes(resp.content)
                page = json.loads(resp.content)
                record_dataset_slice(LAYER, SOURCE, slice_key, "ok",
                                     offset=offset, rows=len(page),
                                     bytes=len(resp.content), sha16=sha16(resp.content))
                time.sleep(0.5)
            except Exception as exc:
                record_dataset_slice(LAYER, SOURCE, slice_key, "fail", error=str(exc), offset=offset)
                log_decision("bootstrap", SOURCE, "page_fail", f"{slice_key}: {exc}")
                break
        if not page:
            break
        for r in page:
            net = r.get("surveillance_network", "")
            pathogen = NETWORK_TO_PATHOGEN.get(net)
            if pathogen is None:
                continue
            sc = _site_to_state_code(r.get("site", ""))
            if sc is None:
                continue
            age_source_id = NETWORK_TO_AGE_SOURCE[net]
            pivot_rows.append({
                "state_code": sc,
                "mmwr_year": r.get("mmwr_year"),
                "mmwr_week": r.get("mmwr_week"),
                "age_group_code": r.get("age_group"),
                "pathogen_code": pathogen,
                "surveillance_network": net,
                "sex": r.get("sex"),
                "race_eth": r.get("race_ethnicity"),
                "weekly_rate": r.get("weekly_rate"),
                "cumulative_rate": r.get("cumulative_rate"),
                "rate_type": r.get("rate_type"),
                "season": r.get("season"),
                "week_ending_date": r.get("week_ending_date"),
                "source_id": age_source_id,
            })
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        page_idx += 1

    out_csv = tables_dir / "fact_hospitalization_weekly.csv"
    fieldnames = ["state_code", "mmwr_year", "mmwr_week", "age_group_code", "pathogen_code",
                  "surveillance_network", "sex", "race_eth", "weekly_rate", "cumulative_rate",
                  "rate_type", "season", "week_ending_date", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in pivot_rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    try:
        import pandas as pd
        df = pd.DataFrame(pivot_rows, columns=fieldnames).astype("string")
        out_parquet = tables_dir / "fact_hospitalization_weekly.parquet"
        df.to_parquet(out_parquet, compression="zstd", index=False)
    except Exception as exc:
        log_decision("bootstrap", SOURCE, "parquet_skip", f"{exc}")

    write_last_extracted(SOURCE)


def main() -> None:
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    with httpx.Client(headers=headers, timeout=90) as client:
        run(client)


if __name__ == "__main__":
    main()
