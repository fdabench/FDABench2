from __future__ import annotations

import json
from pathlib import Path

import httpx
import pandas as pd

from _collect import (
    COUNTRIES,
    SCENARIO_ROOT,
    already_ok,
    fetch_with_retry,
    log_bootstrap,
    record_slice,
    sha16,
    write_bytes_atomic,
)

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
SOURCE_ID = "eurostat_energy_balances"
LAYER = "regulation"
DATASET = "nrg_bal_c"


def _raw_dir() -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / "eurostat"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _tables_dir() -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "eurostat"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _decode_jsonstat(payload: dict, country_iso2: str, year: str) -> pd.DataFrame:
    dim = payload.get("dimension") or {}
    size = payload.get("size") or []
    ids = payload.get("id") or []
    values = payload.get("value") or {}
    if not ids or not values:
        return pd.DataFrame()

    cat_keys: list[list[str]] = []
    cat_labels: list[dict[str, str]] = []
    for d in ids:
        d_info = dim.get(d, {}).get("category", {})
        idx = d_info.get("index", {})
        if isinstance(idx, dict):
            keys = sorted(idx.keys(), key=lambda k: idx[k])
        else:
            keys = list(idx)
        cat_keys.append(keys)
        cat_labels.append(d_info.get("label", {}))

    n = 1
    strides = []
    for s in reversed(size):
        strides.append(n)
        n *= s
    strides = list(reversed(strides))

    rows = []
    for k_str, v in values.items():
        k = int(k_str)
        coords: list[str] = []
        for s, stride in zip(size, strides):
            coords.append(cat_keys[len(coords)][(k // stride) % s])
        row = {ids[i]: coords[i] for i in range(len(ids))}
        for i, dn in enumerate(ids):
            lbl = cat_labels[i].get(coords[i])
            if lbl:
                row[f"{dn}_label"] = lbl
        row["value_terajoule"] = v
        row["country_iso2"] = country_iso2
        row["year"] = year
        rows.append(row)
    return pd.DataFrame(rows)


def run(years: list[str], countries: list[dict]) -> int:
    rows_total = 0
    with httpx.Client(headers={"User-Agent": "archive-eu_electricity_market/1.0"}) as client:
        for c in countries:
            for year in years:
                slice_key = f"{c['iso2']}__{year}"
                if already_ok(LAYER, SOURCE_ID, slice_key):
                    continue
                params = {"format": "JSON", "geo": c["iso2"], "time": year, "lang": "EN"}
                try:
                    resp = fetch_with_retry(client, "GET", f"{BASE}/{DATASET}", params=params)
                except Exception as exc:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc))
                    continue
                if resp.status_code != 200:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 http=resp.status_code, body=resp.text[:200])
                    if resp.status_code == 416 or resp.status_code == 404:
                        record_slice(LAYER, SOURCE_ID, slice_key, "awaiting_publication",
                                     http=resp.status_code)
                    continue
                raw_path = _raw_dir() / f"{c['iso2']}__{year}.json"
                write_bytes_atomic(raw_path, resp.content)

                try:
                    payload = resp.json()
                except json.JSONDecodeError as exc:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=f"json_decode: {exc}")
                    continue

                record_slice(
                    LAYER, SOURCE_ID, slice_key, "ok",
                    bytes=len(resp.content),
                    sha16=sha16(resp.content),
                )
                df = _decode_jsonstat(payload, c["iso2"], year)
                if not df.empty:
                    out = _tables_dir() / f"{c['iso2']}__{year}.csv"
                    df.to_csv(out, index=False)
                    rows_total += len(df)
    log_bootstrap(SOURCE_ID, "completed", rows=rows_total)
    return rows_total


def main() -> None:
    rows = run(["2023", "2024", "2025"], list(COUNTRIES))
    print(f"eurostat: {rows:,} rows written")


if __name__ == "__main__":
    main()
