from __future__ import annotations

import hashlib
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, doc_raw_dir, fetch_with_retry, record_slice,
    log_decision, log_bootstrap, already_ok, sha16_file,
    DOCUMENTS, tables_dir,
)


EIA923_INSTR_URLS = {
    "2018": "https://web.archive.org/web/20180601id_/https://www.eia.gov/survey/form/eia_923/instructions.pdf",
    "2019": "https://web.archive.org/web/20190615id_/https://www.eia.gov/survey/form/eia_923/instructions.pdf",
    "2020": "https://web.archive.org/web/20200601id_/https://www.eia.gov/survey/form/eia_923/instructions.pdf",
    "2021": "https://web.archive.org/web/20210601id_/https://www.eia.gov/survey/form/eia_923/instructions.pdf",
    "2022": "https://web.archive.org/web/20220601id_/https://www.eia.gov/survey/form/eia_923/instructions.pdf",
    "2023": "https://web.archive.org/web/20230601id_/https://www.eia.gov/survey/form/eia_923/instructions.pdf",
    "2024": "https://web.archive.org/web/20240601id_/https://www.eia.gov/survey/form/eia_923/instructions.pdf",
    "current": "https://www.eia.gov/survey/form/eia_923/instructions.pdf",
}


EPA_CAMD_QA_URLS = [
    ("epa_power_sector_landing",
     "https://www.epa.gov/power-sector"),
    ("epa_campd_overview",
     "https://campd.epa.gov/"),
    ("epa_camd_emissions_methodology_wb",
     "https://web.archive.org/web/2024/https://www.epa.gov/airmarkets/quality-assurance-and-data-reliability"),
]


POLICY_DOCS = [
    ("mats_overview_2024",
     "https://www.epa.gov/mats", "html"),
    ("ace_final_rule_2019_fr",
     "https://www.govinfo.gov/content/pkg/FR-2019-07-08/pdf/2019-13507.pdf", "pdf"),
    ("ace_vacatur_2021_alae_v_epa_dc_cir",
     "https://web.archive.org/web/2024/https://law.justia.com/cases/federal/appellate-courts/cadc/19-1140/19-1140-2021-01-19.html",
     "html"),
    ("ira_2022_text",
     "https://www.congress.gov/117/plaws/publ169/PLAW-117publ169.pdf", "pdf"),
    ("ghg_nsps_2024_final_rule_fr",
     "https://www.govinfo.gov/content/pkg/FR-2024-05-09/pdf/2024-09233.pdf", "pdf"),
    ("ghg_nsps_2024_epa_fact_sheet",
     "https://www.epa.gov/system/files/documents/2024-04/cps-111-fact-sheet-standards-and-ria-2024.pdf",
     "pdf"),
    ("epa_section_111_stakeholder_2023",
     "https://www.epa.gov/system/files/documents/2023-05/111%20Power%20Plants%20Stakeholder%20Presentation2_4.pdf",
     "pdf"),
    ("irs_notice_2022_50_ptc_itc_guidance",
     "https://www.irs.gov/pub/irs-drop/n-22-50.pdf", "pdf"),
    ("irs_notice_2023_17_low_income_bonus",
     "https://www.irs.gov/pub/irs-drop/n-23-17.pdf", "pdf"),
    ("irs_rev_proc_2023_27_low_income_bonus_apply",
     "https://www.irs.gov/pub/irs-drop/rp-23-27.pdf", "pdf"),
    ("irs_notice_2023_29_energy_community",
     "https://www.irs.gov/pub/irs-drop/n-23-29.pdf", "pdf"),
    ("irs_notice_2023_45_energy_community_addendum",
     "https://www.irs.gov/pub/irs-drop/n-23-45.pdf", "pdf"),
    ("treasury_45v_proposed_reg_2023_fr",
     "https://www.govinfo.gov/content/pkg/FR-2023-12-26/pdf/2023-28359.pdf", "pdf"),
    ("ghg_nsps_2025_proposed_repeal_fr",
     "https://www.govinfo.gov/content/pkg/FR-2025-06-17/pdf/2025-10991.pdf", "pdf"),
]


