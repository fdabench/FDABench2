from __future__ import annotations

import csv
import json
import time
from datetime import date
from typing import Any

import httpx

from ._collect import (
    SCENARIO_ROOT,
    US_STATES,
    _mmwr_year_week,
    fetch_with_retry,
    integrity_json,
    log_decision,
    record_dataset_slice,
    sha16,
    write_last_extracted,
)

LAYER = "lab_virology"
PAGE_SIZE = 50000

NAME_TO_FIPS = {s[2]: s[1] for s in US_STATES}


def _level_to_state_code(level: str) -> str | None:
    if level == "National":
        return "US"
    if level.startswith("Region "):
        try:
            n = int(level.split()[-1])
            return f"HHS{n}"
        except Exception:
            return None
    if level == "State":
        return "STATE_AGG"
    return None


def _date_to_mmwr(iso_str: str) -> tuple[int, int] | None:
    if not iso_str:
        return None
    try:
        d = date.fromisoformat(iso_str[:10])
    except ValueError:
        return None
    return _mmwr_year_week(d)


SOURCE_RGNM = "cdc_resp_naat_positivity"
URL_RGNM = "https://data.cdc.gov/resource/rgnm-fkqb.json"

PATHOGEN_RGNM_TO_CODE = {
    "RSV":         "RSV",
    "SARS-COV-2":  "COVID",
    "Adenovirus":  "ADENO",
    "HMPV":        "HMPV",
    "HCOV":        "HCOV",
    "PIV":         "PIV",
    "RV/EV":       "RVEV",
}


def run_rgnm(client: httpx.Client) -> list[dict[str, Any]]:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_RGNM
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_RGNM
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    offset = 0
    page_idx = 0
    while True:
        slice_key = f"page_{page_idx:04d}"
        raw_path = raw_dir / f"{slice_key}.json"
        if raw_path.exists():
            page = json.loads(raw_path.read_bytes())
        else:
            try:
                resp = fetch_with_retry(client, "GET", URL_RGNM, params={
                    "$where": "mmwrweek_end >= '2023-01-01'",
                    "$limit": str(PAGE_SIZE),
                    "$offset": str(offset),
                    "$order": "mmwrweek_end, level, pathogen, subtype",
                })
                if resp.status_code != 200:
                    record_dataset_slice(LAYER, SOURCE_RGNM, slice_key, "fail",
                                         http_status=resp.status_code, offset=offset)
                    break
                ok, reason = integrity_json(resp.content)
                if not ok:
                    record_dataset_slice(LAYER, SOURCE_RGNM, slice_key, "fail",
                                         reason=reason, offset=offset)
                    break
                raw_path.write_bytes(resp.content)
                page = json.loads(resp.content)
                record_dataset_slice(LAYER, SOURCE_RGNM, slice_key, "ok",
                                     offset=offset, rows=len(page),
                                     bytes=len(resp.content), sha16=sha16(resp.content))
                time.sleep(0.5)
            except Exception as exc:
                record_dataset_slice(LAYER, SOURCE_RGNM, slice_key, "fail", error=str(exc))
                log_decision("bootstrap", SOURCE_RGNM, "page_fail", str(exc))
                break
        if not page:
            break
        for r in page:
            sc = _level_to_state_code(r.get("level", ""))
            if sc is None:
                continue
            yw = _date_to_mmwr(r.get("mmwrweek_end", ""))
            if yw is None:
                continue
            patho = PATHOGEN_RGNM_TO_CODE.get(r.get("pathogen", ""))
            if patho is None:
                continue
            rows.append({
                "state_code": sc,
                "mmwr_year": yw[0],
                "mmwr_week": yw[1],
                "subtype_code": f"{patho}__{r.get('subtype', '').replace(' ', '_')}",
                "total_specimens": r.get("tests"),
                "positive_count": r.get("detections"),
                "percent_positive": r.get("percent_pos"),
                "source_id": SOURCE_RGNM,
            })
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        page_idx += 1

    write_last_extracted(SOURCE_RGNM)
    return rows


SOURCE_SEUZ = "cdc_resp_pathogen_positivity_natl"
URL_SEUZ = "https://data.cdc.gov/resource/seuz-s2cv.json"

PATHOGEN_SEUZ_TO_CODE = {
    "Influenza":  "FLU",
    "COVID-19":   "COVID",
    "RSV":        "RSV",
}


def run_seuz(client: httpx.Client) -> list[dict[str, Any]]:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_SEUZ
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_SEUZ
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    slice_key = "all"
    raw_path = raw_dir / f"{slice_key}.json"
    if raw_path.exists():
        page = json.loads(raw_path.read_bytes())
    else:
        try:
            resp = fetch_with_retry(client, "GET", URL_SEUZ, params={
                "$where": "week_end >= '2023-01-01'",
                "$limit": "20000",
                "$order": "week_end, pathogen",
            })
            if resp.status_code != 200:
                record_dataset_slice(LAYER, SOURCE_SEUZ, slice_key, "fail",
                                     http_status=resp.status_code)
                return []
            ok, reason = integrity_json(resp.content)
            if not ok:
                record_dataset_slice(LAYER, SOURCE_SEUZ, slice_key, "fail", reason=reason)
                return []
            raw_path.write_bytes(resp.content)
            page = json.loads(resp.content)
            record_dataset_slice(LAYER, SOURCE_SEUZ, slice_key, "ok",
                                 rows=len(page), bytes=len(resp.content), sha16=sha16(resp.content))
        except Exception as exc:
            record_dataset_slice(LAYER, SOURCE_SEUZ, slice_key, "fail", error=str(exc))
            log_decision("bootstrap", SOURCE_SEUZ, "page_fail", str(exc))
            return []
    for r in page:
        yw = _date_to_mmwr(r.get("week_end", ""))
        if yw is None:
            continue
        patho = PATHOGEN_SEUZ_TO_CODE.get(r.get("pathogen", ""))
        if patho is None:
            continue
        rows.append({
            "state_code": "US",
            "mmwr_year": yw[0],
            "mmwr_week": yw[1],
            "subtype_code": f"{patho}__OVERALL",
            "total_specimens": None,
            "positive_count": None,
            "percent_positive": r.get("percent_test_positivity"),
            "source_id": SOURCE_SEUZ,
        })
    write_last_extracted(SOURCE_SEUZ)
    return rows


def main() -> None:
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    combined_rows: list[dict[str, Any]] = []
    with httpx.Client(headers=headers, timeout=90) as client:
        combined_rows.extend(run_rgnm(client))
        combined_rows.extend(run_seuz(client))

    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "_combined"
    tables_dir.mkdir(parents=True, exist_ok=True)
    out_csv = tables_dir / "fact_virology_weekly.csv"
    fieldnames = ["state_code", "mmwr_year", "mmwr_week", "subtype_code",
                  "total_specimens", "positive_count", "percent_positive", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in combined_rows:
            w.writerow({k: r.get(k) for k in fieldnames})
    print(f"  wrote {len(combined_rows)} rows → {out_csv}")

    try:
        import pandas as pd
        df = pd.DataFrame(combined_rows, columns=fieldnames).astype("string")
        df.to_parquet(tables_dir / "fact_virology_weekly.parquet",
                      compression="zstd", index=False)
    except Exception as exc:
        log_decision("bootstrap", "virology_soda", "parquet_skip", str(exc))


if __name__ == "__main__":
    main()
