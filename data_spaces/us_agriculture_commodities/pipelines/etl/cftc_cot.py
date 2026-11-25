from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file, stream_to_file, iter_years,
    CURATED_CFTC_MARKET_CODES,
)

LAYER = "futures_positioning"
SOURCE_ID = "cftc_cot_weekly"

URL_LEGACY = "https://www.cftc.gov/files/dea/history/deacot{year}.zip"
URL_DISAGG = "https://www.cftc.gov/files/dea/history/fut_disagg_txt_{year}.zip"


def fetch_year(client: httpx.Client, year: int, kind: str, url: str) -> Path:
    raw = raw_dir(LAYER, SOURCE_ID) / kind / str(year)
    raw.mkdir(parents=True, exist_ok=True)
    zip_path = raw / f"{kind}_{year}.zip"
    if zip_path.exists() and zipfile.is_zipfile(zip_path):
        return zip_path
    if zip_path.exists():
        zip_path.unlink()
    stream_to_file(client, url, zip_path)
    if not zipfile.is_zipfile(zip_path):
        raise RuntimeError(f"not a valid zip: {url}")
    return zip_path


def parse_cot_zip(zip_path: Path, year: int, kind: str) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith((".txt", ".csv"))]
        if not names:
            raise RuntimeError(f"no .txt/.csv in {zip_path}")
        with zf.open(names[0]) as fh:
            data = fh.read()
    sample = data[:4096].decode("utf-8", errors="replace")
    sep = "," if sample.count(",") > sample.count("\t") else "\t"
    df = pd.read_csv(io.BytesIO(data), sep=sep, dtype=str, keep_default_na=False, low_memory=False, on_bad_lines="skip")
    return df


def filter_ag(df: pd.DataFrame) -> pd.DataFrame:
    code_col = None
    for c in ["CFTC_Contract_Market_Code", "CFTC_Contract_Market_Code_OLD",
              "CFTC Contract Market Code", "CFTC_Contract_Market_Code "]:
        if c in df.columns:
            code_col = c
            break
    if code_col is None:
        for c in df.columns:
            if "contract_market_code" in c.lower().replace(" ", "_"):
                code_col = c
                break
    if code_col is None:
        raise RuntimeError(f"no contract market code column; cols={list(df.columns)[:20]}")
    df = df.rename(columns={code_col: "cftc_contract_market_code"})
    df["cftc_contract_market_code"] = df["cftc_contract_market_code"].astype(str).str.strip()
    keep = df[df["cftc_contract_market_code"].isin(CURATED_CFTC_MARKET_CODES.keys())].copy()
    return keep


def main(start_year: int = 2022, end_year: int = 2026) -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: dict[str, list[int]] = {"legacy": [], "disagg": []}
    with httpx.Client(headers=headers, follow_redirects=True) as client:
        for year in iter_years(start_year, end_year):
            for kind, url_tmpl in (("legacy", URL_LEGACY), ("disagg", URL_DISAGG)):
                slice_key = f"{kind}-{year}"
                if already_ok(LAYER, SOURCE_ID, slice_key):
                    print(f"  {slice_key}: cached"); continue
                try:
                    zip_path = fetch_year(client, year, kind, url_tmpl.format(year=year))
                    df = parse_cot_zip(zip_path, year, kind)
                    keep = filter_ag(df)
                    out_dir = tables_dir(LAYER, SOURCE_ID) / kind / f"year={year}"
                    out_dir.mkdir(parents=True, exist_ok=True)
                    keep.to_parquet(out_dir / "part-0.parquet", compression="zstd", index=False)
                    record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                                 url=url_tmpl.format(year=year),
                                 bytes=zip_path.stat().st_size,
                                 sha16=sha16_file(zip_path),
                                 rows_kept=len(keep), rows_total=len(df))
                    completed[kind].append(year)
                    print(f"  {slice_key}: OK ({len(keep)} ag rows / {len(df)} total)")
                except Exception as exc:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 url=url_tmpl.format(year=year), error=str(exc)[:300])
                    log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{slice_key}: {exc}")
                    print(f"  {slice_key}: FAIL {exc}")

    log_bootstrap(SOURCE_ID, "ok" if any(completed.values()) else "fail",
                  legacy_years=completed["legacy"], disagg_years=completed["disagg"])


if __name__ == "__main__":
    main()
