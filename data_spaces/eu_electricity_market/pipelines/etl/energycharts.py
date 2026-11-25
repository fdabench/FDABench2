from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from datetime import datetime, timezone

from _collect import (
    COUNTRIES,
    SCENARIO_ROOT,
    already_ok,
    country_index,
    fetch_with_retry,
    iter_months,
    iter_years,
    log_bootstrap,
    log_decision,
    month_bounds_utc,
    record_slice,
    sha16,
    write_bytes_atomic,
)


def _chunk_year_bounds(start: str, end: str) -> list[tuple[str, str, str]]:
    sy, sm = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    out: list[tuple[str, str, str]] = []
    for y in range(sy, ey + 1):
        chunk_start_m = sm if y == sy else 1
        chunk_end_m = em if y == ey else 12
        s = datetime(y, chunk_start_m, 1, tzinfo=timezone.utc)
        if chunk_end_m == 12:
            e = datetime(y + 1, 1, 1, tzinfo=timezone.utc)
        else:
            e = datetime(y, chunk_end_m + 1, 1, tzinfo=timezone.utc)
        out.append((str(y),
                    s.isoformat().replace("+00:00", "Z"),
                    e.isoformat().replace("+00:00", "Z")))
    return out

BASE = "https://api.energy-charts.info"
SOURCE_ID_BY_COMPONENT = {
    "load": "energycharts_load",
    "generation": "energycharts_generation",
    "prices": "energycharts_prices",
    "cbpf": "energycharts_cbpf",
    "installed_power": "energycharts_installed_power",
}
LAYER_BY_COMPONENT = {
    "load": "load",
    "generation": "generation",
    "prices": "prices",
    "cbpf": "cross_border_flow",
    "installed_power": "generation",
}


ENDPOINT_ALIASES: dict[str, list[str]] = {
    "load":            ["/total_load", "/load", "/public_power"],
    "generation":      ["/public_power"],
    "prices":          ["/price"],
    "cbpf":            ["/cbpf"],
    "installed_power": ["/installed_power"],
}


def _probe_endpoint(client: httpx.Client, component: str, sample_params: dict) -> str:
    for path in ENDPOINT_ALIASES[component]:
        try:
            resp = fetch_with_retry(client, "GET", BASE + path, params=sample_params)
            if resp.status_code == 200:
                return path
        except Exception:
            continue
    raise RuntimeError(f"no working endpoint for component={component}")


def _raw_dir(layer: str, source_id: str) -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / layer / "raw" / source_id.split("_", 1)[-1]
    p.mkdir(parents=True, exist_ok=True)
    return p


def _tables_dir(layer: str, source_id: str) -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / layer / "tables" / source_id.split("_", 1)[-1]
    p.mkdir(parents=True, exist_ok=True)
    return p


def _capture_monthly(
    client: httpx.Client,
    *,
    component: str,
    endpoint: str,
    geo_label: str,
    geo_param: dict,
    month: str,
) -> dict | None:
    source_id = SOURCE_ID_BY_COMPONENT[component]
    layer = LAYER_BY_COMPONENT[component]
    slice_key = f"{geo_label}__{month}"
    if already_ok(layer, source_id, slice_key):
        return None

    start_iso, end_iso = month_bounds_utc(month)
    params = {**geo_param, "start": start_iso, "end": end_iso}
    return _capture(client, component, endpoint, geo_label, slice_key,
                    f"{geo_label}__{month}", params)


def _capture_yearly_chunk(
    client: httpx.Client,
    *,
    component: str,
    endpoint: str,
    geo_label: str,
    geo_param: dict,
    year_label: str,
    start_iso: str,
    end_iso: str,
) -> dict | None:
    source_id = SOURCE_ID_BY_COMPONENT[component]
    layer = LAYER_BY_COMPONENT[component]
    slice_key = f"{geo_label}__y{year_label}"
    if already_ok(layer, source_id, slice_key):
        return None
    params = {**geo_param, "start": start_iso, "end": end_iso}
    return _capture(client, component, endpoint, geo_label, slice_key,
                    f"{geo_label}__y{year_label}", params)


