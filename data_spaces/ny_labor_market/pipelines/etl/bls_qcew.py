from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, stream_to_file, record_slice, log_bootstrap,
    already_ok, sha16_file, iter_quarters, http_client, log_decision,
)

LAYER = "wages"
SOURCE_ID = "bls_qcew_ny"
URL_TPL = "https://data.bls.gov/cew/data/files/{year}/csv/{year}_qtrly_singlefile.zip"

NY_AREA_PREFIXES = ("36",)
NY_AREA_AGGREGATES = {"US000", "S36"}


def _fetch_year(client, year: int, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 5_000_000:
        return True
    try:
        n = stream_to_file(client, URL_TPL.format(year=year), dest)
        log_decision("bootstrap", SOURCE_ID, "fetched",
                     f"{year}: {n} bytes")
        return True
    except Exception as exc:
        log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                     f"{year}: {exc}")
        return False


def _extract_ny_rows(zip_path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if n.endswith(".csv")]
        if not names:
            return pd.DataFrame()
        with zf.open(names[0]) as fh:
            chunks = []
            for chunk in pd.read_csv(fh, dtype=str, chunksize=200_000):
                ny_chunk = chunk[
                    chunk["area_fips"].astype(str).str.startswith(NY_AREA_PREFIXES)
                    | chunk["area_fips"].isin(NY_AREA_AGGREGATES)
                ]
                if not ny_chunk.empty:
                    chunks.append(ny_chunk)
    return pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()


def bootstrap() -> dict:
    raw_root = raw_dir(LAYER, "bls_qcew")
    tables = tables_dir(LAYER, "bls_qcew")

    years = list(range(2018, 2026))
    fetched = {}
    with http_client() as client:
        for y in years:
            dest = raw_root / f"{y}_qtrly_singlefile.zip"
            ok = _fetch_year(client, y, dest)
            fetched[y] = ok

    fact_paths: list[Path] = []
    rows_total = 0
    for y in years:
        zp = raw_root / f"{y}_qtrly_singlefile.zip"
        if not zp.exists():
            continue
        try:
            ny = _extract_ny_rows(zp)
        except Exception as exc:
            log_decision("bootstrap", SOURCE_ID, "extract_fail",
                         f"{y}: {exc}")
            continue
        if ny.empty:
            continue
        out = tables / f"year={y}" / "fact_qcew_quarterly_ny.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        ny.to_parquet(out, index=False)
        fact_paths.append(out)
        rows_total += len(ny)

    expected = list(iter_quarters("2018-Q1", "2025-Q3"))
    n_ok = n_missing = 0
    for y, q in expected:
        slice_key = f"{y}-Q{q}"
        if already_ok(LAYER, SOURCE_ID, slice_key):
            continue
        zp = raw_root / f"{y}_qtrly_singlefile.zip"
        if zp.exists() and fetched.get(y):
            record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                         year=y, qtr=q, file_sha=sha16_file(zp))
            n_ok += 1
        else:
            record_slice(LAYER, SOURCE_ID, slice_key, "missing",
                         reason="year_zip_unavailable")
            n_missing += 1

    log_bootstrap(SOURCE_ID, "ok",
                  rows=rows_total, ok_quarters=n_ok,
                  missing_quarters=n_missing,
                  years_fetched=sorted([y for y, ok in fetched.items() if ok]))
    return {"kind": "module", "rows": rows_total,
            "ok_quarters": n_ok, "missing_quarters": n_missing}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
