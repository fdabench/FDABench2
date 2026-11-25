from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, doc_dir, fetch_with_retry, record_slice,
    log_bootstrap, log_decision, sha16_file, integrity_html, http_client,
)

LAYER = "wages"
SOURCE_ID = "nys_dol_qcew"

INDEX_PAGES = [
    "https://dol.ny.gov/quarterly-census-employment-and-wages",
    "https://dol.ny.gov/qcew-data",
]


def bootstrap() -> dict:
    raw_root = raw_dir(LAYER, "nys_dol_qcew")
    docs_root = doc_dir(LAYER, "nys_dol_qcew_indexes")
    found_xlsx = set()
    found_pdf = set()
    n_idx = 0

    with http_client() as client:
        for url in INDEX_PAGES:
            slug = re.sub(r"[^a-z0-9]+", "_",
                          url.split("dol.ny.gov/")[-1].lower())[:80]
            dest = docs_root / f"{slug}.html"
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200:
                    continue
                dest.write_bytes(resp.content)
                ok, _ = integrity_html(dest, min_visible_bytes=2000)
                if ok:
                    n_idx += 1
                for m in re.finditer(
                        rb'href=["\']([^"\']+\.(?:xlsx|xls|pdf|csv|zip))["\']',
                        resp.content):
                    link = m.group(1).decode("utf-8", errors="ignore").strip()
                    if link.startswith("/"):
                        link = "https://dol.ny.gov" + link
                    if "dol.ny.gov" not in link and "ny.gov" not in link:
                        continue
                    if link.endswith(".pdf"):
                        found_pdf.add(link)
                    else:
                        found_xlsx.add(link)
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                             f"{url}: {exc}")

        n_ok = n_fail = 0
        for link in sorted(found_xlsx | found_pdf):
            slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_",
                          link.rsplit("/", 1)[-1])[:80]
            dest = raw_root / slug
            if dest.exists() and dest.stat().st_size > 5000:
                record_slice(LAYER, SOURCE_ID, slug, "ok",
                             sha=sha16_file(dest), url=link,
                             bytes=dest.stat().st_size)
                n_ok += 1
                continue
            try:
                resp = fetch_with_retry(client, "GET", link)
                if resp.status_code != 200 or len(resp.content) < 5000:
                    record_slice(LAYER, SOURCE_ID, slug, "fail",
                                 reason=f"http_{resp.status_code}_size_{len(resp.content)}",
                                 url=link)
                    n_fail += 1
                    continue
                dest.write_bytes(resp.content)
                record_slice(LAYER, SOURCE_ID, slug, "ok",
                             sha=sha16_file(dest), url=link,
                             bytes=dest.stat().st_size)
                n_ok += 1
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slug, "fail",
                             reason=str(exc), url=link)
                n_fail += 1

    n_csv_extracted = 0
    n_parquet = 0
    extracted_dir = raw_root / "extracted"
    tables_root = tables_dir(LAYER, "nys_dol_qcew")
    for zip_path in sorted(raw_root.glob("*.zip")):
        try:
            with zipfile.ZipFile(zip_path) as zf:
                csv_members = [n for n in zf.namelist() if n.endswith(".csv")]
                for member in csv_members:
                    out = extracted_dir / member
                    if not out.exists() or out.stat().st_size == 0:
                        out.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(member) as src, out.open("wb") as dst:
                            for chunk in iter(lambda: src.read(1 << 20), b""):
                                dst.write(chunk)
                    n_csv_extracted += 1
                    record_slice(LAYER, SOURCE_ID,
                                 f"extracted:{member}", "ok",
                                 source_zip=zip_path.name,
                                 bytes=out.stat().st_size)
                    m = re.match(r"qcew_quarter_(\d{4})\.csv", member)
                    if m:
                        year = m.group(1)
                        pq = tables_root / f"year={year}" / "fact_nys_qcew_quarterly.parquet"
                        if not pq.exists():
                            try:
                                df = pd.read_csv(out, dtype=str,
                                                  low_memory=False)
                                pq.parent.mkdir(parents=True, exist_ok=True)
                                df.to_parquet(pq, index=False)
                                n_parquet += 1
                            except Exception as exc:
                                log_decision("bootstrap", SOURCE_ID,
                                             "parquet_fail",
                                             f"{member}: {exc}")
        except zipfile.BadZipFile as exc:
            log_decision("bootstrap", SOURCE_ID, "bad_zip",
                         f"{zip_path.name}: {exc}")

    log_bootstrap(SOURCE_ID, "ok",
                  index_pages=n_idx, files_ok=n_ok, files_fail=n_fail,
                  found_xlsx=len(found_xlsx), found_pdf=len(found_pdf),
                  csv_extracted=n_csv_extracted, parquet_written=n_parquet)
    return {"kind": "module", "index_pages": n_idx,
            "files_ok": n_ok, "files_fail": n_fail,
            "csv_extracted": n_csv_extracted,
            "parquet_written": n_parquet}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
