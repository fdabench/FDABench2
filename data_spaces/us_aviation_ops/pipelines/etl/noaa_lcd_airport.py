from __future__ import annotations

import sys
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "weather"
SOURCE_ID = "noaa_lcd_airport"
URL_TMPL = "https://www.ncei.noaa.gov/data/local-climatological-data/access/{y}/{station}.csv"
YEARS = [2023, 2024, 2025, 2026]


def main() -> dict | None:
    raw = C.raw_dir(LAYER, SOURCE_ID)
    tables = C.tables_dir(LAYER, SOURCE_ID)

    ok = 0
    fail = 0
    skipped_already = 0
    partial = 0

    bridge_path = tables / "dim_weather_station.csv"
    if not bridge_path.exists():
        with bridge_path.open("w") as fh:
            fh.write("station_id,airport_icao,airport_iata,station_name\n")
            for st in C.HUB_AIRPORTS:
                fh.write(f'{st["station_id"]},{st["icao"]},{st["iata"]},"{st["name"]}"\n')

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for st in C.HUB_AIRPORTS:
            for year in YEARS:
                slice_key = f'{st["icao"]}_{year}'
                url = URL_TMPL.format(y=year, station=st["station_id"])
                year_dir = raw / f"year={year}"
                year_dir.mkdir(parents=True, exist_ok=True)
                csv_dest = year_dir / f'{st["icao"]}_{st["station_id"]}.csv'

                if C.already_ok(LAYER, SOURCE_ID, slice_key) and csv_dest.exists():
                    skipped_already += 1
                    continue

                try:
                    bytes_written = C.stream_to_file(client, url, csv_dest)
                except Exception as exc:
                    C.record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                   url=url, error=str(exc), station=st["station_id"], year=year)
                    C.log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{slice_key}: {exc}")
                    fail += 1
                    continue

                ok_int, reason = C.integrity_check(csv_dest, "csv")
                if not ok_int:
                    C.record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                   url=url, error=reason, bytes=bytes_written,
                                   station=st["station_id"], year=year)
                    fail += 1
                    continue

                is_partial = year == 2026
                C.record_slice(
                    LAYER, SOURCE_ID, slice_key, "ok",
                    url=url, bytes=bytes_written, sha16=C.sha16_file(csv_dest),
                    station=st["station_id"], airport_icao=st["icao"], year=year,
                    partial=is_partial,
                )
                ok += 1
                if is_partial:
                    partial += 1

    summary = {"kind": SOURCE_ID, "ok": ok, "fail": fail, "already_ok": skipped_already, "partial": partial}
    C.log_bootstrap(SOURCE_ID, "done", **summary)
    if ok > 0 or skipped_already > 0:
        C.set_last_extracted(SOURCE_ID)
    return summary


if __name__ == "__main__":
    out = main()
    print(out)