GRID_EVENT_DOCS = [
    ("south_central_cold_2018_ferc_nerc",
     "https://www.nerc.com/pa/rrm/ea/Documents/South_Central_Cold_Weather_Event_FERC-NERC-Report_20190718.pdf",
     "pdf", "MULTI", "2018-01-17", "2018-01-19"),
    ("uri_2021_ferc_nerc_final",
     "https://web.archive.org/web/20231101000000id_/https://www.ferc.gov/sites/default/files/2021-12/Cold%20Weather%20Report_%202021_120821.pdf",
     "pdf", "TX", "2021-02-13", "2021-02-19"),
    ("elliott_2022_ferc_nerc_final",
     "https://web.archive.org/web/2024/https://www.ferc.gov/media/winter-storm-elliott-report-inquiry-bulk-power-system-operations-during-december-2022",
     "html", "MULTI", "2022-12-21", "2022-12-26"),
    ("helene_2024_nhc_tcr",
     "https://www.nhc.noaa.gov/data/tcr/AL092024_Helene.pdf",
     "pdf", "FL,NC,TN", "2024-09-26", "2024-09-29"),
    ("nerc_wra_2024_2025",
     "https://www.nerc.com/pa/RAPA/ra/Reliability%20Assessments%20DL/NERC_WRA_2024.pdf",
     "pdf", "US", "2024-11-01", "2024-11-30"),
    ("nerc_sor_2024_overview",
     "https://www.nerc.com/pa/RAPA/PA/Performance%20Analysis%20DL/NERC_SOR_2024_Overview.pdf",
     "pdf", "US", "2024-06-01", "2024-06-30"),
    ("nerc_sor_2025_tech_assessment",
     "https://www.nerc.com/globalassets/programs/rapa/pa/nerc_sor_2025_technical_assessment.pdf",
     "pdf", "US", "2025-06-01", "2025-06-30"),
]


def fetch_to(client: httpx.Client, url: str, dest: Path) -> tuple[int, str]:
    if dest.exists() and dest.stat().st_size > 0:
        return dest.stat().st_size, sha16_file(dest)
    resp = fetch_with_retry(client, "GET", url)
    resp.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(resp.content)
    return len(resp.content), sha16_file(dest)


def slug_from_url(url: str, fallback: str) -> str:
    p = urlparse(url)
    name = Path(p.path).name
    if not name or name in ("/", ""):
        return fallback
    return name


def run_eia_form_instructions(client: httpx.Client) -> dict:
    layer = "regulation"
    sid = "eia_form_instructions"
    raw_root = doc_raw_dir(layer, sid)
    docs_added = []

    for year, url in EIA923_INSTR_URLS.items():
        slice_key = f"eia923-{year}"
        if already_ok(layer, sid, slice_key):
            continue
        dest = raw_root / f"eia923_instructions_{year}.pdf"
        try:
            n, sha = fetch_to(client, url, dest)
            if n < 5000:
                dest.unlink(missing_ok=True)
                record_slice(layer, sid, slice_key, "fail",
                             url=url, error=f"size={n} suspect HTML")
                log_decision("bootstrap", sid, "slice_skip",
                             f"eia923 {year} instructions: too small ({n}b)")
                continue
            record_slice(layer, sid, slice_key, "ok",
                         url=url, bytes=n, sha16=sha)
            docs_added.append({"source_id": sid, "doc_kind": "eia923_instructions",
                               "year": year, "path": str(dest.relative_to(SCENARIO_ROOT)),
                               "url": url, "bytes": n, "sha16": sha})
        except Exception as exc:
            record_slice(layer, sid, slice_key, "fail", url=url, error=str(exc)[:200])
            log_decision("bootstrap", sid, "slice_skip", f"eia923 {year}: {exc}")

    eia860_raw_root = SCENARIO_ROOT / "output" / "datasets" / "generator" / "raw" / "eia860_annual"
    if eia860_raw_root.exists():
        for year_dir in sorted(eia860_raw_root.iterdir()):
            year = year_dir.name
            slice_key = f"eia860-{year}"
            if already_ok(layer, sid, slice_key):
                continue
            try:
                import zipfile
                zip_path = year_dir / f"eia860_{year}.zip"
                if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
                    continue
                with zipfile.ZipFile(zip_path) as zf:
                    candidates = [n for n in zf.namelist()
                                  if "instruction" in n.lower() and n.lower().endswith(".pdf")]
                    if not candidates:
                        record_slice(layer, sid, slice_key, "fail",
                                     reason="no_instructions_pdf_in_zip")
                        continue
                    member = candidates[0]
                    out_path = raw_root / f"eia860_instructions_{year}.pdf"
                    with zf.open(member) as src, out_path.open("wb") as dst:
                        dst.write(src.read())
                n = out_path.stat().st_size
                sha = sha16_file(out_path)
                record_slice(layer, sid, slice_key, "ok",
                             zip_member=member, bytes=n, sha16=sha)
                docs_added.append({"source_id": sid, "doc_kind": "eia860_instructions",
                                   "year": int(year),
                                   "path": str(out_path.relative_to(SCENARIO_ROOT)),
                                   "url": "(extracted from EIA-860 ZIP)",
                                   "bytes": n, "sha16": sha})
            except Exception as exc:
                record_slice(layer, sid, slice_key, "fail", error=str(exc)[:200])
                log_decision("bootstrap", sid, "slice_skip", f"eia860 {year}: {exc}")

    log_bootstrap(sid, "ok" if docs_added else "fail", docs=len(docs_added))
    return {"docs_added": docs_added}


