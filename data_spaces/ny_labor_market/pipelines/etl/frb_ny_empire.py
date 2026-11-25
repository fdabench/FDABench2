from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, doc_dir, fetch_with_retry, stream_to_file,
    record_slice, log_bootstrap, log_decision, already_ok, sha16_file,
    integrity_pdf, iter_months, http_client,
)

LAYER = "regional_survey"
SOURCE_ID = "frb_ny_empire_state"
BASE = "https://www.newyorkfed.org/medialibrary/media/survey/empire"

CSV_FILES = [
    "esms_seasonallyadjusted_allseries.csv",
    "esms_notseasonallyadjusted_allseries.csv",
    "esms_seasonallyadjusted_diffusion.csv",
    "esms_notseasonallyadjusted_diffusion.csv",
]

PDF_TEMPLATES = [
    "{base}/empire{year}/esms_{year}_{mm}.pdf",
    "{base}/empire{year}/{year}-{mm:02d}-empire-state-manufacturing-survey.pdf",
]


def _try_pdf(client, year: int, month: int, dest: Path) -> tuple[bool, str, str]:
    mm = f"{month:02d}"
    urls_to_try = [
        f"{BASE}/empire{year}/esms_{year}_{mm}.pdf",
        f"{BASE}/empire{year}/{year}-{mm}-empire-state-manufacturing-survey.pdf",
    ]
    for url in urls_to_try:
        try:
            resp = fetch_with_retry(client, "GET", url)
        except Exception as exc:
            continue
        if resp.status_code != 200 or len(resp.content) < 30_000:
            continue
        dest.write_bytes(resp.content)
        ok, why = integrity_pdf(dest)
        if ok:
            return True, "ok", url
        dest.unlink(missing_ok=True)
    return False, "no_template_matched", ""


def bootstrap() -> dict:
    raw = raw_dir(LAYER, "frb_ny_empire")
    tables = tables_dir(LAYER, "frb_ny_empire")
    docs = doc_dir(LAYER, "frb_ny_empire")

    n_csv_ok = 0
    n_pdf_ok = 0
    n_pdf_fail = 0

    with http_client() as client:
        for fname in CSV_FILES:
            dest = raw / fname
            url = f"{BASE}/data/{fname}"
            if dest.exists() and dest.stat().st_size > 5000:
                n_csv_ok += 1
                record_slice(LAYER, SOURCE_ID, f"csv:{fname}", "ok",
                             sha=sha16_file(dest), url=url,
                             bytes=dest.stat().st_size)
                continue
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200 or len(resp.content) < 5000:
                    log_decision("bootstrap", SOURCE_ID, "csv_fail",
                                 f"{fname}: http_{resp.status_code}")
                    record_slice(LAYER, SOURCE_ID, f"csv:{fname}", "fail",
                                 reason=f"http_{resp.status_code}", url=url)
                    continue
                dest.write_bytes(resp.content)
                record_slice(LAYER, SOURCE_ID, f"csv:{fname}", "ok",
                             sha=sha16_file(dest), url=url,
                             bytes=dest.stat().st_size)
                n_csv_ok += 1
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, f"csv:{fname}", "fail",
                             reason=str(exc), url=url)

        sa_csv = raw / "esms_seasonallyadjusted_allseries.csv"
        if sa_csv.exists():
            try:
                df = pd.read_csv(sa_csv, dtype=str)
                df.columns = [c.strip() for c in df.columns]
                date_col = df.columns[0]
                df["survey_date"] = pd.to_datetime(df[date_col],
                                                    errors="coerce")
                df = df[df["survey_date"].notna()]
                df = df[(df["survey_date"] >= "2018-01-01")
                        & (df["survey_date"] <= "2026-04-30")]
                df["survey_date"] = df["survey_date"].dt.strftime("%Y-%m-%d")
                df.to_parquet(
                    tables / "fact_empire_state_survey_ny.parquet",
                    index=False)
                log_decision("bootstrap", SOURCE_ID, "parsed_csv",
                             f"{len(df)} rows in fact table")
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "csv_parse_fail",
                             str(exc))

        for ym in iter_months("2018-01", "2026-04"):
            year, month = int(ym[:4]), int(ym[5:7])
            slice_key = ym
            if already_ok(LAYER, SOURCE_ID, slice_key, doc=True):
                n_pdf_ok += 1
                continue
            dest = docs / f"esms_{year}_{month:02d}.pdf"
            if dest.exists() and dest.stat().st_size > 30_000:
                ok, why = integrity_pdf(dest)
                if ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                                 doc=True, sha=sha16_file(dest),
                                 bytes=dest.stat().st_size)
                    n_pdf_ok += 1
                    continue
            ok, why, url = _try_pdf(client, year, month, dest)
            if ok:
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             doc=True, sha=sha16_file(dest), url=url,
                             bytes=dest.stat().st_size)
                n_pdf_ok += 1
            else:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             doc=True, reason=why)
                n_pdf_fail += 1

    log_bootstrap(SOURCE_ID, "ok",
                  csv_ok=n_csv_ok, pdf_ok=n_pdf_ok, pdf_fail=n_pdf_fail)
    return {"kind": "module", "csv_ok": n_csv_ok,
            "pdf_ok": n_pdf_ok, "pdf_fail": n_pdf_fail}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
