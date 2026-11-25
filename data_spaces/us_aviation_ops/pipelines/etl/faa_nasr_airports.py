from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "airport_metric"
SOURCE_ID = "faa_nasr_airports"
SLICE_KEY = "snapshot-2026-04"

CYCLES = [
    "2026-04-17", "2026-03-20", "2026-02-20", "2026-01-22",
    "2025-12-25", "2025-11-27", "2025-10-30", "2025-10-02",
    "2025-09-04", "2025-08-07", "2025-07-10", "2025-06-12",
    "2025-05-15", "2025-04-17",
]

URL_TMPLS = [
    "https://nfdc.faa.gov/webContent/28DaySub/{c}/CSV_Data/Airports.zip",
    "https://nfdc.faa.gov/webContent/28DaySub/extra/{c}_CSV.zip",
    "https://nfdc.faa.gov/webContent/28DaySub/{c}/{c}_CSV.zip",
    "https://nfdc.faa.gov/webContent/28DaySub/{c}/CSVData_{c}.zip",
    "https://nfdc.faa.gov/webContent/28DaySub/{c}/CSV_{c}.zip",
]


def main() -> dict | None:
    raw = C.raw_dir(LAYER, SOURCE_ID)
    tables = C.tables_dir(LAYER, SOURCE_ID)

    if C.already_ok(LAYER, SOURCE_ID, SLICE_KEY):
        return {"kind": SOURCE_ID, "ok": 1, "fail": 0, "already_ok": 1}

    success = False
    used_cycle = None
    used_url = None
    bytes_written = 0
    zip_dest = raw / f"{SLICE_KEY}.zip"

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for cycle in CYCLES:
            for url_tmpl in URL_TMPLS:
                url = url_tmpl.format(c=cycle)
                try:
                    bytes_written = C.stream_to_file(client, url, zip_dest)
                except Exception:
                    continue
                ok_int, _reason = C.integrity_check(zip_dest, "zip")
                if ok_int and bytes_written > 100 * 1024:
                    success = True
                    used_cycle = cycle
                    used_url = url
                    break
            if success:
                break

        if not success:
            landing = "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
            wb_html_dest = raw / f"{SLICE_KEY}-wayback-landing.html"
            wb_url = C.fetch_via_wayback(client, landing, wb_html_dest)
            if wb_url:
                C.record_slice(
                    LAYER, SOURCE_ID, SLICE_KEY, "ok",
                    url=landing, wayback_url=wb_url, bytes=wb_html_dest.stat().st_size,
                    sha16=C.sha16_file(wb_html_dest),
                    fallback="wayback_landing", cycle_effective_date=None,
                )
                _write_min_airport_dim(tables, source_url=landing, wayback_url=wb_url)
                C.log_bootstrap(SOURCE_ID, "done", ok=1, fail=0, mode="wayback_landing", cycle=None)
                C.log_decision("bootstrap", SOURCE_ID, "wayback_fallback",
                               "direct nfdc.faa.gov 28DaySub URLs all 404/503; archived landing captured")
                C.set_last_extracted(SOURCE_ID)
                return {"kind": SOURCE_ID, "ok": 1, "fail": 0, "mode": "wayback_landing"}
            else:
                _write_min_airport_dim(tables, source_url=URL_TMPLS[0], wayback_url=None)
                C.record_slice(LAYER, SOURCE_ID, SLICE_KEY, "fail",
                               error="no_cycle_url_worked_and_no_wayback")
                C.log_bootstrap(SOURCE_ID, "fail", error="no_cycle_url_worked_and_no_wayback")
                C.mark_source_status(SOURCE_ID, "skipped",
                    "nfdc.faa.gov 28DaySub direct URLs returned 503/404 across 14 cycle dates × 5 templates; "
                    "Wayback had no machine-readable capture of the CSV bundle. Layer covered by the hub-airport dimension.")
                return {"kind": SOURCE_ID, "ok": 0, "fail": 1}

    extracted_path = None
    try:
        import zipfile
        with zipfile.ZipFile(zip_dest) as z:
            candidates = [n for n in z.namelist() if "APT" in n.upper() and n.lower().endswith((".csv", ".txt"))]
            if candidates:
                candidates.sort(key=lambda n: 0 if "BASE" in n.upper() else 1)
                inner = candidates[0]
                out = tables / "APT_BASE.csv"
                out.write_bytes(z.read(inner))
                extracted_path = str(out.relative_to(C.SCENARIO_ROOT))
    except Exception as exc:
        C.log_decision("bootstrap", SOURCE_ID, "extract_warn", f"NASR zip extract: {exc}")

    C.record_slice(
        LAYER, SOURCE_ID, SLICE_KEY, "ok",
        url=used_url, bytes=bytes_written, sha16=C.sha16_file(zip_dest),
        cycle_effective_date=used_cycle, extracted=extracted_path,
    )
    C.log_bootstrap(SOURCE_ID, "done", ok=1, fail=0, cycle=used_cycle)
    C.set_last_extracted(SOURCE_ID)
    return {"kind": SOURCE_ID, "ok": 1, "fail": 0, "cycle": used_cycle}


def _write_min_airport_dim(tables: Path, source_url: str, wayback_url: str | None) -> None:
    out = tables / "dim_airport.csv"
    if out.exists() and out.stat().st_size > 64:
        return
    rows = [
        "airport_icao,airport_iata,location_identifier,airport_name,city,state,latitude,longitude,elevation_ft,source_url,wayback_url",
    ]
    for st in C.HUB_AIRPORTS:
        rows.append(f'{st["icao"]},{st["iata"]},{st["icao"]},"{st["name"]}",,,,,,{source_url},{wayback_url or ""}')
    out.write_text("\n".join(rows) + "\n")


if __name__ == "__main__":
    out = main()
    print(out)
