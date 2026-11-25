from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from _collect import COUNTRIES, SCENARIO_ROOT, record_slice, already_ok

PSEUDO_TYPES = {"Load", "Residual load", "Renewable share of load",
                "Renewable share of generation"}

COUNTRY_NAME_TO_ISO2 = {
    "Austria": "AT", "Belgium": "BE", "Bulgaria": "BG", "Croatia": "HR",
    "Cyprus": "CY", "Czechia": "CZ", "Czech Republic": "CZ", "Denmark": "DK",
    "Estonia": "EE", "Finland": "FI", "France": "FR", "Germany": "DE",
    "Greece": "GR", "Hungary": "HU", "Ireland": "IE", "Italy": "IT",
    "Latvia": "LV", "Lithuania": "LT", "Luxembourg": "LU", "Malta": "MT",
    "Netherlands": "NL", "Norway": "NO", "Poland": "PL", "Portugal": "PT",
    "Romania": "RO", "Slovakia": "SK", "Slovenia": "SI", "Spain": "ES",
    "Sweden": "SE", "Switzerland": "CH",
    "United Kingdom": "GB", "Great Britain": "GB", "UK": "GB", "Britain": "GB",
    "Albania": "AL", "North Macedonia": "MK", "Montenegro": "ME",
    "Serbia": "RS", "Bosnia and Herzegovina": "BA",
    "Ukraine": "UA", "Moldova": "MD", "Belarus": "BY",
    "Russia": "RU", "Turkey": "TR", "Kosovo": "XK",
}


def _aggregate_to_hourly(unix_seconds, values):
    if not unix_seconds:
        return [], []
    df = pd.DataFrame({"ts": pd.to_datetime(unix_seconds, unit="s", utc=True), "v": values})
    df["hour"] = df["ts"].dt.floor("h")
    g = df.groupby("hour", as_index=False)["v"].mean()
    return [int(t.timestamp()) for t in g["hour"]], g["v"].tolist()


SCENARIO_TS_START = "2023-04-01T00:00:00Z"
SCENARIO_TS_END   = "2026-04-01T00:00:00Z"


def _write_parquet(df: pd.DataFrame, base_dir: Path) -> None:
    if df.empty:
        return
    df = df.copy()
    if "ts_utc" in df.columns:
        df = df[(df["ts_utc"] >= SCENARIO_TS_START) & (df["ts_utc"] < SCENARIO_TS_END)]
    if df.empty:
        return
    df["year"] = df["ts_utc"].str.slice(0, 4)
    base_dir.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_to_dataset(
        table, root_path=str(base_dir),
        partition_cols=["year"], compression="zstd", compression_level=3,
        existing_data_behavior="overwrite_or_ignore",
    )


