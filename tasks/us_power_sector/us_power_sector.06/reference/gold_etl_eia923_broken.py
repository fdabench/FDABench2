"""Reference implementation for the EIA-923 annual page-one loader."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import argparse
import json
import re
from pathlib import Path

import openpyxl

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
DEFAULT_ROOT = f"{_DATA_ROOT}/us_power_sector"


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
    headers = []
    seen = {}
    for value in raw_header:
        base = clean_header(value)
        if base in seen:
            seen[base] += 1
            headers.append(f"{base}__{seen[base]}")
        else:
            seen[base] = 0
            headers.append(base)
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
    fuel_cols = [c for c in ("MER Fuel Type Code", "AER Fuel Type Code") if c in headers]
    if len(fuel_cols) != 1:
        raise ValueError(f"expected exactly one canonical fuel alias, found {fuel_cols}")
    fuel_col = fuel_cols[0]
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


from functools import lru_cache
from collections import Counter

@lru_cache(maxsize=16)
def year_summary(root, year):
    loaded = normalize_year(root, year)
    rows = loaded['rows']
    return {
        'rows': len(rows), 'fuel_codes': dict(Counter(r['energy_source_code'] for r in rows)),
        'headers': loaded['headers'], 'fuel_col': loaded['fuel_col'],
        'dot_count': sum(r['net_generation_mwh'] == '.' for r in rows),
        'columns': sorted(rows[0]) if rows else [],
    }


def evaluate(mode="years_supported", root=DEFAULT_ROOT, years=None, code=None):
    years = list(range(2018, 2026)) if years is None else [int(y) for y in years]
    loaded = {str(year): year_summary(root, year) for year in years}
    if mode == 'years_supported': return len(loaded)
    if mode == 'row_count': return {y:x['rows'] for y,x in loaded.items()}
    if mode == 'fuel_code_counts': return {y:x['fuel_codes'] for y,x in loaded.items()}
    if mode == 'fuel_code_count': return sum(x['fuel_codes'].get(code,0) for x in loaded.values())
    if mode == 'header_columns': return {y:x['headers'] for y,x in loaded.items()}
    if mode == 'header_count': return {y:len(x['headers']) for y,x in loaded.items()}
    if mode == 'reserved_count': return {y:sum(h.startswith('Reserved') for h in x['headers']) for y,x in loaded.items()}
    if mode == 'dot_count': return {y:x['dot_count'] for y,x in loaded.items()}
    if mode == 'normalized_columns': return next(iter(loaded.values()))['columns']
    if mode == 'fuel_alias': return {y:x['fuel_col'] for y,x in loaded.items()}
    raise ValueError(f'unknown mode: {mode}')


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
