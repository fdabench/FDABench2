from __future__ import annotations

import io
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file, stream_to_file,
    CURATED_COMMODITIES_NASS,
)

LAYER = "global_trade"
SOURCE_ID = "fas_psd_monthly"

CURATED_PSD_CODES = {
    "0440000",
    "0813100",
    "2222000",
    "0410000",
    "0422110",
    "0459200",
    "0113000",
    "0114000",
    "0224000",
}

URL_BULK = "https://apps.fas.usda.gov/psdonline/downloads/psd_alldata_csv.zip"


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    snapshot_date = datetime.utcnow().strftime("%Y-%m-%d")
    slice_key = f"snapshot-{snapshot_date}"

    if already_ok(LAYER, SOURCE_ID, slice_key):
        print(f"  {slice_key}: cached")
        log_bootstrap(SOURCE_ID, "ok", note="cached")
        return

    with httpx.Client(headers=headers, follow_redirects=True, timeout=300) as client:
        raw = raw_dir(LAYER, SOURCE_ID) / snapshot_date
        raw.mkdir(parents=True, exist_ok=True)
        zip_path = raw / "psd_alldata_csv.zip"
        try:
            stream_to_file(client, URL_BULK, zip_path)
        except Exception as exc:
            record_slice(LAYER, SOURCE_ID, slice_key, "fail", url=URL_BULK, error=str(exc)[:300])
            log_bootstrap(SOURCE_ID, "fail", error=str(exc)[:200])
            return

        if not zipfile.is_zipfile(zip_path):
            record_slice(LAYER, SOURCE_ID, slice_key, "fail", url=URL_BULK, error="not_a_zip")
            log_bootstrap(SOURCE_ID, "fail", error="not_a_zip")
            return

        with zipfile.ZipFile(zip_path) as zf:
            csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not csv_names:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail", error="no_csv_in_zip")
                log_bootstrap(SOURCE_ID, "fail", error="no_csv_in_zip")
                return
            with zf.open(csv_names[0]) as fh:
                df = pd.read_csv(fh, dtype=str, keep_default_na=False, low_memory=False)

        code_col = None
        for c in df.columns:
            if c.lower().replace("_", "").replace(" ", "") in ("commoditycode", "commodity_code", "commodity"):
                code_col = c
                break
        if code_col is None:
            record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=f"no_commodity_col cols={list(df.columns)[:15]}")
            log_bootstrap(SOURCE_ID, "fail")
            return

        keep = df[df[code_col].astype(str).str.zfill(7).isin(CURATED_PSD_CODES)].copy()
        keep["snapshot_date"] = snapshot_date

        out = tables_dir(LAYER, SOURCE_ID) / "fact_psd_monthly" / f"snapshot={snapshot_date}"
        out.mkdir(parents=True, exist_ok=True)
        keep.to_parquet(out / "part-0.parquet", compression="zstd", index=False)

        record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                     url=URL_BULK, bytes=zip_path.stat().st_size,
                     sha16=sha16_file(zip_path),
                     rows_kept=len(keep), rows_total=len(df))
        log_bootstrap(SOURCE_ID, "ok", rows_kept=len(keep), rows_total=len(df))
        print(f"  {slice_key}: OK ({len(keep)} ag rows / {len(df)} total)")


if __name__ == "__main__":
    main()
