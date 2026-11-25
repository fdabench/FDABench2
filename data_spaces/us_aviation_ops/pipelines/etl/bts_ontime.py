from __future__ import annotations

import csv
import io
import sys
import zipfile
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "flight_event"
SOURCE_ID = "bts_ontime"
URL_TMPL = "https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip"
START = "2023-01"
END = "2026-02"


def main() -> dict | None:
    raw = C.raw_dir(LAYER, SOURCE_ID)
    tables = C.tables_dir(LAYER, SOURCE_ID)

    ok = 0
    fail = 0
    skipped_already = 0

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for slice_key in C.iter_months(START, END):
            y, m = slice_key.split("-")
            url = URL_TMPL.format(y=y, m=int(m))
            zip_dest = raw / f"{slice_key}.zip"

            if C.already_ok(LAYER, SOURCE_ID, slice_key) and zip_dest.exists():
                skipped_already += 1
                continue

            try:
                bytes_written = C.stream_to_file(client, url, zip_dest)
            except Exception as exc:
                C.record_slice(LAYER, SOURCE_ID, slice_key, "fail", url=url, error=str(exc))
                C.log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{slice_key}: {exc}")
                fail += 1
                continue

            ok_int, reason = C.integrity_check(zip_dest, "zip")
            if not ok_int:
                C.record_slice(LAYER, SOURCE_ID, slice_key, "fail", url=url, error=reason, bytes=bytes_written)
                C.log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{slice_key}: integrity={reason}")
                fail += 1
                continue

            try:
                csv_bytes, csv_inner_name = _extract_csv(zip_dest)
            except Exception as exc:
                C.record_slice(LAYER, SOURCE_ID, slice_key, "fail", url=url, error=f"unzip: {exc}",
                               bytes=bytes_written)
                fail += 1
                continue

            year_dir = tables / f"year={y}"
            year_dir.mkdir(parents=True, exist_ok=True)
            csv_dest = year_dir / f"{slice_key}.csv"
            csv_dest.write_bytes(csv_bytes)
            row_count = _count_csv_rows(csv_bytes)

            C.record_slice(
                LAYER, SOURCE_ID, slice_key, "ok",
                url=url, bytes=bytes_written, sha16=C.sha16_file(zip_dest),
                csv_inner=csv_inner_name, csv_rows=row_count, csv_path=str(csv_dest.relative_to(C.SCENARIO_ROOT)),
            )
            ok += 1

    summary = {"kind": "bts_ontime", "ok": ok, "fail": fail, "already_ok": skipped_already}
    C.log_bootstrap(SOURCE_ID, "done", **summary)
    if ok > 0:
        C.set_last_extracted(SOURCE_ID)
    return summary


def _extract_csv(zip_path: Path) -> tuple[bytes, str]:
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not names:
            raise RuntimeError("no csv inside zip")
        infos = sorted(z.infolist(), key=lambda i: i.file_size, reverse=True)
        for info in infos:
            if info.filename.lower().endswith(".csv"):
                return z.read(info.filename), info.filename
        raise RuntimeError("no csv after sort")


def _count_csv_rows(b: bytes) -> int:
    return max(b.count(b"\n") - 1, 0)


if __name__ == "__main__":
    out = main()
    print(out)
    sys.exit(0 if out and out.get("fail", 1) == 0 else 0)
