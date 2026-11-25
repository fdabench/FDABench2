from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATASETS = ROOT / "output" / "datasets"
DOCUMENTS = ROOT / "output" / "documents"


def log(msg: str) -> None:
    print(f"[pointer_facts] {msg}")


def _rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def build_fact_ny_dfs_action() -> None:
    src_dir = DOCUMENTS / "enforcement_action" / "ny_dfs_actions"
    if not src_dir.exists():
        return
    rows = []
    for html_file in sorted(src_dir.glob("*.html")):
        slug = html_file.stem
        m = re.match(r"pr(\d{4})(\d{2})(\d{2})", slug)
        issued_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
        slug_subdir = src_dir / slug
        attached_pdfs = list(slug_subdir.glob("*.pdf")) if slug_subdir.is_dir() else []
        rows.append({
            "dfs_action_id": slug,
            "issued_date": issued_date,
            "html_url": f"https://www.dfs.ny.gov/reports_and_publications/press_releases/{slug}",
            "html_path": _rel(html_file),
            "attached_pdf_count": len(attached_pdfs),
            "attached_pdf_paths": ";".join(_rel(p) for p in attached_pdfs),
        })
    df = pd.DataFrame(rows).sort_values("issued_date", na_position="last")
    out = DATASETS / "enforcement_action" / "fact_ny_dfs_action.csv"
    df.to_csv(out, index=False)
    log(f"fact_ny_dfs_action: {len(df)} rows → {out.name}")


def build_fact_judicial_opinion() -> None:
    rows = []
    scotus_dir = DOCUMENTS / "judicial_opinion" / "scotus_cfpb_v_cfsa"
    if scotus_dir.exists():
        for pdf in sorted(scotus_dir.glob("*.pdf")):
            slug = pdf.stem
            rows.append({
                "case_number": "22-448" if "22-448" in slug else ("21-50826" if "21-50826" in slug else slug),
                "docket_number": slug,
                "court": "SCOTUS" if "scotus" in slug.lower() else ("5th Cir" if "5th_cir" in slug.lower() else "unknown"),
                "decided_date": "2024-05-16" if "scotus" in slug.lower() else None,
                "subject": "CFPB v. CFSA (CFPB funding structure)",
                "pdf_path": _rel(pdf),
            })
    cc_dir = DOCUMENTS / "judicial_opinion" / "credit_card_late_fee_litigation"
    if cc_dir.exists():
        for pdf in sorted(cc_dir.glob("*.pdf")):
            slug = pdf.stem
            rows.append({
                "case_number": "4:24-cv-00213" if "00213" in slug else slug,
                "docket_number": slug,
                "court": "ND-TX / 5th Cir / SCOTUS (credit-card late-fee)",
                "decided_date": None,
                "subject": "Chamber of Commerce v. CFPB Credit Card Late Fee Rule",
                "pdf_path": _rel(pdf),
            })
    df = pd.DataFrame(rows)
    out = DATASETS / "judicial_opinion" / "fact_judicial_opinion.csv"
    df.to_csv(out, index=False)
    log(f"fact_judicial_opinion: {len(df)} rows → {out.name}")


def build_fact_supervisory_finding() -> None:
    rows = []
    sh_dir = DOCUMENTS / "supervisory_doc" / "cfpb_supervisory_highlights"
    if sh_dir.exists():
        for pdf in sorted(sh_dir.glob("*.pdf")):
            stem = pdf.stem
            yr = re.search(r"(20\d{2})", stem)
            rows.append({
                "publication_id": stem,
                "issue_kind": "supervisory_highlights",
                "publication_year": yr.group(1) if yr else None,
                "source_id": "cfpb_supervisory_highlights",
                "pdf_path": _rel(pdf),
            })
    ao_dir = DOCUMENTS / "supervisory_doc" / "cfpb_advisory_opinions"
    if ao_dir.exists():
        for pdf in sorted(ao_dir.glob("*.pdf")):
            stem = pdf.stem
            yr = re.search(r"(20\d{2})", stem)
            rows.append({
                "publication_id": stem,
                "issue_kind": "advisory_opinion_or_circular",
                "publication_year": yr.group(1) if yr else None,
                "source_id": "cfpb_advisory_opinions",
                "pdf_path": _rel(pdf),
            })
    df = pd.DataFrame(rows)
    out = DATASETS / "supervisory_doc" / "fact_supervisory_finding.csv"
    df.to_csv(out, index=False)
    log(f"fact_supervisory_finding: {len(df)} rows (supervisory_highlights + advisory) → {out.name}")


def build_fact_examiner_manual_section() -> None:
    src_dir = DOCUMENTS / "fdic_consumer_compliance_manual" / "html"
    if not src_dir.exists():
        src_dir = DOCUMENTS / "supervisory_doc" / "fdic_consumer_compliance_manual"
    if not src_dir.exists():
        return
    rows = []
    for html_file in sorted(src_dir.rglob("*.html")):
        stem = html_file.stem
        rows.append({
            "manual_section_id": stem,
            "section_label": stem.replace("_", " ").replace("-", " "),
            "source_id": "fdic_consumer_compliance_manual",
            "html_path": _rel(html_file),
        })
    df = pd.DataFrame(rows)
    out = DATASETS / "supervisory_doc" / "fact_examiner_manual_section.csv"
    df.to_csv(out, index=False)
    log(f"fact_examiner_manual_section: {len(df)} rows → {out.name}")


def build_dim_regulation_version() -> None:
    src_dir = DOCUMENTS / "regulation" / "ecfr_12cfr"
    if not src_dir.exists():
        return
    rows = []
    for xml in sorted(src_dir.glob("*.xml")):
        m = re.match(r"title-(\d+)_part-(\d+)_eff-(\d{4}-\d{2}-\d{2})\.xml", xml.name)
        if not m:
            continue
        title, part, eff = m.group(1), m.group(2), m.group(3)
        rows.append({
            "cfr_title": title,
            "cfr_part": part,
            "effective_from": eff,
            "xml_path": _rel(xml),
            "ecfr_url": f"https://www.ecfr.gov/api/versioner/v1/full/{eff}/title-{title}.xml?part={part}",
        })
    df = pd.DataFrame(rows).sort_values(["cfr_part", "effective_from"])
    out = DATASETS / "regulation" / "dim_regulation_version.csv"
    df.to_csv(out, index=False)
    log(f"dim_regulation_version: {len(df)} rows → {out.name}")


def main() -> None:
    log("=== build_document_pointer_facts START ===")
    build_fact_ny_dfs_action()
    build_fact_judicial_opinion()
    build_fact_supervisory_finding()
    build_fact_examiner_manual_section()
    build_dim_regulation_version()
    log("=== build_document_pointer_facts DONE ===")


if __name__ == "__main__":
    main()
