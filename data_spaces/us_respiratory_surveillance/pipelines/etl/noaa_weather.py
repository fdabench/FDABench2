"""Bootstrap: NOAA GHCN-Daily, one representative station per US state.

NCEI Access service:
  GET https://www.ncei.noaa.gov/access/services/data/v1
        ?dataset=daily-summaries
        &stations=<id1,id2,...>
        &startDate=YYYY-MM-DD
        &endDate=YYYY-MM-DD
        &dataTypes=TMIN,TMAX,TAVG,PRCP,AWND
        &format=csv

Values are tenths of degrees C / tenths of millimeters / tenths of m/s
per GHCN-D conventions. Preserved as raw strings.
"""
from __future__ import annotations

import csv
import io
import time
from datetime import date
from typing import Any

import httpx

from ._collect import (
    SCENARIO_ROOT,
    fetch_with_retry,
    log_decision,
    record_dataset_slice,
    sha16,
    write_last_extracted,
)

LAYER = "weather"
SOURCE = "noaa_ghcnd_state_weekly"
NCEI_URL = "https://www.ncei.noaa.gov/access/services/data/v1"


STATIONS: list[tuple[str, str, str]] = [
    ("01", "USW00013876", "Birmingham Airport, AL"),
    ("02", "USW00026451", "Anchorage Intl, AK"),
    ("04", "USW00023183", "Phoenix Sky Harbor, AZ"),
    ("05", "USW00013963", "Little Rock Adams Field, AR"),
    ("06", "USW00023174", "Los Angeles Intl, CA"),
    ("08", "USW00023062", "Denver Intl, CO"),
    ("09", "USW00014740", "Hartford Bradley Field, CT"),
    ("10", "USW00013781", "Wilmington New Castle, DE"),
    ("11", "USW00013743", "Washington Reagan National, DC"),
    ("12", "USW00012839", "Miami Intl, FL"),
    ("13", "USW00013874", "Atlanta Hartsfield, GA"),
    ("15", "USW00022521", "Honolulu Intl, HI"),
    ("16", "USW00024131", "Boise Air Terminal, ID"),
    ("17", "USW00094846", "Chicago O'Hare, IL"),
    ("18", "USW00093819", "Indianapolis Intl, IN"),
    ("19", "USW00014933", "Des Moines Intl, IA"),
    ("20", "USW00013985", "Topeka Forbes Field, KS"),
    ("21", "USW00093820", "Louisville Intl, KY"),
    ("22", "USW00012916", "New Orleans Intl, LA"),
    ("23", "USW00014764", "Portland Jetport, ME"),
    ("24", "USW00093721", "Baltimore-Washington Intl, MD"),
    ("25", "USW00014739", "Boston Logan, MA"),
    ("26", "USW00094847", "Detroit Metro, MI"),
    ("27", "USW00014922", "Minneapolis-St Paul Intl, MN"),
    ("28", "USW00003940", "Jackson Intl, MS"),
    ("29", "USW00013994", "St Louis Lambert, MO"),
    ("30", "USW00024033", "Billings Logan, MT"),
    ("31", "USW00014942", "Omaha Eppley, NE"),
    ("32", "USW00023169", "Las Vegas McCarran, NV"),
    ("33", "USW00014745", "Concord Municipal, NH"),
    ("34", "USW00014734", "Newark Liberty Intl, NJ"),
    ("35", "USW00023050", "Albuquerque Intl, NM"),
    ("36", "USW00094728", "NYC Central Park, NY"),
    ("37", "USW00013722", "Raleigh-Durham Intl, NC"),
    ("38", "USW00014914", "Bismarck Municipal, ND"),
    ("39", "USW00014820", "Cleveland Hopkins, OH"),
    ("40", "USW00013967", "Oklahoma City Will Rogers, OK"),
    ("41", "USW00024229", "Portland Intl, OR"),
    ("42", "USW00013739", "Philadelphia Intl, PA"),
    ("44", "USW00014765", "Providence T.F. Green, RI"),
    ("45", "USW00013880", "Charleston AFB, SC"),
    ("46", "USW00024025", "Pierre Municipal, SD"),
    ("47", "USW00013897", "Nashville Intl, TN"),
    ("48", "USW00013904", "Dallas-Fort Worth Intl, TX"),
    ("49", "USW00024127", "Salt Lake City Intl, UT"),
    ("50", "USW00014742", "Burlington Intl, VT"),
    ("51", "USW00013733", "Richmond Intl, VA"),
    ("53", "USW00024233", "Seattle-Tacoma Intl, WA"),
    ("54", "USW00013866", "Charleston Yeager, WV"),
    ("55", "USW00014839", "Milwaukee Mitchell, WI"),
    ("56", "USW00024089", "Casper Natrona County, WY"),
]

