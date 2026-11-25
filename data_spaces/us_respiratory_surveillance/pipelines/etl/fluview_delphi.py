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
    WINDOW_END,
    WINDOW_START,
    decisions_path,
    epiweek_int,
    fetch_with_retry,
    integrity_json,
    iter_mmwr_weeks,
    log_decision,
    record_dataset_slice,
    sha16,
    write_last_extracted,
)

DELPHI_BASE = "https://api.delphi.cmu.edu/epidata"

ILI_REGIONS_STATE = [s[0].lower() for s in US_STATES]
ILI_REGIONS_HHS = [f"hhs{i}" for i in range(1, 11)]
ILI_REGIONS_NAT = ["nat"]
ILI_REGIONS = ILI_REGIONS_NAT + ILI_REGIONS_HHS + ILI_REGIONS_STATE

NREVSS_REGIONS = ILI_REGIONS_HHS + ILI_REGIONS_NAT


POSTAL_TO_FIPS = {s[0]: s[1] for s in US_STATES}

def region_to_state_code(region: str) -> str:
    r = region.lower()
    if r == "nat":
        return "US"
    if r.startswith("hhs"):
        return "HHS" + r[3:]
    fips = POSTAL_TO_FIPS.get(r.upper())
    if fips is None:
        raise KeyError(f"unknown region: {region}")
    return fips


def _year_chunk_epiweek_range(year: int) -> tuple[int, int]:
    weeks = [w for (y, w) in iter_mmwr_weeks(WINDOW_START, WINDOW_END) if y == year]
    if not weeks:
        return -1, -1
    return epiweek_int(year, min(weeks)), epiweek_int(year, max(weeks))


def _years_in_window() -> list[int]:
    return sorted({y for (y, _) in iter_mmwr_weeks(WINDOW_START, WINDOW_END)})


LAYER_ILI = "outpatient_surveillance"
SOURCE_ILI = "cdc_fluview_ilinet"

AGE_COL_TO_CODE = {
    "num_age_0": "0-4",
    "num_age_1": "5-24",
    "num_age_2": "25-49",
    "num_age_3": "50-64",
    "num_age_4": "65+",
}