def _capture(
    client: httpx.Client,
    component: str,
    endpoint: str,
    geo_label: str,
    slice_key: str,
    raw_basename: str,
    params: dict,
) -> dict | None:
    source_id = SOURCE_ID_BY_COMPONENT[component]
    layer = LAYER_BY_COMPONENT[component]
    try:
        resp = fetch_with_retry(client, "GET", BASE + endpoint, params=params)
    except Exception as exc:
        record_slice(layer, source_id, slice_key, "fail", error=str(exc))
        log_decision("bootstrap", source_id, "slice_skip", f"{slice_key}: {exc}")
        return None

    if resp.status_code != 200:
        record_slice(layer, source_id, slice_key, "fail",
                     http=resp.status_code, body=resp.text[:200])
        log_decision("bootstrap", source_id, "slice_skip",
                     f"{slice_key}: http_{resp.status_code}")
        return None

    raw_path = _raw_dir(layer, source_id) / f"{raw_basename}.json"
    write_bytes_atomic(raw_path, resp.content)

    try:
        payload = resp.json()
    except json.JSONDecodeError as exc:
        record_slice(layer, source_id, slice_key, "fail", error=f"json_decode: {exc}")
        return None

    record_slice(
        layer, source_id, slice_key, "ok",
        bytes=len(resp.content),
        sha16=sha16(resp.content),
        endpoint=endpoint,
        geo=geo_label,
    )
    return {"slice_key": slice_key, "geo": geo_label, "payload": payload, "raw_path": str(raw_path)}


def _aggregate_to_hourly(unix_seconds: list[int], values: list[float]) -> tuple[list[int], list[float]]:
    if not unix_seconds:
        return [], []
    df = pd.DataFrame({"ts": pd.to_datetime(unix_seconds, unit="s", utc=True), "v": values})
    df["hour"] = df["ts"].dt.floor("h")
    g = df.groupby("hour", as_index=False)["v"].mean()
    return [int(t.timestamp()) for t in g["hour"]], g["v"].tolist()


