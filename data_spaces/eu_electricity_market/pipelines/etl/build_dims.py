from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import json

from _collect import COUNTRIES, SCENARIO_ROOT

REF_DIR = SCENARIO_ROOT / "output" / "datasets" / "_reference"
REF_DIR.mkdir(parents=True, exist_ok=True)


COUNTRY_NAMES = {
    "DE": ("DEU", "Germany",       True,  "EUR"),
    "FR": ("FRA", "France",        True,  "EUR"),
    "NL": ("NLD", "Netherlands",   True,  "EUR"),
    "BE": ("BEL", "Belgium",       True,  "EUR"),
    "IT": ("ITA", "Italy",         True,  "EUR"),
    "ES": ("ESP", "Spain",         True,  "EUR"),
    "PL": ("POL", "Poland",        True,  "PLN"),
    "AT": ("AUT", "Austria",       True,  "EUR"),
    "NO": ("NOR", "Norway",        False, "NOK"),
    "SE": ("SWE", "Sweden",        True,  "SEK"),
    "LU": ("LUX", "Luxembourg",    True,  "EUR"),
}

ZONE_DETAIL = {
    "DE-LU":   ("10Y1001A1001A82H", "DE", "Germany–Luxembourg"),
    "FR":      ("10YFR-RTE------C", "FR", "France"),
    "NL":      ("10YNL----------L", "NL", "Netherlands"),
    "BE":      ("10YBE----------2", "BE", "Belgium"),
    "IT-NORD": ("10Y1001A1001A73I", "IT", "Italy North"),
    "ES":      ("10YES-REE------0", "ES", "Spain"),
    "PL":      ("10YPL-AREA-----S", "PL", "Poland"),
    "AT":      ("10YAT-APG------L", "AT", "Austria"),
    "NO2":     ("10YNO-2--------T", "NO", "Norway South-West"),
    "SE3":     ("10Y1001A1001A46L", "SE", "Sweden Central"),
}

REGULATORS = [
    ("ENTSOE",       "European Network of Transmission System Operators for Electricity", None, "EU"),
    ("ACER",         "Agency for the Cooperation of Energy Regulators",                   None, "EU"),
    ("EU_COMMISSION","European Commission",                                                None, "EU"),
    ("CRE",          "Commission de régulation de l'énergie",                              "FR", "national"),
    ("BNETZA",       "Bundesnetzagentur",                                                  "DE", "national"),
    ("OFGEM",        "Office of Gas and Electricity Markets",                              "GB", "national"),
    ("CNMC",         "Comisión Nacional de los Mercados y la Competencia",                 "ES", "national"),
]

FUEL_CLASS = {
    "Nuclear": "nuclear",
    "Hydro Run-of-River": "hydro",
    "Hydro water reservoir": "hydro",
    "Hydro pumped storage": "storage",
    "Hydro pumped storage consumption": "storage",
    "Wind onshore": "wind",
    "Wind offshore": "wind",
    "Solar": "solar",
    "Biomass": "biomass",
    "Geothermal": "other",
    "Fossil hard coal": "fossil",
    "Fossil brown coal / lignite": "fossil",
    "Fossil gas": "fossil",
    "Fossil oil": "fossil",
    "Fossil oil shale": "fossil",
    "Fossil peat": "fossil",
    "Waste": "fossil",
    "Cross border electricity trading": "trade",
    "Renewable share of load": "other",
    "Load": "load",
    "Battery Storage (Power)": "storage",
    "Battery Storage (Capacity)": "storage",
    "Others": "other",
}


def _build_dim_country() -> pd.DataFrame:
    rows = []
    iso2_set: set[str] = set()
    for c in COUNTRIES:
        iso2 = c["iso2"]
        iso2_set.add(iso2)
        iso3, name, eu, currency = COUNTRY_NAMES[iso2]
        rows.append({
            "country_iso2": iso2,
            "country_iso3": iso3,
            "country_name_en": name,
            "eu_member": eu,
            "currency": currency,
        })
    if "LU" not in iso2_set:
        iso3, name, eu, currency = COUNTRY_NAMES["LU"]
        rows.append({"country_iso2": "LU", "country_iso3": iso3,
                     "country_name_en": name, "eu_member": eu, "currency": currency})
        iso2_set.add("LU")
    cbpf_root = SCENARIO_ROOT / "output" / "datasets" / "cross_border_flow" / "tables" / "energycharts"
    if cbpf_root.exists():
        for path in cbpf_root.rglob("*.parquet"):
            try:
                t = pq.read_table(path, columns=["country_to_iso2"])
                for v in t.column("country_to_iso2").to_pylist():
                    if v and len(v) == 2 and v not in iso2_set:
                        rows.append({
                            "country_iso2": v,
                            "country_iso3": "",
                            "country_name_en": v,
                            "eu_member": False,
                            "currency": "",
                        })
                        iso2_set.add(v)
            except Exception:
                continue
    df = pd.DataFrame(rows)
    df.to_csv(REF_DIR / "dim_country.csv", index=False)
    return df


