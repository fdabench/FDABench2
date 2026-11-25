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

NAME_TO_FIPS = {s[2]: s[1] for s in US_STATES}
LAYER = "vaccination"
PAGE_SIZE = 50000


def _geo_to_state_code(geo_level: str, geo_name: str) -> str | None:
    g = (geo_level or "").lower()
    if g == "national":
        return "US"
    if g == "state":
        return NAME_TO_FIPS.get(geo_name)
    if g.startswith("region"):
        try:
            n = int(geo_name.split()[-1])
            return f"HHS{n}"
        except Exception:
            return None
    return None


def _week_ending_to_mmwr(week_ending_iso: str) -> tuple[int, int] | None:
    if not week_ending_iso:
        return None
    s = week_ending_iso[:10]
    try:
        d = date.fromisoformat(s)
    except ValueError:
        return None
    return _mmwr_year_week(d)


def _fetch_paged(client: httpx.Client, url: str, source_id: str, layer: str,
                 raw_dir, where_clause: str) -> list[dict[str, Any]]:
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
                resp = fetch_with_retry(client, "GET", url, params={
                    "$where": where_clause,
                    "$limit": str(PAGE_SIZE),
                    "$offset": str(offset),
                })
                if resp.status_code != 200:
                    record_dataset_slice(layer, source_id, slice_key, "fail",
                                         http_status=resp.status_code, offset=offset)
                    break
                ok, reason = integrity_json(resp.content)
                if not ok:
                    record_dataset_slice(layer, source_id, slice_key, "fail",
                                         reason=reason, offset=offset)
                    break
                raw_path.write_bytes(resp.content)
                page = json.loads(resp.content)
                record_dataset_slice(layer, source_id, slice_key, "ok",
                                     offset=offset, rows=len(page),
                                     bytes=len(resp.content), sha16=sha16(resp.content))
                time.sleep(0.5)
            except Exception as exc:
                record_dataset_slice(layer, source_id, slice_key, "fail", error=str(exc))
                log_decision("bootstrap", source_id, "page_fail", str(exc))
                break
        if not page:
            break
        rows.extend(page)
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        page_idx += 1
    return rows


def _normalize_vax_row(r: dict[str, Any], pathogen_code: str, source_id: str) -> dict[str, Any] | None:
    sc = _geo_to_state_code(r.get("geographic_level", ""), r.get("geographic_name", ""))
    if sc is None:
        return None
    yw = _week_ending_to_mmwr(r.get("week_ending", ""))
    if yw is None:
        return None
    indicator_cat = (r.get("indicator_category_label") or "").strip()
    if indicator_cat != "Received a vaccination":
        return None
    return {
        "state_code": sc,
        "mmwr_year": yw[0],
        "mmwr_week": yw[1],
        "age_group_code": r.get("demographic_name"),
        "pathogen_code": pathogen_code,
        "dose_class": r.get("indicator_label"),
        "demographic_level": r.get("demographic_level"),
        "coverage_pct": r.get("estimates") or r.get("estimate"),
        "ci_half_width": r.get("ci_half_width_95pct"),
        "unweighted_sample_size": r.get("unweighted_sample_size"),
        "season_label": r.get("influenza_season") or r.get("covid_season"),
        "source_id": source_id,
    }


SOURCES = [
    ("cdc_fluvaxview",              "https://data.cdc.gov/resource/sw5n-wg2p.json", "FLU"),
    ("cdc_covid_vax_jurisdiction",  "https://data.cdc.gov/resource/ksfb-ug5d.json", "COVID"),
]


def run() -> None:
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    pivot_all: list[dict[str, Any]] = []
    with httpx.Client(headers=headers, timeout=90) as client:
        for source_id, url, pathogen in SOURCES:
            raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / source_id
            tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / source_id
            raw_dir.mkdir(parents=True, exist_ok=True)
            tables_dir.mkdir(parents=True, exist_ok=True)
            rows = _fetch_paged(client, url, source_id, LAYER, raw_dir,
                                "week_ending >= '2023-01-01'")
            pivot: list[dict[str, Any]] = []
            for r in rows:
                norm = _normalize_vax_row(r, pathogen, source_id)
                if norm is not None:
                    pivot.append(norm)
            out_csv = tables_dir / "fact_vaccination_coverage_weekly.csv"
            fieldnames = ["state_code", "mmwr_year", "mmwr_week", "age_group_code",
                          "pathogen_code", "dose_class", "demographic_level",
                          "coverage_pct", "ci_half_width", "unweighted_sample_size",
                          "season_label", "source_id"]
            with out_csv.open("w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=fieldnames)
                w.writeheader()
                for p in pivot:
                    w.writerow({k: p.get(k) for k in fieldnames})
            pivot_all.extend(pivot)
            write_last_extracted(source_id)

    if pivot_all:
        try:
            import pandas as pd
            combined_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "_combined"
            combined_dir.mkdir(parents=True, exist_ok=True)
            df = pd.DataFrame(pivot_all).astype("string")
            df.to_parquet(combined_dir / "fact_vaccination_coverage_weekly.parquet",
                          compression="zstd", index=False)
        except Exception as exc:
            log_decision("bootstrap", "vaccination", "parquet_skip", str(exc))


def main() -> None:
    run()


if __name__ == "__main__":
    main()
