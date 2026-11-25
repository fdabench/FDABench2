from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, fetch_with_retry, record_slice, log_bootstrap,
    already_ok, sha16_file, iter_months, http_client, log_decision,
)

LAYER = "macro_context"
SOURCE_ID = "fred_ny_macro"
URL_TPL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"

SERIES = [
    ("NYUR", "NY Unemployment Rate"),
    ("NYNA", "NY Total Nonfarm Employment"),
    ("LBSSA36", "NY Labor Force (SA)"),
    ("LASST360000000000003", "NY Unemployment Rate (LAUS)"),
    ("NYPOP", "NY Resident Population"),
    ("MEHOINUSNYA646N", "NY Median Household Income"),
    ("NYSTHPI", "NY All-Transactions HPI"),
    ("NEWY636URN", "New York-Newark-Jersey City MSA Unemployment Rate"),
    ("NEWY636NAN", "New York-Newark-Jersey City MSA Nonfarm"),
    ("BUFF036URN", "Buffalo-Niagara MSA UR"),
    ("ROCH036URN", "Rochester MSA UR"),
    ("SYRA036URN", "Syracuse MSA UR"),
    ("ALBA036URN", "Albany-Schenectady-Troy MSA UR"),
    ("UNRATE", "US Unemployment Rate"),
    ("PAYEMS", "US Total Nonfarm"),
    ("ICSA", "US Initial Claims (SA)"),
    ("CCSA", "US Continued Claims (SA)"),
    ("JTSJOL", "US Job Openings (JOLTS)"),
    ("CIVPART", "US Labor Force Participation Rate"),
    ("CES0500000003", "US Avg Hourly Earnings (Total Private)"),
    ("CPIAUCSL", "US CPI All Urban (SA)"),
    ("DFF", "Effective Federal Funds Rate"),
    ("DGS10", "10-Year Treasury Yield"),
]


def bootstrap() -> dict:
    raw_root = raw_dir(LAYER, "fred")
    tables = tables_dir(LAYER, "fred")
    out_frames = []
    fetched = []
    failed = []

    with http_client() as client:
        for sid, title in SERIES:
            dest = raw_root / f"{sid}.csv"
            if not dest.exists() or dest.stat().st_size < 100:
                resp = fetch_with_retry(client, "GET", URL_TPL.format(sid=sid))
                if resp.status_code != 200 or len(resp.content) < 100:
                    failed.append(sid)
                    log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                                 f"{sid}: {resp.status_code}")
                    continue
                dest.write_bytes(resp.content)
                fetched.append(sid)
            try:
                df = pd.read_csv(dest, dtype=str)
                df.columns = [c.strip() for c in df.columns]
                date_col = df.columns[0]
                value_col = df.columns[1]
                df = df.rename(columns={date_col: "observation_date",
                                        value_col: "value"})
                df["series_id"] = sid
                df["title"] = title
                out_frames.append(df[["series_id", "title",
                                      "observation_date", "value"]])
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "parse_fail",
                             f"{sid}: {exc}")

    if not out_frames:
        log_bootstrap(SOURCE_ID, "fail", reason="no_series_loaded")
        return {"kind": "module", "rows": 0,
                "failed_series": failed}

    fact = pd.concat(out_frames, ignore_index=True)
    fact["observation_date"] = pd.to_datetime(fact["observation_date"],
                                               errors="coerce")
    fact = fact[(fact["observation_date"] >= "2018-01-01")
                & (fact["observation_date"] <= "2026-04-30")]
    fact["observation_date"] = fact["observation_date"].dt.strftime("%Y-%m-%d")
    fact_path = tables / "fact_fred_observation_ny.parquet"
    fact.to_parquet(fact_path, index=False)

    dim = pd.DataFrame([{"series_id": s, "title": t} for s, t in SERIES])
    dim.to_parquet(tables / "dim_fred_series.parquet", index=False)

    expected = list(iter_months("2018-01", "2026-03"))
    fetched_set = set(fetched + [Path(p).stem for p in raw_root.glob("*.csv")])
    for sid, _ in SERIES:
        slice_key = sid
        if already_ok(LAYER, SOURCE_ID, slice_key):
            continue
        if sid in fetched_set or (raw_root / f"{sid}.csv").exists():
            record_slice(LAYER, SOURCE_ID, slice_key, "ok")
        else:
            record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                         reason="series_not_available")

    log_bootstrap(SOURCE_ID, "ok",
                  rows=int(len(fact)), file_sha=sha16_file(fact_path),
                  series_ok=len(SERIES) - len(failed),
                  series_failed=len(failed))
    return {"kind": "module", "rows": int(len(fact)),
            "series_ok": len(SERIES) - len(failed),
            "series_failed": failed}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