def _build_dim_bidding_zone() -> pd.DataFrame:
    rows = []
    for c in COUNTRIES:
        zone = c["zone_label"]
        eic, country_primary, name = ZONE_DETAIL[zone]
        rows.append({
            "bidding_zone_id": zone,
            "eic_zone_code": eic,
            "country_iso2_primary": country_primary,
            "zone_name_en": name,
            "opened_date": "",
            "closed_date": "",
        })
    df = pd.DataFrame(rows)
    df.to_csv(REF_DIR / "dim_bidding_zone.csv", index=False)
    return df


def _build_bridge_zone_country() -> pd.DataFrame:
    rows = [
        {"bidding_zone_id": "DE-LU", "country_iso2": "DE", "share_pct": 97.0},
        {"bidding_zone_id": "DE-LU", "country_iso2": "LU", "share_pct": 3.0},
    ]
    for c in COUNTRIES:
        if c["zone_label"] == "DE-LU":
            continue
        rows.append({"bidding_zone_id": c["zone_label"], "country_iso2": c["iso2"], "share_pct": 100.0})
    df = pd.DataFrame(rows)
    df.to_csv(REF_DIR / "bridge_zone_country.csv", index=False)
    return df


def _build_dim_weather_station() -> pd.DataFrame:
    rows = []
    for c in COUNTRIES:
        cap_name, lat, lon = c["capital"]
        rows.append({
            "weather_station_id": f"{c['iso2']}-CAP",
            "country_iso2": c["iso2"],
            "station_name": cap_name,
            "latitude_req": lat,
            "longitude_req": lon,
            "latitude_resp": None,
            "longitude_resp": None,
            "elevation_m": None,
        })
    df = pd.DataFrame(rows)
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / "weather" / "raw" / "openmeteo"
    if raw_dir.exists():
        for raw_file in raw_dir.glob("*.json"):
            with raw_file.open() as fh:
                p = json.load(fh)
            station_id = raw_file.stem.split("__")[0]
            mask = df["weather_station_id"] == station_id
            df.loc[mask, "latitude_resp"] = p.get("latitude")
            df.loc[mask, "longitude_resp"] = p.get("longitude")
            df.loc[mask, "elevation_m"] = p.get("elevation")
    df.to_csv(REF_DIR / "dim_weather_station.csv", index=False)
    return df


def _build_dim_regulator() -> pd.DataFrame:
    rows = []
    for rid, name, country, scope in REGULATORS:
        rows.append({
            "regulator_id": rid,
            "regulator_name": name,
            "country_iso2": country,
            "scope": scope,
        })
    df = pd.DataFrame(rows)
    df.to_csv(REF_DIR / "dim_regulator.csv", index=False)
    return df


def _build_dim_time_hour() -> pd.DataFrame:
    start = datetime(2023, 4, 1, tzinfo=timezone.utc)
    end = datetime(2026, 4, 1, tzinfo=timezone.utc)
    hours = []
    cur = start
    while cur < end:
        hours.append(cur)
        cur += timedelta(hours=1)
    df = pd.DataFrame({"ts_utc": [h.strftime("%Y-%m-%dT%H:%M:%SZ") for h in hours]})
    ts = pd.to_datetime(df["ts_utc"], utc=True)
    df["year"] = ts.dt.year
    df["quarter"] = ts.dt.quarter
    df["month"] = ts.dt.month
    df["day"] = ts.dt.day
    df["hour_of_day"] = ts.dt.hour
    df["day_of_week"] = ts.dt.dayofweek
    df["iso_week"] = ts.dt.isocalendar().week.astype(int)
    df["is_weekend"] = (ts.dt.dayofweek >= 5).astype(int)
    df.to_parquet(REF_DIR / "dim_time_hour.parquet", index=False, compression="zstd")
    df.head(8784).to_csv(REF_DIR / "dim_time_hour_first_year_sample.csv", index=False)
    return df