def rebuild_prices() -> int:
    raw_root = SCENARIO_ROOT / "output" / "datasets" / "prices" / "raw" / "prices"
    out_root = SCENARIO_ROOT / "output" / "datasets" / "prices" / "tables" / "prices"
    n = 0
    if not raw_root.exists():
        return 0
    by_zone: dict[str, list[pd.DataFrame]] = {}
    for raw_file in sorted(raw_root.glob("*.json")):
        zone, _ = raw_file.stem.split("__", 1)
        with raw_file.open() as fh:
            p = json.load(fh)
        us = p.get("unix_seconds") or []
        vals = p.get("price") or []
        if not us:
            continue
        hours, hvals = _aggregate_to_hourly(us, vals)
        if not hours:
            continue
        df = pd.DataFrame({
            "bidding_zone_id": zone,
            "ts_utc": pd.to_datetime(hours, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "day_ahead_price_eur_mwh": hvals,
        }).drop_duplicates(subset=["bidding_zone_id", "ts_utc"])
        by_zone.setdefault(zone, []).append(df)
    for zone, dfs in by_zone.items():
        full = pd.concat(dfs, ignore_index=True).drop_duplicates(subset=["bidding_zone_id", "ts_utc"])
        _write_parquet(full, out_root / zone.replace("/", "-"))
        n += len(full)
    return n


def rebuild_public_power() -> tuple[int, int]:
    candidates = [
        SCENARIO_ROOT / "output" / "datasets" / "generation" / "raw" / "generation",
        SCENARIO_ROOT / "output" / "datasets" / "generation" / "raw" / "energycharts",
        SCENARIO_ROOT / "output" / "datasets" / "load" / "raw" / "load",
        SCENARIO_ROOT / "output" / "datasets" / "load" / "raw" / "energycharts",
    ]
    raw_root = next((p for p in candidates if p.exists()), None)
    if raw_root is None:
        return 0, 0
    out_load = SCENARIO_ROOT / "output" / "datasets" / "load" / "tables" / "energycharts"
    out_gen = SCENARIO_ROOT / "output" / "datasets" / "generation" / "tables" / "energycharts"
    by_country_load: dict[str, list[pd.DataFrame]] = {}
    by_country_gen: dict[str, list[pd.DataFrame]] = {}
    for raw_file in sorted(raw_root.glob("*.json")):
        country_iso2, _ = raw_file.stem.split("__", 1)
        with raw_file.open() as fh:
            p = json.load(fh)
        us = p.get("unix_seconds") or []
        if not us:
            continue
        types = p.get("production_types") or []
        load_entry = next((e for e in types if e.get("name") == "Load"), None)
        if load_entry:
            hours, hvals = _aggregate_to_hourly(us, load_entry.get("data") or [])
            df_load = pd.DataFrame({
                "country_iso2": country_iso2,
                "ts_utc": pd.to_datetime(hours, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "load_mw": hvals,
            }).drop_duplicates(subset=["country_iso2", "ts_utc"])
            by_country_load.setdefault(country_iso2, []).append(df_load)
        gen_rows: list[pd.DataFrame] = []
        for entry in types:
            name = entry.get("name", "unknown")
            if name in PSEUDO_TYPES:
                continue
            hours, hvals = _aggregate_to_hourly(us, entry.get("data") or [])
            gen_rows.append(pd.DataFrame({
                "country_iso2": country_iso2,
                "production_type_code": name,
                "ts_utc": pd.to_datetime(hours, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "generation_mw": hvals,
            }))
        if gen_rows:
            by_country_gen.setdefault(country_iso2, []).append(pd.concat(gen_rows, ignore_index=True))

    n_load = 0
    n_gen = 0
    for country, dfs in by_country_load.items():
        full = pd.concat(dfs, ignore_index=True).drop_duplicates(subset=["country_iso2", "ts_utc"])
        _write_parquet(full, out_load / country)
        n_load += len(full)
    for country, dfs in by_country_gen.items():
        full = pd.concat(dfs, ignore_index=True).drop_duplicates(
            subset=["country_iso2", "production_type_code", "ts_utc"]
        )
        _write_parquet(full, out_gen / country)
        n_gen += len(full)

    src_manifest = SCENARIO_ROOT / "output" / "datasets" / "generation" / "_manifest.jsonl"
    dst_manifest = SCENARIO_ROOT / "output" / "datasets" / "load" / "_manifest.jsonl"
    dst_manifest.parent.mkdir(parents=True, exist_ok=True)
    if src_manifest.exists():
        existing = set()
        if dst_manifest.exists():
            for line in dst_manifest.read_text().splitlines():
                line = line.strip()
                if not line: continue
                try: r = json.loads(line)
                except: continue
                existing.add((r.get("source_id"), r.get("slice_key")))
        with dst_manifest.open("a") as fh:
            for line in src_manifest.read_text().splitlines():
                line = line.strip()
                if not line: continue
                try: r = json.loads(line)
                except: continue
                if r.get("source_id") != "energycharts_generation":
                    continue
                if r.get("status") != "ok":
                    continue
                key = ("energycharts_load", r.get("slice_key"))
                if key in existing:
                    continue
                mirror = dict(r)
                mirror["source_id"] = "energycharts_load"
                mirror["mirrored_from"] = "energycharts_generation"
                fh.write(json.dumps(mirror) + "\n")
                existing.add(key)
    return n_load, n_gen


def rebuild_installed_power() -> int:
    raw_root = SCENARIO_ROOT / "output" / "datasets" / "generation" / "raw" / "installed_power"
    out_root = SCENARIO_ROOT / "output" / "datasets" / "generation" / "tables" / "installed_power"
    out_root.mkdir(parents=True, exist_ok=True)
    if not raw_root.exists():
        return 0
    n = 0
    for raw_file in sorted(raw_root.glob("*.json")):
        iso2 = raw_file.stem.split("__")[0]
        with raw_file.open() as fh:
            p = json.load(fh)
        years = p.get("years") or p.get("time") or []
        rows = []
        for entry in p.get("production_types") or []:
            ptype = entry.get("name", "unknown")
            vals = entry.get("data") or []
            for y, v in zip(years[:len(vals)], vals):
                rows.append({"country_iso2": iso2, "production_type_code": ptype,
                             "year": str(y), "installed_capacity_gw": v})
        if rows:
            df = pd.DataFrame(rows)
            df.to_csv(out_root / f"{iso2}.csv", index=False)
            n += len(df)
    return n


def rebuild_cbpf() -> int:
    candidates = [
        SCENARIO_ROOT / "output" / "datasets" / "cross_border_flow" / "raw" / "cbpf",
        SCENARIO_ROOT / "output" / "datasets" / "cross_border_flow" / "raw" / "energycharts",
    ]
    raw_root = next((p for p in candidates if p.exists()), None)
    if raw_root is None:
        return 0
    out_root = SCENARIO_ROOT / "output" / "datasets" / "cross_border_flow" / "tables" / "energycharts"
    by_country: dict[str, list[pd.DataFrame]] = {}
    for raw_file in sorted(raw_root.glob("*.json")):
        country_iso2, _ = raw_file.stem.split("__", 1)
        with raw_file.open() as fh:
            p = json.load(fh)
        us = p.get("unix_seconds") or []
        if not us:
            continue
        series = p.get("countries") or p.get("series") or p.get("flows") or []
        rows: list[pd.DataFrame] = []
        for entry in series:
            partner = entry.get("name") or entry.get("country") or "unknown"
            partner_iso2 = COUNTRY_NAME_TO_ISO2.get(partner, "XX")
            vals = entry.get("data") or []
            hours, hvals = _aggregate_to_hourly(us, vals)
            rows.append(pd.DataFrame({
                "country_from_iso2": country_iso2,
                "country_to_iso2": partner_iso2,
                "partner_label_raw": partner,
                "ts_utc": pd.to_datetime(hours, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "net_flow_mw": hvals,
            }))
        if rows:
            df = pd.concat(rows, ignore_index=True).drop_duplicates(
                subset=["country_from_iso2", "country_to_iso2", "ts_utc"]
            )
            by_country.setdefault(country_iso2, []).append(df)
    n = 0
    for country, dfs in by_country.items():
        full = pd.concat(dfs, ignore_index=True).drop_duplicates(
            subset=["country_from_iso2", "country_to_iso2", "ts_utc"]
        )
        _write_parquet(full, out_root / country)
        n += len(full)
    return n


def main() -> None:
    print("Rebuilding tables from raw JSON cache...")
    n_prices = rebuild_prices()
    print(f"  prices:         {n_prices:,} rows")
    n_load, n_gen = rebuild_public_power()
    print(f"  load:           {n_load:,} rows")
    print(f"  generation:     {n_gen:,} rows")
    n_cbpf = rebuild_cbpf()
    print(f"  cross_border:   {n_cbpf:,} rows")
    n_ic = rebuild_installed_power()
    print(f"  installed_power: {n_ic:,} rows")


if __name__ == "__main__":
    main()
