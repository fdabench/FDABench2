from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, stream_to_file, record_slice, log_bootstrap,
    already_ok, sha16_file, iter_months, http_client, log_decision,
)

LAYER = "employment_household"
SOURCE_ID = "bls_laus_ny"
BASE = "https://download.bls.gov/pub/time.series/la"

FILES = [
    "la.area",
    "la.series",
    "la.measure",
    "la.area_type",
    "la.data.0.CurrentU18-22",
    "la.data.0.CurrentU23-25",
    "la.data.64.County",
    "la.data.65.Metro",
    "la.data.66.Metro",
]


def _try_fetch(client, name: str, dest: Path) -> bool:
    url = f"{BASE}/{name}"
    try:
        n = stream_to_file(client, url, dest)
        log_decision("bootstrap", SOURCE_ID, "fetched", f"{name}: {n} bytes")
        return True
    except Exception as exc:
        log_decision("bootstrap", SOURCE_ID, "fetch_fail", f"{name}: {exc}")
        return False


def bootstrap() -> dict:
    raw_root = raw_dir(LAYER, "bls_laus")
    tables = tables_dir(LAYER, "bls_laus")

    fetched: list[str] = []
    with http_client(headers={"Accept": "text/plain,*/*"}) as client:
        for fname in FILES:
            dest = raw_root / fname
            if dest.exists() and dest.stat().st_size > 1000:
                fetched.append(fname)
                continue
            if _try_fetch(client, fname, dest):
                fetched.append(fname)

    area_path = raw_root / "la.area"
    if not area_path.exists():
        log_bootstrap(SOURCE_ID, "fail", reason="no_area_file")
        return {"kind": "module", "error": "no_area_file"}
    area = pd.read_csv(area_path, sep="\t", dtype=str)
    area.columns = [c.strip() for c in area.columns]
    ny_area = area[
        area["area_text"].fillna("").str.contains("New York", case=False, na=False)
        | area["area_code"].fillna("").str.startswith("ST36")
        | area["area_code"].fillna("").str.startswith("CN36")
        | area["area_code"].fillna("").str.startswith("CS36")
        | area["area_code"].fillna("").str.contains(r"\b36\d{3}", regex=True)
    ].copy()

    ny_area_codes = set(ny_area["area_code"].dropna().astype(str))
    ny_area.to_csv(tables / "dim_geography_ny.csv", index=False)

    rows_all = []
    for f in raw_root.glob("la.data.*"):
        if f.name in ("la.data.0.CurrentU18-22", "la.data.0.CurrentU23-25",
                      "la.data.64.County", "la.data.65.Metro",
                      "la.data.66.Metro"):
            try:
                df = pd.read_csv(f, sep="\t", dtype=str, on_bad_lines="skip")
                df.columns = [c.strip() for c in df.columns]
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "read_fail",
                             f"{f.name}: {exc}")
                continue
            df = df[df["series_id"].notna()].copy()
            df = df[df["series_id"].str.contains(r"36\d{3}|ST36|CN36",
                                                  regex=True, na=False)]
            if not df.empty:
                df["src_file"] = f.name
                rows_all.append(df)

    if not rows_all:
        log_bootstrap(SOURCE_ID, "no_data_rows")
        return {"kind": "module", "rows": 0, "warning": "no_data"}

    fact = pd.concat(rows_all, ignore_index=True)
    fact["report_year"] = fact["year"]
    fact["report_month"] = fact.apply(
        lambda r: (f"{r['year']}-{int(r['period'][1:]):02d}"
                   if str(r.get("period", "")).startswith("M")
                   and r["period"] != "M13" else None),
        axis=1,
    )
    fact = fact[fact["report_month"].notna()].copy()
    fact = fact[(fact["report_month"] >= "2018-01")
                & (fact["report_month"] <= "2026-03")]
    fact_path = tables / "fact_laus_monthly_ny.parquet"
    fact.to_parquet(fact_path, index=False)

    expected = list(iter_months("2018-01", "2026-02"))
    have = set(fact["report_month"].dropna().astype(str).tolist())
    n_ok = n_missing = 0
    for m in expected:
        if already_ok(LAYER, SOURCE_ID, m):
            continue
        if m in have:
            record_slice(LAYER, SOURCE_ID, m, "ok",
                         rows=int((fact["report_month"] == m).sum()))
            n_ok += 1
        else:
            record_slice(LAYER, SOURCE_ID, m, "missing")
            n_missing += 1

    log_bootstrap(SOURCE_ID, "ok",
                  rows=int(len(fact)), file_sha=sha16_file(fact_path),
                  files_fetched=len(fetched),
                  ok_months=n_ok, missing_months=n_missing,
                  ny_area_count=len(ny_area_codes))
    return {"kind": "module", "rows": int(len(fact)),
            "ok_months": n_ok, "ny_area_count": len(ny_area_codes)}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