def _scan_observed_production_types() -> pd.DataFrame:
    candidates = [
        SCENARIO_ROOT / "output" / "datasets" / "generation" / "tables" / "energycharts",
        SCENARIO_ROOT / "output" / "datasets" / "generation" / "tables" / "generation",
    ]
    base = next((p for p in candidates if p.exists()), candidates[0])
    rows: list[dict] = []
    if not base.exists():
        raw_root = SCENARIO_ROOT / "output" / "datasets" / "generation" / "raw" / "energycharts"
        if raw_root.exists():
            seen: dict[str, str] = {}
            for raw_file in sorted(raw_root.glob("*.json")):
                geo, month = raw_file.stem.split("__")
                with raw_file.open() as fh:
                    p = json.load(fh)
                for entry in (p.get("production_types") or []):
                    name = entry.get("name", "unknown")
                    if name not in seen:
                        seen[name] = month
            rows = [{"production_type_code": k, "first_seen_year": v[:4]} for k, v in sorted(seen.items())]
    else:
        types: dict[str, int] = {}
        for path in base.rglob("*.parquet"):
            try:
                t = pq.read_table(path, columns=["production_type_code", "ts_utc"])
                df = t.to_pandas()
                df["year"] = df["ts_utc"].str.slice(0, 4).astype(int)
                for k, g in df.groupby("production_type_code"):
                    y = g["year"].min()
                    if k not in types or types[k] > y:
                        types[k] = y
            except Exception:
                continue
        rows = [{"production_type_code": k, "first_seen_year": str(v)} for k, v in sorted(types.items())]

    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(columns=["production_type_code", "first_seen_year"])

    ic_root = SCENARIO_ROOT / "output" / "datasets" / "generation" / "tables" / "installed_power"
    if ic_root.exists():
        seen_ic: set[str] = set()
        for p in ic_root.glob("*.csv"):
            try:
                df_ic = pd.read_csv(p, dtype=str, keep_default_na=False)
                for v in df_ic["production_type_code"].unique():
                    if v:
                        seen_ic.add(v)
            except Exception:
                continue
        existing_codes = set(df["production_type_code"].tolist()) if not df.empty else set()
        extra_rows = []
        for code in sorted(seen_ic - existing_codes):
            extra_rows.append({"production_type_code": code, "first_seen_year": ""})
        if extra_rows:
            df = pd.concat([df, pd.DataFrame(extra_rows)], ignore_index=True)

    df["production_type_label_en"] = df["production_type_code"]
    df["fuel_class"] = df["production_type_code"].map(FUEL_CLASS).fillna("other")
    df["renewable_flag"] = df["fuel_class"].isin(["wind", "solar", "hydro", "biomass", "geothermal"]).astype(int)
    df = df[["production_type_code", "production_type_label_en", "fuel_class", "renewable_flag", "first_seen_year"]]
    df.to_csv(REF_DIR / "dim_production_type.csv", index=False)
    return df


def _build_dim_interconnector() -> pd.DataFrame:
    base = SCENARIO_ROOT / "output" / "datasets" / "cross_border_flow" / "tables" / "energycharts"
    pairs: set[tuple[str, str]] = set()
    if base.exists():
        for path in base.rglob("*.parquet"):
            try:
                t = pq.read_table(path, columns=["country_from_iso2", "country_to_iso2"])
                df = t.to_pandas()
                for _, row in df.drop_duplicates().iterrows():
                    a, b = sorted([row["country_from_iso2"], row["country_to_iso2"]])
                    if a and b and a != b:
                        pairs.add((a, b))
            except Exception:
                continue
    rows = []
    in_scope = {c["iso2"] for c in COUNTRIES}
    for a, b in sorted(pairs):
        rows.append({
            "interconnector_id": f"{a}-{b}",
            "country_a_iso2": a,
            "country_b_iso2": b,
            "in_scope": int(a in in_scope and b in in_scope),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(columns=["interconnector_id", "country_a_iso2", "country_b_iso2", "in_scope"])
    df.to_csv(REF_DIR / "dim_interconnector.csv", index=False)
    return df


def _build_dim_document() -> pd.DataFrame:
    manifest = SCENARIO_ROOT / "output" / "datasets" / "regulation" / "_manifest.jsonl"
    rows = []
    if manifest.exists():
        for line in manifest.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("status") != "ok":
                continue
            url = r.get("url", "")
            sid = r.get("source_id", "")
            ctype = r.get("content_type", "")
            rows.append({
                "document_id": r.get("slice_key"),
                "source_id": sid,
                "canonical_url": url,
                "retrieved_at": r.get("retrieved_at"),
                "sha256_16": r.get("sha16"),
                "mime_type": ctype,
                "layer": "regulation",
                "regulator_id": _regulator_for_source(sid),
                "effective_date": "",
                "amendment_of_document_id": "",
            })
    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(columns=[
            "document_id", "source_id", "canonical_url", "retrieved_at",
            "sha256_16", "mime_type", "layer", "regulator_id",
            "effective_date", "amendment_of_document_id",
        ])
    df.to_csv(REF_DIR / "dim_document.csv", index=False)
    return df


def _regulator_for_source(source_id: str) -> str | None:
    if source_id == "eu_regulation_543_2013":
        return "EU_COMMISSION"
    if source_id == "acer_market_monitoring":
        return "ACER"
    return None


def main() -> None:
    print("Building dimension tables...")
    print("  dim_country               ", _build_dim_country().shape)
    print("  dim_bidding_zone          ", _build_dim_bidding_zone().shape)
    print("  bridge_zone_country       ", _build_bridge_zone_country().shape)
    print("  dim_weather_station       ", _build_dim_weather_station().shape)
    print("  dim_regulator             ", _build_dim_regulator().shape)
    print("  dim_time_hour             ", _build_dim_time_hour().shape)
    print("  dim_production_type       ", _scan_observed_production_types().shape)
    print("  dim_interconnector        ", _build_dim_interconnector().shape)
    print("  dim_document              ", _build_dim_document().shape)


if __name__ == "__main__":
    main()
