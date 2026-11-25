from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, stream_to_file, record_slice, log_bootstrap,
    already_ok, sha16_file, iter_months, http_client, log_decision,
)

LAYER = "ui_claims"
SOURCE_ID = "dol_eta_5159_monthly"
URL = "https://oui.doleta.gov/unemploy/csv/ar9050.csv"


def bootstrap() -> dict:
    raw = raw_dir(LAYER, "dol_eta_5159") / "ar9050_full.csv"
    tables = tables_dir(LAYER, "dol_eta_5159")

    if not raw.exists() or raw.stat().st_size < 100_000:
        with http_client() as client:
            n = stream_to_file(client, URL, raw)
        log_decision("bootstrap", SOURCE_ID, "fetched_bulk", f"{n} bytes")

    df = pd.read_csv(raw, dtype=str)
    df.columns = [c.strip().lower() for c in df.columns]
    if "st" not in df.columns:
        log_bootstrap(SOURCE_ID, "schema_unexpected",
                      cols=str(df.columns.tolist())[:200])
        return {"kind": "module", "rows": 0,
                "warning": "unexpected_schema",
                "cols_seen": df.columns.tolist()[:10]}

    ny = df[df["st"].str.upper() == "NY"].copy()
    month_col = next((c for c in ("rptdate", "mo_year", "mo_yr", "month")
                      if c in ny.columns), None)
    if month_col is None:
        log_bootstrap(SOURCE_ID, "no_month_col",
                      cols=str(ny.columns.tolist()))
        return {"kind": "module", "rows": int(len(ny)),
                "warning": "no_month_col"}
    ny["dt"] = pd.to_datetime(ny[month_col], errors="coerce")
    ny = ny[(ny["dt"] >= "2018-01-01") & (ny["dt"] <= "2026-04-30")].copy()
    ny["state_fips"] = "36"
    ny["report_month"] = ny["dt"].dt.strftime("%Y-%m")
    ny = ny.drop(columns=["dt"])

    fact_path = tables / "fact_eta5159_monthly_ny.parquet"
    ny.to_parquet(fact_path, index=False)
    (raw.parent / "ar9050_ny.csv").write_text(ny.to_csv(index=False))

    expected = list(iter_months("2018-01", "2026-02"))
    have = set(ny["report_month"].dropna().astype(str).tolist())
    n_ok = n_missing = 0
    for m in expected:
        if already_ok(LAYER, SOURCE_ID, m):
            continue
        if m in have:
            record_slice(LAYER, SOURCE_ID, m, "ok",
                         rows=int((ny["report_month"] == m).sum()))
            n_ok += 1
        else:
            record_slice(LAYER, SOURCE_ID, m, "missing")
            n_missing += 1

    log_bootstrap(SOURCE_ID, "ok",
                  rows=int(len(ny)), file_sha=sha16_file(fact_path),
                  ok_months=n_ok, missing_months=n_missing)
    return {"kind": "module", "rows": int(len(ny)),
            "ok_months": n_ok, "missing_months": n_missing}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
