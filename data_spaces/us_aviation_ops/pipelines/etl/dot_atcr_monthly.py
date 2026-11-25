from __future__ import annotations

import calendar
import json
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "regulation"
SOURCE_ID = "dot_atcr_monthly"

START = "2023-01"
END = "2025-12"

CDX = "https://web.archive.org/cdx/search/cdx"


def _cdx_year(client: httpx.Client, year: int) -> list[dict]:
    params = {
        "url": "transportation.gov/sites/dot.gov/files/",
        "matchType": "prefix",
        "filter": "urlkey:.*atcr.*",
        "output": "json",
        "limit": "2000",
        "from": str(year),
        "to": str(year + 1),
    }
    r = client.get(CDX, params=params, timeout=120, headers=C.BROWSER_HEADERS)
    r.raise_for_status()
    rows = r.json()
    if not rows:
        return []
    header = rows[0]
    out = []
    for row in rows[1:]:
        out.append(dict(zip(header, row)))
    return out


_RE_MONTH_YEAR = re.compile(
    r"(january|february|march|april|may|june|july|august|september|october|november|december)[-_%]"
    r"?20(?:%20)?(2[3456])",
    re.IGNORECASE,
)
_MONTH_NAME_TO_NUM = {n.lower(): i for i, n in enumerate(calendar.month_name) if n}


def _extract_month_year(orig_url: str) -> tuple[int, int] | None:
    decoded = urllib.parse.unquote(orig_url).lower()
    m = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)\s*[-_/ ]?\s*(20\d{2})\s*[-_ ]?\s*atcr", decoded)
    if m:
        return _MONTH_NAME_TO_NUM[m.group(1)], int(m.group(2))
    m = re.search(r"atcr[-_ ]+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-_ ]?(20\d{2})", decoded)
    if m:
        prefix = m.group(1)[:3]
        for name, num in _MONTH_NAME_TO_NUM.items():
            if name.startswith(prefix):
                return num, int(m.group(2))
    return None


def main() -> dict | None:
    docs = C.doc_raw_dir(LAYER, SOURCE_ID) / "raw"
    docs.mkdir(parents=True, exist_ok=True)
    tables = C.tables_dir(LAYER, SOURCE_ID)

    best: dict[tuple[int, int], tuple[str, str]] = {}

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for cdx_year in (2023, 2024, 2025, 2026):
            try:
                rows = _cdx_year(client, cdx_year)
            except Exception as exc:
                C.log_decision("bootstrap", SOURCE_ID, "cdx_warn", f"{cdx_year}: {exc}")
                continue
            for r in rows:
                if r.get("statuscode") != "200":
                    continue
                if r.get("mimetype") != "application/pdf":
                    continue
                orig = r.get("original") or ""
                if "atcr" not in orig.lower():
                    continue
                ts = r.get("timestamp") or ""
                ym = _extract_month_year(orig)
                if not ym:
                    continue
                month, year = ym
                if year < 2023 or year > 2025:
                    continue
                key = (year, month)
                if key not in best or ts < best[key][0]:
                    best[key] = (ts, orig)

        ok = 0
        fail = 0
        skipped_already = 0
        dim_rows: list[dict] = []

        for slice_key in C.iter_months(START, END):
            year_s, month_s = slice_key.split("-")
            year, month = int(year_s), int(month_s)
            slice_id = f"atcr-{slice_key}"

            if C.already_ok(LAYER, SOURCE_ID, slice_id):
                skipped_already += 1
                continue

            entry = best.get((year, month))
            if not entry:
                C.record_slice(LAYER, SOURCE_ID, slice_id, "fail",
                               error="no_cdx_capture_found",
                               report_year=year, report_month=month)
                C.log_decision("bootstrap", SOURCE_ID, "slice_skip",
                               f"{slice_key}: no CDX capture for {calendar.month_name[month]} {year}")
                fail += 1
                continue

            ts, orig = entry
            wb_url = f"https://web.archive.org/web/{ts}id_/{orig}"
            pdf_dest = docs / f"{slice_id}.pdf"

            try:
                bytes_written = C.stream_to_file(client, wb_url, pdf_dest)
            except Exception as exc:
                C.record_slice(LAYER, SOURCE_ID, slice_id, "fail",
                               url=orig, wayback_url=wb_url, error=str(exc),
                               report_year=year, report_month=month)
                fail += 1
                continue

            ok_int, reason = C.integrity_check(pdf_dest, "pdf")
            if not ok_int:
                C.record_slice(LAYER, SOURCE_ID, slice_id, "fail",
                               url=orig, wayback_url=wb_url, error=reason,
                               bytes=bytes_written, report_year=year, report_month=month)
                fail += 1
                continue

            sha = C.sha16_file(pdf_dest)
            C.record_slice(
                LAYER, SOURCE_ID, slice_id, "ok",
                url=orig, wayback_url=wb_url,
                bytes=bytes_written, sha16=sha,
                report_year=year, report_month=month,
                cdx_timestamp=ts,
            )
            dim_rows.append({
                "report_year": year, "report_month": month,
                "report_title": f"{calendar.month_name[month]} {year} ATCR",
                "source_url": orig, "wayback_url": wb_url,
                "bytes": bytes_written, "sha16": sha,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            })
            ok += 1

    dim_path = tables / "dim_document_atcr.csv"
    existing_keys: set[tuple[int, int]] = set()
    if dim_path.exists():
        import csv
        with dim_path.open("r") as fh:
            reader = csv.DictReader(fh)
            for r in reader:
                try:
                    existing_keys.add((int(r["report_year"]), int(r["report_month"])))
                except (KeyError, ValueError):
                    pass
    write_header = not dim_path.exists()
    with dim_path.open("a") as fh:
        if write_header:
            fh.write("report_year,report_month,report_title,source_url,wayback_url,bytes,sha16,retrieved_at\n")
        for r in dim_rows:
            if (r["report_year"], r["report_month"]) in existing_keys:
                continue
            fh.write(",".join([
                str(r["report_year"]), str(r["report_month"]),
                f'"{r["report_title"]}"',
                f'"{r["source_url"]}"', f'"{r["wayback_url"]}"',
                str(r["bytes"]), r["sha16"], r["retrieved_at"],
            ]) + "\n")

    summary = {"kind": SOURCE_ID, "ok": ok, "fail": fail, "already_ok": skipped_already,
               "cdx_keys_resolved": len(best)}
    C.log_bootstrap(SOURCE_ID, "done", **summary)
    if ok > 0 or skipped_already > 0:
        C.set_last_extracted(SOURCE_ID)
    return summary


if __name__ == "__main__":
    out = main()
    print(out)