def _ili_pivot_row(row: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    base = {
        "state_code": region_to_state_code(row["region"]),
        "mmwr_year": row["epiweek"] // 100,
        "mmwr_week": row["epiweek"] % 100,
        "issue": row["issue"],
        "lag": row["lag"],
        "num_patients": row.get("num_patients"),
        "num_providers": row.get("num_providers"),
        "wili": row.get("wili"),
        "ili": row.get("ili"),
        "source_id": SOURCE_ILI,
    }
    out.append({**base, "age_group_code": "total", "num_ili": row.get("num_ili")})
    has_any_age = any(row.get(c) is not None for c in AGE_COL_TO_CODE)
    if has_any_age:
        for col, code in AGE_COL_TO_CODE.items():
            out.append({**base, "age_group_code": code, "num_ili": row.get(col)})
    return out


def run_ilinet(client: httpx.Client) -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER_ILI / "raw" / SOURCE_ILI
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER_ILI / "tables" / SOURCE_ILI
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    pivot_rows: list[dict[str, Any]] = []

    years = _years_in_window()
    for region in ILI_REGIONS:
        for year in years:
            start_ew, end_ew = _year_chunk_epiweek_range(year)
            if start_ew < 0:
                continue
            slice_key = f"{region}_{year}"
            if (raw_dir / f"{slice_key}.json").exists():
                content = (raw_dir / f"{slice_key}.json").read_bytes()
                payload = json.loads(content)
                if payload.get("result") == 1:
                    for r in payload.get("epidata", []):
                        pivot_rows.extend(_ili_pivot_row(r))
                continue
            try:
                resp = fetch_with_retry(client, "GET", f"{DELPHI_BASE}/fluview/", params={
                    "regions": region,
                    "epiweeks": f"{start_ew}-{end_ew}",
                    "issues": f"{start_ew}-{epiweek_int(*WINDOW_END)}",
                })
                if resp.status_code != 200:
                    record_dataset_slice(LAYER_ILI, SOURCE_ILI, slice_key, "fail",
                                         http_status=resp.status_code, region=region, year=year)
                    log_decision("bootstrap", SOURCE_ILI, "slice_skip",
                                 f"{slice_key}: http {resp.status_code}")
                    continue
                ok, reason = integrity_json(resp.content)
                if not ok:
                    record_dataset_slice(LAYER_ILI, SOURCE_ILI, slice_key, "fail",
                                         reason=reason, region=region, year=year)
                    log_decision("bootstrap", SOURCE_ILI, "slice_skip",
                                 f"{slice_key}: integrity {reason}")
                    continue
                payload = json.loads(resp.content)
                if payload.get("result") not in (1, -2):
                    record_dataset_slice(LAYER_ILI, SOURCE_ILI, slice_key, "fail",
                                         reason=f"result={payload.get('result')}",
                                         region=region, year=year,
                                         message=payload.get("message"))
                    log_decision("bootstrap", SOURCE_ILI, "slice_skip",
                                 f"{slice_key}: result {payload.get('result')}")
                    continue
                rows = payload.get("epidata", []) or []
                (raw_dir / f"{slice_key}.json").write_bytes(resp.content)
                for r in rows:
                    pivot_rows.extend(_ili_pivot_row(r))
                record_dataset_slice(LAYER_ILI, SOURCE_ILI, slice_key, "ok",
                                     region=region, year=year, rows=len(rows),
                                     bytes=len(resp.content),
                                     sha16=sha16(resp.content))
                time.sleep(1.0)
            except Exception as exc:
                record_dataset_slice(LAYER_ILI, SOURCE_ILI, slice_key, "fail",
                                     error=str(exc), region=region, year=year)
                log_decision("bootstrap", SOURCE_ILI, "slice_skip",
                             f"{slice_key}: {exc}")

    out_csv = tables_dir / "fact_ili_weekly.csv"
    fieldnames = ["state_code", "mmwr_year", "mmwr_week", "age_group_code",
                  "issue", "lag", "num_ili", "num_patients", "num_providers",
                  "wili", "ili", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in pivot_rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    try:
        import pandas as pd
        df = pd.DataFrame(pivot_rows, columns=fieldnames)
        for c in ("num_ili", "num_patients", "num_providers", "wili", "ili", "lag", "issue"):
            df[c] = df[c].astype("string")
        parquet_root = tables_dir / "fact_ili_weekly_parquet"
        parquet_root.mkdir(parents=True, exist_ok=True)
        for year, sub in df.groupby("mmwr_year"):
            sub.to_parquet(parquet_root / f"year={int(year)}.parquet",
                           compression="zstd", index=False)
    except Exception as exc:
        log_decision("bootstrap", SOURCE_ILI, "parquet_skip", f"parquet write failed: {exc}")

    write_last_extracted(SOURCE_ILI)


LAYER_NREVSS = "lab_virology"
SOURCE_NREVSS = "cdc_fluview_nrevss"


def _nrevss_normalize_row(row: dict[str, Any]) -> list[dict[str, Any]]:
    base = {
        "state_code": region_to_state_code(row["region"]),
        "mmwr_year": row["epiweek"] // 100,
        "mmwr_week": row["epiweek"] % 100,
        "source_id": SOURCE_NREVSS,
    }
    out: list[dict[str, Any]] = []
    out.append({**base, "subtype_code": "FLU_A_TOTAL", "total_specimens": row.get("total_specimens"),
                "positive_count": row.get("total_a"), "percent_positive": row.get("percent_a")})
    out.append({**base, "subtype_code": "FLU_B_TOTAL", "total_specimens": row.get("total_specimens"),
                "positive_count": row.get("total_b"), "percent_positive": row.get("percent_b")})
    out.append({**base, "subtype_code": "FLU_ANY", "total_specimens": row.get("total_specimens"),
                "positive_count": None, "percent_positive": row.get("percent_positive")})
    return out


def run_nrevss(client: httpx.Client) -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER_NREVSS / "raw" / SOURCE_NREVSS
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER_NREVSS / "tables" / SOURCE_NREVSS
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    pivot_rows: list[dict[str, Any]] = []
    years = _years_in_window()
    for region in NREVSS_REGIONS:
        for year in years:
            start_ew, end_ew = _year_chunk_epiweek_range(year)
            if start_ew < 0:
                continue
            slice_key = f"{region}_{year}"
            raw_path = raw_dir / f"{slice_key}.json"
            if raw_path.exists():
                content = raw_path.read_bytes()
                payload = json.loads(content)
                if payload.get("result") == 1:
                    for r in payload.get("epidata", []):
                        pivot_rows.extend(_nrevss_normalize_row(r))
                continue
            try:
                resp = fetch_with_retry(client, "GET", f"{DELPHI_BASE}/fluview_clinical/", params={
                    "regions": region,
                    "epiweeks": f"{start_ew}-{end_ew}",
                })
                if resp.status_code != 200:
                    record_dataset_slice(LAYER_NREVSS, SOURCE_NREVSS, slice_key, "fail",
                                         http_status=resp.status_code, region=region, year=year)
                    continue
                ok, reason = integrity_json(resp.content)
                if not ok:
                    record_dataset_slice(LAYER_NREVSS, SOURCE_NREVSS, slice_key, "fail",
                                         reason=reason, region=region, year=year)
                    continue
                payload = json.loads(resp.content)
                if payload.get("result") not in (1, -2):
                    record_dataset_slice(LAYER_NREVSS, SOURCE_NREVSS, slice_key, "fail",
                                         reason=f"result={payload.get('result')}",
                                         region=region, year=year)
                    continue
                rows = payload.get("epidata", []) or []
                raw_path.write_bytes(resp.content)
                for r in rows:
                    pivot_rows.extend(_nrevss_normalize_row(r))
                record_dataset_slice(LAYER_NREVSS, SOURCE_NREVSS, slice_key, "ok",
                                     region=region, year=year, rows=len(rows),
                                     bytes=len(resp.content), sha16=sha16(resp.content))
                time.sleep(0.4)
            except Exception as exc:
                record_dataset_slice(LAYER_NREVSS, SOURCE_NREVSS, slice_key, "fail",
                                     error=str(exc), region=region, year=year)
                log_decision("bootstrap", SOURCE_NREVSS, "slice_skip", f"{slice_key}: {exc}")

    out_csv = tables_dir / "fact_virology_weekly.csv"
    fieldnames = ["state_code", "mmwr_year", "mmwr_week", "subtype_code",
                  "total_specimens", "positive_count", "percent_positive", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in pivot_rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    write_last_extracted(SOURCE_NREVSS)


def main() -> None:
    import os
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    api_key = os.getenv("DELPHI_API_KEY", "").strip()
    base_params: dict[str, str] = {"api_key": api_key} if api_key else {}
    with httpx.Client(headers=headers, timeout=60, params=base_params) as client:
        run_ilinet(client)
        run_nrevss(client)


if __name__ == "__main__":
    main()
