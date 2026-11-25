from __future__ import annotations

import csv
import json
import os
import time
from typing import Any

import httpx

from ._collect import (
    SCENARIO_ROOT,
    fetch_with_retry,
    integrity_json,
    log_decision,
    record_dataset_slice,
    sha16,
    write_last_extracted,
)

LAYER = "population_denominator"
SOURCE = "census_acs5_state_population"
ACS_VINTAGES = [2022, 2023, 2024]

B01001_VARS = [
    "B01001_001E",
    "B01001_003E", "B01001_027E",
    "B01001_004E", "B01001_028E",
    "B01001_005E", "B01001_029E",
    "B01001_006E", "B01001_030E",
    "B01001_007E", "B01001_008E", "B01001_009E", "B01001_010E",
    "B01001_031E", "B01001_032E", "B01001_033E", "B01001_034E",
    "B01001_011E", "B01001_012E", "B01001_013E", "B01001_014E",
    "B01001_035E", "B01001_036E", "B01001_037E", "B01001_038E",
    "B01001_015E", "B01001_016E", "B01001_017E", "B01001_018E", "B01001_019E",
    "B01001_039E", "B01001_040E", "B01001_041E", "B01001_042E", "B01001_043E",
    "B01001_020E", "B01001_021E", "B01001_022E", "B01001_023E", "B01001_024E", "B01001_025E",
    "B01001_044E", "B01001_045E", "B01001_046E", "B01001_047E", "B01001_048E", "B01001_049E",
]


def _bucket_sums(row: dict[str, str]) -> dict[str, int]:
    def s(*keys: str) -> int:
        total = 0
        for k in keys:
            v = row.get(k)
            try:
                total += int(v) if v not in (None, "", "null") else 0
            except (TypeError, ValueError):
                pass
        return total

    under_5 = s("B01001_003E", "B01001_027E")
    age_5_17 = s("B01001_004E", "B01001_028E", "B01001_005E", "B01001_029E", "B01001_006E", "B01001_030E")
    age_18_49 = s(
        "B01001_007E", "B01001_008E", "B01001_009E", "B01001_010E",
        "B01001_031E", "B01001_032E", "B01001_033E", "B01001_034E",
        "B01001_011E", "B01001_012E", "B01001_013E", "B01001_014E",
        "B01001_035E", "B01001_036E", "B01001_037E", "B01001_038E",
    )
    age_50_64 = s(
        "B01001_015E", "B01001_016E", "B01001_017E", "B01001_018E", "B01001_019E",
        "B01001_039E", "B01001_040E", "B01001_041E", "B01001_042E", "B01001_043E",
    )
    age_65p = s(
        "B01001_020E", "B01001_021E", "B01001_022E", "B01001_023E", "B01001_024E", "B01001_025E",
        "B01001_044E", "B01001_045E", "B01001_046E", "B01001_047E", "B01001_048E", "B01001_049E",
    )
    total = s("B01001_001E")
    return {
        "total_population": total,
        "pop_under_5": under_5,
        "pop_5_17": age_5_17,
        "pop_18_49": age_18_49,
        "pop_50_64": age_50_64,
        "pop_65_plus": age_65p,
    }


def run() -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    api_key = os.getenv("CENSUS_API_KEY", "").strip()
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}

    pivot_rows: list[dict[str, Any]] = []
    with httpx.Client(headers=headers, timeout=60) as client:
        for vintage in ACS_VINTAGES:
            slice_key = f"acs5_{vintage}"
            raw_path = raw_dir / f"{slice_key}.json"
            if raw_path.exists():
                content = raw_path.read_bytes()
                payload = json.loads(content)
            else:
                params = {
                    "get": "NAME," + ",".join(B01001_VARS),
                    "for": "state:*",
                }
                if api_key:
                    params["key"] = api_key
                url = f"https://api.census.gov/data/{vintage}/acs/acs5"
                try:
                    resp = fetch_with_retry(client, "GET", url, params=params)
                    if resp.status_code != 200:
                        record_dataset_slice(LAYER, SOURCE, slice_key, "fail",
                                             http_status=resp.status_code, vintage=vintage)
                        log_decision("bootstrap", SOURCE, "slice_skip",
                                     f"{slice_key}: http {resp.status_code}")
                        continue
                    ok, reason = integrity_json(resp.content)
                    if not ok:
                        record_dataset_slice(LAYER, SOURCE, slice_key, "fail",
                                             reason=reason, vintage=vintage)
                        continue
                    raw_path.write_bytes(resp.content)
                    payload = json.loads(resp.content)
                    record_dataset_slice(LAYER, SOURCE, slice_key, "ok",
                                         vintage=vintage, rows=len(payload) - 1,
                                         bytes=len(resp.content), sha16=sha16(resp.content))
                    time.sleep(0.5)
                except Exception as exc:
                    record_dataset_slice(LAYER, SOURCE, slice_key, "fail", error=str(exc))
                    log_decision("bootstrap", SOURCE, "slice_skip", f"{slice_key}: {exc}")
                    continue

            if not isinstance(payload, list) or len(payload) < 2:
                continue
            header = payload[0]
            for r in payload[1:]:
                row = dict(zip(header, r))
                buckets = _bucket_sums(row)
                pivot_rows.append({
                    "state_code": row.get("state"),
                    "acs_year": vintage,
                    **{k: str(v) for k, v in buckets.items()},
                    "source_id": SOURCE,
                })

    out_csv = tables_dir / "dim_acs_population_yearly.csv"
    fieldnames = ["state_code", "acs_year", "total_population", "pop_under_5",
                  "pop_5_17", "pop_18_49", "pop_50_64", "pop_65_plus", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in pivot_rows:
            w.writerow({k: r.get(k) for k in fieldnames})
    write_last_extracted(SOURCE)


def main() -> None:
    run()


if __name__ == "__main__":
    main()
