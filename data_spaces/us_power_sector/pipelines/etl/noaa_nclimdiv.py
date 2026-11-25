from __future__ import annotations

import re
import sys
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, raw_dir, tables_dir, fetch_with_retry,
    record_slice, log_decision, log_bootstrap, already_ok, sha16_file,
)

LAYER = "weather"
SOURCE_ID = "noaa_climate_state_monthly"
BASE_URL = "https://www.ncei.noaa.gov/pub/data/cirs/climdiv/"

NCLIMDIV_STATE_TO_FIPS = {
    "001": "01", "002": "04", "003": "05", "004": "06", "005": "08",
    "006": "09", "007": "10", "008": "12", "009": "13", "010": "16",
    "011": "17", "012": "18", "013": "19", "014": "20", "015": "21",
    "016": "22", "017": "23", "018": "24", "019": "25", "020": "26",
    "021": "27", "022": "28", "023": "29", "024": "30", "025": "31",
    "026": "32", "027": "33", "028": "34", "029": "35", "030": "36",
    "031": "37", "032": "38", "033": "39", "034": "40", "035": "41",
    "036": "42", "037": "44", "038": "45", "039": "46", "040": "47",
    "041": "48", "042": "49", "043": "50", "044": "51", "045": "53",
    "046": "54", "047": "55", "048": "56", "049": "15", "050": "02",
}

ELEMENTS = {
    "tmpcst": "avg_temp_f",
    "pcpnst": "precip_inches",
    "hddcst": "heating_degree_days",
    "cddcst": "cooling_degree_days",
    "pdsist": "palmer_drought_severity_index",
}


def discover_filenames(client: httpx.Client) -> dict[str, str]:
    resp = fetch_with_retry(client, "GET", BASE_URL)
    resp.raise_for_status()
    found: dict[str, str] = {}
    for elem in ELEMENTS:
        pat = re.compile(rf'href="(climdiv-{elem}-v[0-9.]+-[0-9]+)"')
        m = pat.search(resp.text)
        if not m:
            log_decision("bootstrap", SOURCE_ID, "skip_element", f"no listing match for {elem}")
            continue
        found[elem] = m.group(1)
    return found


def parse_climdiv(text: str, element: str, value_col: str) -> pd.DataFrame:
    rows = []
    for raw_line in text.splitlines():
        if len(raw_line) < 10 + 12 * 7:
            continue
        prefix = raw_line[:10]
        state_code = prefix[0:3]
        year_str = prefix[6:10]
        if not (state_code.isdigit() and year_str.isdigit()):
            continue
        year = int(year_str)
        if year < 1800 or year > 2100:
            continue
        state_fips = NCLIMDIV_STATE_TO_FIPS.get(state_code)
        if state_fips is None:
            continue
        body = raw_line[10:]
        for m in range(12):
            seg = body[m * 7:(m + 1) * 7]
            try:
                v = float(seg)
            except ValueError:
                v = None
            if v is not None and v <= -99.0:
                v = None
            rows.append({
                "state_fips": state_fips,
                "report_year": year,
                "report_month": m + 1,
                value_col: v,
            })
    return pd.DataFrame(rows)


def main(start_year: int = 2018, end_year: int = 2025) -> None:
    raw = raw_dir(LAYER, SOURCE_ID)
    tbl = tables_dir(LAYER, SOURCE_ID)

    started_ok = False
    try:
        with httpx.Client(headers={"User-Agent": "datacollect/us_power_sector"}) as client:
            filenames = discover_filenames(client)
            if not filenames:
                log_bootstrap(SOURCE_ID, "fail", reason="directory_listing_empty")
                return

            element_dfs: dict[str, pd.DataFrame] = {}
            for elem, value_col in ELEMENTS.items():
                fname_base = filenames.get(elem)
                if not fname_base:
                    log_decision("bootstrap", SOURCE_ID, "skip_element", f"missing {elem}")
                    continue
                slice_key = elem
                if already_ok(LAYER, SOURCE_ID, slice_key):
                    raw_path = raw / f"{fname_base}.txt"
                    if raw_path.exists():
                        element_dfs[elem] = parse_climdiv(
                            raw_path.read_text(), elem, value_col
                        )
                        continue
                url = f"{BASE_URL}{fname_base}"
                try:
                    resp = fetch_with_retry(client, "GET", url)
                    resp.raise_for_status()
                    raw_path = raw / f"{fname_base}.txt"
                    raw_path.write_bytes(resp.content)
                    df = parse_climdiv(resp.text, elem, value_col)
                    element_dfs[elem] = df
                    record_slice(
                        LAYER, SOURCE_ID, slice_key, "ok",
                        url=url, bytes=len(resp.content),
                        sha16=sha16_file(raw_path),
                        rows_parsed=len(df),
                    )
                    started_ok = True
                except Exception as exc:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 url=url, error=str(exc)[:200])
                    log_decision("bootstrap", SOURCE_ID, "slice_skip",
                                 f"{elem}: {exc}")

        if not element_dfs:
            log_bootstrap(SOURCE_ID, "fail", reason="no_elements_parsed")
            return

        merged = None
        for elem, df in element_dfs.items():
            if df.empty:
                continue
            if merged is None:
                merged = df
            else:
                merged = merged.merge(
                    df, on=["state_fips", "report_year", "report_month"], how="outer"
                )
        if merged is None or merged.empty:
            log_bootstrap(SOURCE_ID, "fail", reason="merged_table_empty")
            return

        windowed = merged[
            (merged["report_year"] >= start_year) & (merged["report_year"] <= end_year)
        ].copy()
        windowed = windowed.sort_values(["state_fips", "report_year", "report_month"]).reset_index(drop=True)

        out_csv = tbl / "fact_climate_monthly_state.csv"
        out_parquet = tbl / "fact_climate_monthly_state.parquet"
        windowed.to_csv(out_csv, index=False)
        windowed.to_parquet(out_parquet, compression="zstd", index=False)

        dim_state = pd.DataFrame({"state_fips": sorted(windowed["state_fips"].unique())})
        dim_state.to_csv(tbl / "dim_state.csv", index=False)

        log_bootstrap(
            SOURCE_ID, "ok",
            elements=list(element_dfs.keys()),
            rows_in_window=int(len(windowed)),
            states=int(dim_state.shape[0]),
            outputs=[str(out_csv.relative_to(SCENARIO_ROOT)),
                     str(out_parquet.relative_to(SCENARIO_ROOT))],
        )
        print(f"OK {SOURCE_ID}: {len(windowed)} rows, {dim_state.shape[0]} states, {len(element_dfs)} elements")
    except Exception as exc:
        log_bootstrap(SOURCE_ID, "fail", error=str(exc)[:300])
        raise


if __name__ == "__main__":
    main()