YEAR_RANGES: list[tuple[date, date]] = [
    (date(2023, 1, 1), date(2023, 12, 31)),
    (date(2024, 1, 1), date(2024, 12, 31)),
    (date(2025, 1, 1), date(2025, 12, 31)),
    (date(2026, 1, 1), date(2026, 4, 25)),
]


def _emit_dim_station() -> None:
    out_dir = SCENARIO_ROOT / "output" / "datasets" / "_dimensions" / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [{"station_id": sid, "station_name": name, "state_code": sc,
             "latitude": "", "longitude": "", "elevation_m": ""}
            for sc, sid, name in STATIONS]
    out_path = out_dir / "dim_weather_station.csv"
    with out_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["station_id", "station_name", "state_code",
                                            "latitude", "longitude", "elevation_m"])
        w.writeheader()
        w.writerows(rows)


def run() -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    _emit_dim_station()
    station_to_state = {sid: sc for sc, sid, _ in STATIONS}
    fact_rows: list[dict[str, Any]] = []

    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    with httpx.Client(headers=headers, timeout=120) as client:
        for start_d, end_d in YEAR_RANGES:
            year = start_d.year
            slice_key = f"all_stations_{year}"
            raw_path = raw_dir / f"{slice_key}.csv"
            if raw_path.exists():
                content = raw_path.read_bytes()
            else:
                try:
                    resp = fetch_with_retry(client, "GET", NCEI_URL, params={
                        "dataset": "daily-summaries",
                        "stations": ",".join(s for _, s, _ in STATIONS),
                        "startDate": start_d.isoformat(),
                        "endDate": end_d.isoformat(),
                        "dataTypes": "TMIN,TMAX,TAVG,PRCP,AWND",
                        "format": "csv",
                        "includeStationName": "false",
                    })
                    if resp.status_code != 200:
                        record_dataset_slice(LAYER, SOURCE, slice_key, "fail",
                                             http_status=resp.status_code, year=year)
                        log_decision("bootstrap", SOURCE, "slice_skip",
                                     f"{slice_key}: http {resp.status_code}")
                        continue
                    content = resp.content
                    if len(content) < 100:
                        record_dataset_slice(LAYER, SOURCE, slice_key, "fail",
                                             reason="response_too_small", year=year)
                        continue
                    raw_path.write_bytes(content)
                    record_dataset_slice(LAYER, SOURCE, slice_key, "ok",
                                         year=year, bytes=len(content),
                                         sha16=sha16(content))
                    time.sleep(1.0)
                except Exception as exc:
                    record_dataset_slice(LAYER, SOURCE, slice_key, "fail", error=str(exc))
                    log_decision("bootstrap", SOURCE, "slice_skip", f"{slice_key}: {exc}")
                    continue

            text = content.decode("utf-8", errors="replace")
            reader = csv.DictReader(io.StringIO(text))
            for r in reader:
                sid = r.get("STATION", "").strip()
                if sid not in station_to_state:
                    continue
                fact_rows.append({
                    "station_id": sid,
                    "date": r.get("DATE", "").strip(),
                    "tmax_c": r.get("TMAX", "").strip(),
                    "tmin_c": r.get("TMIN", "").strip(),
                    "tavg_c": r.get("TAVG", "").strip(),
                    "prcp_mm": r.get("PRCP", "").strip(),
                    "awnd_ms": r.get("AWND", "").strip(),
                    "source_id": SOURCE,
                })

    out_csv = tables_dir / "fact_weather_station_daily.csv"
    fieldnames = ["station_id", "date", "tmax_c", "tmin_c", "tavg_c",
                  "prcp_mm", "awnd_ms", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in fact_rows:
            w.writerow({k: r.get(k) for k in fieldnames})

    write_last_extracted(SOURCE)


def main() -> None:
    run()


if __name__ == "__main__":
    main()
