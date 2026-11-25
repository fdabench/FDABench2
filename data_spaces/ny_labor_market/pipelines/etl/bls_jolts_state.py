from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, stream_to_file, record_slice, log_bootstrap,
    already_ok, sha16_file, iter_months, http_client, log_decision,
)

LAYER = "job_openings"
SOURCE_ID = "bls_jolts_state_ny"
BASE = "https://download.bls.gov/pub/time.series/jt"

FILES = ["jt.series", "jt.area", "jt.industry", "jt.dataelement",
         "jt.ratelevel", "jt.seasonal", "jt.data.1.AllItems",
         "jt.data.2.JobOpenings", "jt.data.3.Hires",
         "jt.data.4.TotalSeparations"]


def bootstrap() -> dict:
    raw_root = raw_dir(LAYER, "bls_jolts")
    tables = tables_dir(LAYER, "bls_jolts")

    with http_client() as client:
        for fname in FILES:
            dest = raw_root / fname
            if dest.exists() and dest.stat().st_size > 1000:
                continue
            try:
                stream_to_file(client, f"{BASE}/{fname}", dest)
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                             f"{fname}: {exc}")

    series_path = raw_root / "jt.series"
    if not series_path.exists():
        log_bootstrap(SOURCE_ID, "fail", reason="no_series_file")
        return {"kind": "module", "error": "no_series_file"}
    series = pd.read_csv(series_path, sep="\t", dtype=str, on_bad_lines="skip")
    series.columns = [c.strip() for c in series.columns]
    if "state_code" in series.columns:
        ny_series = series[series["state_code"].fillna("") == "36"].copy()
    else:
        ny_series = series[series["series_id"].fillna("").str.contains("NY|36",
                                                                        regex=True)]

    ny_ids = set(ny_series["series_id"].dropna().astype(str))

    rows_all = []
    for f in raw_root.glob("jt.data.*"):
        try:
            df = pd.read_csv(f, sep="\t", dtype=str, on_bad_lines="skip")
            df.columns = [c.strip() for c in df.columns]
        except Exception:
            continue
        df = df[df["series_id"].isin(ny_ids)]
        if not df.empty:
            df["src_file"] = f.name
            rows_all.append(df)
    if not rows_all:
        log_bootstrap(SOURCE_ID, "no_data_rows")
        return {"kind": "module", "rows": 0, "ny_series": len(ny_ids)}
    fact = pd.concat(rows_all, ignore_index=True)
    fact = fact[fact["period"].fillna("").str.startswith("M")]
    fact = fact[fact["period"] != "M13"]
    fact["report_month"] = fact.apply(
        lambda r: f"{r['year']}-{int(r['period'][1:]):02d}", axis=1)
    fact = fact[(fact["report_month"] >= "2021-01")
                & (fact["report_month"] <= "2026-03")]

    fact_path = tables / "fact_jolts_state_monthly_ny.parquet"
    fact.to_parquet(fact_path, index=False)
    ny_series.to_parquet(tables / "dim_jolts_series_ny.parquet", index=False)

    expected = list(iter_months("2021-01", "2026-02"))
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
    for m in iter_months("2018-01", "2020-12"):
        if not already_ok(LAYER, SOURCE_ID, m):
            record_slice(LAYER, SOURCE_ID, m, "not_in_scope",
                         reason="state_jolts_started_2021")

    log_bootstrap(SOURCE_ID, "ok", rows=int(len(fact)),
                  file_sha=sha16_file(fact_path),
                  ok_months=n_ok, missing_months=n_missing,
                  ny_series=len(ny_ids))
    return {"kind": "module", "rows": int(len(fact)),
            "ok_months": n_ok, "ny_series": len(ny_ids)}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