def _normalize_load(slice_blob: dict, country_iso2: str) -> pd.DataFrame:
    p = slice_blob["payload"]
    us = p.get("unix_seconds") or []
    vals = p.get("load") or []
    hours, hvals = _aggregate_to_hourly(us, vals)
    return pd.DataFrame({
        "country_iso2": country_iso2,
        "ts_utc": pd.to_datetime(hours, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "load_mw": hvals,
    })


def _normalize_public_power(slice_blob: dict, country_iso2: str) -> pd.DataFrame:
    p = slice_blob["payload"]
    us = p.get("unix_seconds") or []
    rows: list[pd.DataFrame] = []
    for entry in p.get("production_types") or []:
        ptype = entry.get("name", "unknown")
        vals = entry.get("data") or []
        hours, hvals = _aggregate_to_hourly(us, vals)
        rows.append(pd.DataFrame({
            "country_iso2": country_iso2,
            "production_type_code": ptype,
            "ts_utc": pd.to_datetime(hours, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generation_mw": hvals,
        }))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["country_iso2", "production_type_code", "ts_utc", "generation_mw"]
    )


def _normalize_price(slice_blob: dict, bidding_zone_id: str) -> pd.DataFrame:
    p = slice_blob["payload"]
    us = p.get("unix_seconds") or []
    vals = p.get("price") or []
    return pd.DataFrame({
        "bidding_zone_id": bidding_zone_id,
        "ts_utc": pd.to_datetime(us, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "day_ahead_price_eur_mwh": vals,
    })


_COUNTRY_NAME_TO_ISO2 = {
    "Austria": "AT", "Belgium": "BE", "Bulgaria": "BG", "Croatia": "HR",
    "Cyprus": "CY", "Czechia": "CZ", "Czech Republic": "CZ", "Denmark": "DK",
    "Estonia": "EE", "Finland": "FI", "France": "FR", "Germany": "DE",
    "Greece": "GR", "Hungary": "HU", "Ireland": "IE", "Italy": "IT",
    "Latvia": "LV", "Lithuania": "LT", "Luxembourg": "LU", "Malta": "MT",
    "Netherlands": "NL", "Norway": "NO", "Poland": "PL", "Portugal": "PT",
    "Romania": "RO", "Slovakia": "SK", "Slovenia": "SI", "Spain": "ES",
    "Sweden": "SE", "Switzerland": "CH", "United Kingdom": "GB",
    "Great Britain": "GB", "Albania": "AL", "North Macedonia": "MK",
    "Montenegro": "ME", "Serbia": "RS", "Bosnia and Herzegovina": "BA",
    "Ukraine": "UA", "Moldova": "MD", "Belarus": "BY",
    "Russia": "RU", "Turkey": "TR", "Kosovo": "XK",
}


def _normalize_cbpf(slice_blob: dict, country_iso2: str) -> pd.DataFrame:
    p = slice_blob["payload"]
    us = p.get("unix_seconds") or []
    rows: list[pd.DataFrame] = []
    series = p.get("countries") or p.get("series") or p.get("flows") or []
    for entry in series:
        partner = entry.get("name") or entry.get("country") or "unknown"
        partner_iso2 = _COUNTRY_NAME_TO_ISO2.get(partner, "XX")
        vals = entry.get("data") or []
        hours, hvals = _aggregate_to_hourly(us, vals)
        rows.append(pd.DataFrame({
            "country_from_iso2": country_iso2,
            "country_to_iso2": partner_iso2,
            "partner_label_raw": partner,
            "ts_utc": pd.to_datetime(hours, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "net_flow_mw": hvals,
        }))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["country_from_iso2", "country_to_iso2", "partner_label_raw",
                 "ts_utc", "net_flow_mw"]
    )


def _normalize_installed(slice_blob: dict, country_iso2: str) -> pd.DataFrame:
    p = slice_blob["payload"]
    years = p.get("years") or p.get("time") or []
    rows: list[pd.DataFrame] = []
    for entry in p.get("production_types") or []:
        ptype = entry.get("name", "unknown")
        vals = entry.get("data") or []
        rows.append(pd.DataFrame({
            "country_iso2": country_iso2,
            "production_type_code": ptype,
            "year": [str(y) for y in years[:len(vals)]],
            "installed_capacity_gw": vals,
        }))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["country_iso2", "production_type_code", "year", "installed_capacity_gw"]
    )


def _write_parquet_partitioned(df: pd.DataFrame, base_dir: Path, time_col: str = "ts_utc") -> Path:
    if df.empty:
        return base_dir
    if time_col == "ts_utc":
        df = df.copy()
        df["year"] = df[time_col].str.slice(0, 4)
    else:
        df = df.copy()
        df["year"] = df[time_col].astype(str).str.slice(0, 4)
    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_to_dataset(
        table,
        root_path=str(base_dir),
        partition_cols=["year"],
        compression="zstd",
        compression_level=3,
    )
    return base_dir


def _run_hourly_component(
    client: httpx.Client,
    component: str,
    countries: list[dict],
    start: str,
    end: str,
    *,
    endpoint: str,
    geo_param_factory,
    geo_label_factory,
    normalizer,
    layer_dir_name: str,
) -> int:
    log_decision("bootstrap", SOURCE_ID_BY_COMPONENT[component], "endpoint_chosen", endpoint)
    rows_total = 0
    chunks = _chunk_year_bounds(start, end)
    for c in countries:
        all_df: list[pd.DataFrame] = []
        geo_label = geo_label_factory(c)
        for year_label, s_iso, e_iso in chunks:
            blob = _capture_yearly_chunk(
                client,
                component=component,
                endpoint=endpoint,
                geo_label=geo_label,
                geo_param=geo_param_factory(c),
                year_label=year_label,
                start_iso=s_iso,
                end_iso=e_iso,
            )
            if blob is None:
                continue
            df = normalizer(blob, geo_label if component == "prices" else c["iso2"])
            if df is not None and not df.empty:
                all_df.append(df)
        if all_df:
            full = pd.concat(all_df, ignore_index=True)
            base = _tables_dir(layer_dir_name, SOURCE_ID_BY_COMPONENT[component])
            _write_parquet_partitioned(full, base / geo_label.replace("/", "-"))
            rows_total += len(full)
    log_bootstrap(SOURCE_ID_BY_COMPONENT[component], "completed", rows=rows_total)
    return rows_total


def run_load(client: httpx.Client, countries: list[dict], start: str, end: str) -> int:
    endpoint = _probe_endpoint(client, "load", {
        "country": countries[0]["ec_country"],
        "start": "2024-01-01T00:00+00:00",
        "end": "2024-01-01T05:00+00:00",
    })
    return _run_hourly_component(
        client, "load", countries, start, end,
        endpoint=endpoint,
        geo_param_factory=lambda c: {"country": c["ec_country"]},
        geo_label_factory=lambda c: c["iso2"],
        normalizer=_normalize_load,
        layer_dir_name="load",
    )


def run_generation(client: httpx.Client, countries: list[dict], start: str, end: str) -> int:
    return _run_hourly_component(
        client, "generation", countries, start, end,
        endpoint="/public_power",
        geo_param_factory=lambda c: {"country": c["ec_country"]},
        geo_label_factory=lambda c: c["iso2"],
        normalizer=_normalize_public_power,
        layer_dir_name="generation",
    )


def run_prices(client: httpx.Client, countries: list[dict], start: str, end: str) -> int:
    return _run_hourly_component(
        client, "prices", countries, start, end,
        endpoint="/price",
        geo_param_factory=lambda c: {"bzn": c["bidding_zone"]},
        geo_label_factory=lambda c: c["zone_label"],
        normalizer=_normalize_price,
        layer_dir_name="prices",
    )


def run_cbpf(client: httpx.Client, countries: list[dict], start: str, end: str) -> int:
    return _run_hourly_component(
        client, "cbpf", countries, start, end,
        endpoint="/cbpf",
        geo_param_factory=lambda c: {"country": c["ec_country"]},
        geo_label_factory=lambda c: c["iso2"],
        normalizer=_normalize_cbpf,
        layer_dir_name="cross_border_flow",
    )


def run_installed_power(client: httpx.Client, countries: list[dict]) -> int:
    component = "installed_power"
    endpoint = "/installed_power"
    log_decision("bootstrap", SOURCE_ID_BY_COMPONENT[component], "endpoint_chosen", endpoint)
    rows_total = 0
    source_id = SOURCE_ID_BY_COMPONENT[component]
    layer = LAYER_BY_COMPONENT[component]
    for c in countries:
        slice_key = f"{c['iso2']}__yearly"
        if already_ok(layer, source_id, slice_key):
            continue
        params = {"country": c["ec_country"], "time_step": "yearly"}
        try:
            resp = fetch_with_retry(client, "GET", BASE + endpoint, params=params)
        except Exception as exc:
            record_slice(layer, source_id, slice_key, "fail", error=str(exc))
            continue
        if resp.status_code != 200:
            record_slice(layer, source_id, slice_key, "fail",
                         http=resp.status_code, body=resp.text[:200])
            continue
        raw_path = _raw_dir(layer, source_id) / f"{c['iso2']}__yearly.json"
        write_bytes_atomic(raw_path, resp.content)
        try:
            payload = resp.json()
        except json.JSONDecodeError as exc:
            record_slice(layer, source_id, slice_key, "fail", error=f"json_decode: {exc}")
            continue
        record_slice(
            layer, source_id, slice_key, "ok",
            bytes=len(resp.content),
            sha16=sha16(resp.content),
            endpoint=endpoint,
        )
        df = _normalize_installed({"payload": payload}, c["iso2"])
        if not df.empty:
            base = _tables_dir(layer, source_id)
            df.to_csv(base / f"{c['iso2']}.csv", index=False)
            rows_total += len(df)
    log_bootstrap(source_id, "completed", rows=rows_total)
    return rows_total


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--component", choices=list(SOURCE_ID_BY_COMPONENT) + ["all"], default="all")
    p.add_argument("--countries", default="")
    p.add_argument("--start", default="2023-04")
    p.add_argument("--end", default="2026-03")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    cidx = country_index()
    if args.countries:
        countries = [cidx[s.strip().upper()] for s in args.countries.split(",") if s.strip()]
    else:
        countries = list(COUNTRIES)

    with httpx.Client(headers={"User-Agent": "archive-eu_electricity_market/1.0"}) as client:
        if args.component in {"installed_power", "all"}:
            run_installed_power(client, countries)
        if args.component in {"prices", "all"}:
            run_prices(client, countries, args.start, args.end)
        if args.component in {"generation", "load", "all"}:
            run_generation(client, countries, args.start, args.end)
        if args.component in {"cbpf", "all"}:
            run_cbpf(client, countries, args.start, args.end)


if __name__ == "__main__":
    main()
