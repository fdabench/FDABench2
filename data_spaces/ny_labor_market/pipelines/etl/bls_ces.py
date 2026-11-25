from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, stream_to_file, record_slice, log_bootstrap,
    already_ok, sha16_file, iter_months, http_client, log_decision,
)

LAYER = "employment_payroll"
SOURCE_ID = "bls_ces_ny"
BASE = "https://download.bls.gov/pub/time.series/sm"

FILES = [
    "sm.area",
    "sm.series",
    "sm.supersector",
    "sm.industry",
    "sm.data.33a.NewYork",
    "sm.data.33b.NewYork",
]
DATA_FILES = ("sm.data.33a.NewYork", "sm.data.33b.NewYork")


def bootstrap() -> dict:
    raw_root = raw_dir(LAYER, "bls_ces")
    tables = tables_dir(LAYER, "bls_ces")

    with http_client(headers={"Accept": "text/plain,*/*"}) as client:
        for fname in FILES:
            dest = raw_root / fname
            if dest.exists() and dest.stat().st_size > 1000:
                continue
            try:
                n = stream_to_file(client, f"{BASE}/{fname}", dest)
                log_decision("bootstrap", SOURCE_ID, "fetched",
                             f"{fname}: {n} bytes")
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                             f"{fname}: {exc}")

    frames = []
    for fname in DATA_FILES:
        p = raw_root / fname
        if not p.exists():
            log_decision("bootstrap", SOURCE_ID, "missing_data_file", fname)
            continue
        try:
            d = pd.read_csv(p, sep="\t", dtype=str, on_bad_lines="skip")
            d.columns = [c.strip() for c in d.columns]
            d["src_file"] = fname
            frames.append(d)
        except Exception as exc:
            log_decision("bootstrap", SOURCE_ID, "read_fail", f"{fname}: {exc}")
    if not frames:
        log_bootstrap(SOURCE_ID, "fail", reason="no_data_files")
        return {"kind": "module", "error": "no_data_files"}
    df = pd.concat(frames, ignore_index=True)
    df = df[df["period"].fillna("").str.startswith("M")].copy()
    df = df[df["period"] != "M13"]
    df["report_month"] = df.apply(
        lambda r: f"{r['year']}-{int(r['period'][1:]):02d}", axis=1)
    df = df[(df["report_month"] >= "2018-01")
            & (df["report_month"] <= "2026-03")]

    fact_path = tables / "fact_ces_monthly_ny.parquet"
    df.to_parquet(fact_path, index=False)

    series_path = raw_root / "sm.series"
    if series_path.exists():
        ssr = pd.read_csv(series_path, sep="\t", dtype=str, on_bad_lines="skip")
        ssr.columns = [c.strip() for c in ssr.columns]
        ssr_ny = ssr[ssr["series_id"].isin(df["series_id"].unique())].copy()
        ssr_ny.to_parquet(tables / "dim_ces_series_ny.parquet", index=False)

    expected = list(iter_months("2018-01", "2026-02"))
    have = set(df["report_month"].dropna().astype(str).tolist())
    n_ok = n_missing = 0
    for m in expected:
        if already_ok(LAYER, SOURCE_ID, m):
            continue
        if m in have:
            record_slice(LAYER, SOURCE_ID, m, "ok",
                         rows=int((df["report_month"] == m).sum()))
            n_ok += 1
        else:
            record_slice(LAYER, SOURCE_ID, m, "missing")
            n_missing += 1

    log_bootstrap(SOURCE_ID, "ok",
                  rows=int(len(df)), file_sha=sha16_file(fact_path),
                  ok_months=n_ok, missing_months=n_missing)
    return {"kind": "module", "rows": int(len(df)), "ok_months": n_ok}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
