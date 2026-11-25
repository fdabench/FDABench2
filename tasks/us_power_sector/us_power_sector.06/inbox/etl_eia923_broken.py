"""Broken EIA-923 page-one loader supplied for repair.

The public interface is intentionally small: ``evaluate(mode, root, years)``
returns a scalar or summary, and the command line prints that value as JSON.
The implementation has two defects: it rejects duplicate headers and falls
back to the reported fuel code when the old AER alias is absent.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import openpyxl

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
DEFAULT_ROOT = "/data/DataScenarios/us_power_sector"


def clean_header(value):
    return re.sub(r"\s+", " ", "" if value is None else str(value)).strip()


def page1_path(root, year):
    files = sorted((Path(root) / "output/datasets/generation/raw/eia923_monthly" / str(year)).glob("*.xlsx"))
    if not files:
        raise FileNotFoundError(f"no annual workbook for {year}")
    return files[0]


def read_page1(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = next((s for s in wb.sheetnames if "Page 1 Generation and Fuel Data" in s), None)
    if sheet is None:
        raise ValueError("page-one generation sheet not found")
    ws = wb[sheet]
    rows = ws.iter_rows(values_only=True)
    header_row = None
    buffered = []
    for i, row in enumerate(rows):
        buffered.append(row)
        if any(clean_header(v).lower() == "plant id" for v in row if v is not None):
            header_row = i
            break
    if header_row is None:
        raise ValueError("Plant Id header not found")
    raw_header = buffered[-1]
    headers = [clean_header(v) for v in raw_header]
    if len(headers) != len(set(headers)):
        raise ValueError("duplicate page-one header")
    records = []
    for row in rows:
        vals = list(row) + [None] * (len(headers) - len(row))
        vals = vals[: len(headers)]
        if all(v is None or clean_header(v) == "" for v in vals):
            continue
        records.append(dict(zip(headers, vals)))
    return headers, records


def normalize_year(root, year):
    headers, source_rows = read_page1(page1_path(root, year))
    # Broken: this alias is not present from 2022 onward, so the fallback
    # silently substitutes the non-equivalent reported code.
    fuel_col = "AER Fuel Type Code" if "AER Fuel Type Code" in headers else "Reported Fuel Type Code"
    out = []
    for source in source_rows:
        for month_num, month in enumerate(MONTHS, 1):
            def value(prefix):
                return source.get(f"{prefix} {month}", "")
            out.append({
                "plant_id_eia": "" if source.get("Plant Id") is None else str(source.get("Plant Id")),
                "prime_mover_code": "" if source.get("Reported Prime Mover") is None else str(source.get("Reported Prime Mover")),
                "energy_source_code": "" if source.get(fuel_col) is None else str(source.get(fuel_col)),
                "physical_unit_label": "" if source.get("Physical Unit Label") is None else str(source.get("Physical Unit Label")),
                "net_generation_mwh": "" if value("Netgen") is None else str(value("Netgen")),
                "elec_fuel_consumption_mmbtu": "" if value("Elec_MMBtu") is None else str(value("Elec_MMBtu")),
                "fuel_consumed_units": "" if value("Quantity") is None else str(value("Quantity")),
                "fuel_mmbtu_per_unit": "" if value("MMBtuPer_Unit") is None else str(value("MMBtuPer_Unit")),
                "total_fuel_consumption_mmbtu": "" if value("Tot_MMBtu") is None else str(value("Tot_MMBtu")),
                "fuel_consumed_for_electricity_units": "" if value("Elec_Quantity") is None else str(value("Elec_Quantity")),
                "report_year": year,
                "report_month": month_num,
            })
    return {"year": year, "rows": out, "headers": headers, "fuel_col": fuel_col}


def evaluate(mode="years_supported", root=DEFAULT_ROOT, years=None, code=None):
    years = list(range(2018, 2026)) if years is None else [int(y) for y in years]
    loaded = [normalize_year(root, year) for year in years]
    if mode == "years_supported":
        return len(loaded)
    if mode == "row_count":
        return {str(x["year"]): len(x["rows"]) for x in loaded}
    if mode == "fuel_code_counts":
        result = {}
        for x in loaded:
            counts = {}
            for row in x["rows"]:
                code = row["energy_source_code"]
                counts[code] = counts.get(code, 0) + 1
            result[str(x["year"])] = counts
        return result
    if mode == "fuel_code_count":
        return sum(row["energy_source_code"] == str(code) for row in loaded[0]["rows"])
    if mode == "header_columns":
        return {str(x["year"]): x["headers"] for x in loaded}
    if mode == "header_count":
        return {str(x["year"]): len(x["headers"]) for x in loaded}
    if mode == "reserved_count":
        return {str(x["year"]): sum(h.startswith("Reserved") for h in x["headers"]) for x in loaded}
    if mode == "dot_count":
        return {str(x["year"]): sum(r["net_generation_mwh"] == "." for r in x["rows"]) for x in loaded}
    if mode == "normalized_columns":
        return sorted(loaded[0]["rows"][0])
    raise ValueError(f"unknown mode: {mode}")


def metric(con, **kwargs):
    """Benchmark runner entry point; the workbook parser remains evaluate()."""
    return evaluate(**kwargs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="years_supported")
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--years", default="2018,2019,2020,2021,2022,2023,2024,2025")
    ap.add_argument("--code")
    args = ap.parse_args()
    years = [int(x) for x in args.years.split(",") if x]
    print(json.dumps(evaluate(args.mode, args.root, years, args.code), sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