def run_html_or_pdf(client: httpx.Client, layer: str, sid: str,
                    items: list[tuple], extra_meta: dict | None = None) -> dict:
    raw_root = doc_raw_dir(layer, sid)
    docs_added = []
    for item in items:
        slug = item[0]
        url = item[1]
        kind = item[2] if len(item) > 2 else "html"
        slice_key = slug
        if already_ok(layer, sid, slice_key):
            continue
        ext = ".pdf" if kind == "pdf" else ".html"
        dest = raw_root / f"{slug}{ext}"
        try:
            n, sha = fetch_to(client, url, dest)
            if n < 500:
                record_slice(layer, sid, slice_key, "fail",
                             url=url, error=f"size={n} suspect")
                continue
            record_slice(layer, sid, slice_key, "ok",
                         url=url, bytes=n, sha16=sha, kind=kind)
            row = {"source_id": sid, "slug": slug, "kind": kind,
                   "path": str(dest.relative_to(SCENARIO_ROOT)),
                   "url": url, "bytes": n, "sha16": sha}
            if extra_meta:
                row.update(extra_meta)
            if len(item) > 3 and sid == "grid_events":
                row.update({
                    "state_fips": item[3],
                    "event_start_date": item[4],
                    "event_end_date": item[5],
                })
            docs_added.append(row)
        except Exception as exc:
            record_slice(layer, sid, slice_key, "fail",
                         url=url, error=str(exc)[:200])
            log_decision("bootstrap", sid, "slice_skip", f"{slug}: {exc}")
    log_bootstrap(sid, "ok" if docs_added else "fail", docs=len(docs_added))
    return {"docs_added": docs_added}


def write_dim_document(all_rows: list[dict]) -> int:
    if not all_rows:
        return 0
    df = pd.DataFrame(all_rows)
    df["document_pk"] = df.apply(
        lambda r: hashlib.sha1(f"{r['source_id']}|{r['url']}|{r.get('year', '')}".encode()).hexdigest()[:12],
        axis=1,
    )
    out_root = tables_dir("regulation", "_dim_document")
    out_root.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_root / "dim_document.csv", index=False)
    df.to_parquet(out_root / "dim_document.parquet", compression="zstd", index=False)
    return len(df)


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_power_sector"}
    all_docs: list[dict] = []

    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        print("\n--- eia_form_instructions ---")
        r = run_eia_form_instructions(client)
        all_docs.extend(r["docs_added"])

        print("\n--- epa_camd_qa_docs ---")
        r = run_html_or_pdf(client, "regulation", "epa_camd_qa_docs",
                            [(s, u, "html") for s, u in EPA_CAMD_QA_URLS])
        all_docs.extend(r["docs_added"])

        print("\n--- policy_actions ---")
        r = run_html_or_pdf(client, "regulation", "policy_actions", POLICY_DOCS)
        all_docs.extend(r["docs_added"])

        print("\n--- grid_events ---")
        r = run_html_or_pdf(client, "events", "grid_events", GRID_EVENT_DOCS)
        all_docs.extend(r["docs_added"])

    n_dim = write_dim_document(all_docs)
    print(f"\ndocuments inventory: {n_dim} rows -> dim_document")
    log_bootstrap("documents_layer_summary", "ok",
                  total_docs=n_dim,
                  by_source={r["source_id"]: 1 for r in all_docs})


if __name__ == "__main__":
    main()
