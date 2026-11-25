from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATASETS = ROOT / "output" / "datasets"
DOCUMENTS = ROOT / "output" / "documents"

DECISIONS = ROOT / "output" / "summary" / "decisions.jsonl"


def log(msg: str) -> None:
    print(f"[normalize] {msg}")


def move_ecfr_xml() -> None:
    src = DATASETS / "regulation" / "ecfr_12cfr"
    dst = DOCUMENTS / "regulation" / "ecfr_12cfr"
    dst.mkdir(parents=True, exist_ok=True)
    n = 0
    for xml in src.glob("*.xml"):
        target = dst / xml.name
        shutil.move(str(xml), str(target))
        n += 1
    log(f"moved {n} eCFR XML files from datasets/ → documents/")


def build_fact_federal_register_notice() -> None:
    src = DATASETS / "regulation" / "cfpb_rules_fr" / "index.jsonl"
    if not src.exists():
        log("cfpb_rules_fr/index.jsonl missing — skipping FR fact build")
        return
    rows = []
    with src.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            cfr_refs = rec.get("cfr_references") or []
            cfr_pairs = [
                f"{r.get('title','')}-{r.get('part','')}" for r in cfr_refs if r
            ]
            rows.append({
                "document_number": rec.get("document_number"),
                "title": rec.get("title"),
                "type": rec.get("type"),
                "publication_date": rec.get("publication_date"),
                "effective_on": rec.get("effective_on"),
                "agency_names": ";".join(rec.get("agency_names") or []),
                "cfr_references": ";".join(cfr_pairs),
                "abstract": rec.get("abstract"),
                "pdf_url": rec.get("pdf_url"),
                "html_url": rec.get("html_url"),
                "json_url": rec.get("json_url"),
            })
    df = pd.DataFrame(rows)
    out = DATASETS / "regulation" / "fact_federal_register_notice.parquet"
    df.to_parquet(out, compression="zstd", index=False)
    out_csv = DATASETS / "regulation" / "fact_federal_register_notice.csv"
    df.to_csv(out_csv, index=False)
    log(f"built fact_federal_register_notice: {len(df)} rows → {out.name} + .csv")
    move_dst = DOCUMENTS / "regulation" / "cfpb_rules_fr"
    move_dst.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(move_dst / "_fetch_index.jsonl"))


def build_fact_fed_enforcement() -> None:
    src = DATASETS / "enforcement_action" / "fed_enforcement" / "enforcementactions.csv"
    if not src.exists():
        log("fed_enforcement/enforcementactions.csv missing — skipping")
        return
    df = pd.read_csv(src, dtype=str, keep_default_na=False)
    df = df.rename(columns={
        "Effective Date": "effective_date",
        "Termination Date": "termination_date",
        "Individual": "individual_name",
        "Individual Affiliation": "individual_affiliation",
        "Banking Organization": "banking_organization",
        "Action": "action_type",
        "URL": "press_release_url",
        "Name": "press_release_name",
        "Note": "note",
    })
    df["effective_date"] = df["effective_date"].fillna("")
    df_in_window = df[(df["effective_date"] >= "2018-01-01") & (df["effective_date"] <= "2026-04-30")].copy()
    out = DATASETS / "enforcement_action" / "fact_fed_enforcement_action.csv"
    df_in_window.to_csv(out, index=False)
    log(f"built fact_fed_enforcement_action: {len(df_in_window)} rows (in window) of {len(df)} total → {out.name}")
    fed_dir = DATASETS / "enforcement_action" / "fed_enforcement"
    move_dst = DOCUMENTS / "enforcement_action" / "fed_enforcement"
    move_dst.mkdir(parents=True, exist_ok=True)
    for f in fed_dir.glob("*"):
        if f.suffix in {".csv", ".json", ".jsonl"}:
            shutil.move(str(f), str(move_dst / f"_fetch_{f.name}"))
    if fed_dir.exists() and not any(fed_dir.iterdir()):
        fed_dir.rmdir()


def build_fact_occ_enforcement() -> None:
    src = DATASETS / "enforcement_action" / "occ_enforcement" / "eas_actions.json"
    if not src.exists():
        log("occ_enforcement/eas_actions.json missing — skipping")
        return
    with src.open("r", encoding="utf-8") as f:
        actions = json.load(f)
    rows = []
    for a in actions:
        rows.append({
            "document_number": a.get("DocumentNumber"),
            "docket_number": a.get("DocketNumber"),
            "company_name": a.get("CompanyName"),
            "bank_name": a.get("BankName"),
            "charter_number": a.get("CharterNumber"),
            "city_name": a.get("CityName"),
            "state_abbreviation": a.get("StateAbbreviation"),
            "state_name": a.get("StateName"),
            "enforcement_type_code": a.get("EnforcementTypeCode"),
            "enforcement_type_desc": a.get("EnforcementTypeDescription"),
            "enforcement_inst_iap_type": a.get("EnforcementInstIAPType"),
            "first_name": a.get("FirstName"),
            "last_name": a.get("LastName"),
            "complete_date": (a.get("CompleteDate") or "")[:10] or None,
            "termination_date": (a.get("TerminationDate") or "")[:10] or None,
            "offense_date": (a.get("OffenseDate") or "")[:10] or None,
            "expiration_date": (a.get("ExpirationDate") or "")[:10] or None,
            "termination_document_number": a.get("TerminationDocumentNumber"),
            "amount": a.get("Amount"),
            "has_pdf": a.get("HasPdf"),
            "has_termination_pdf": a.get("HasTerminationPdf"),
            "subject_matter_associations": a.get("SubjectMatterAssociations"),
        })
    df = pd.DataFrame(rows)
    df["complete_date"] = df["complete_date"].fillna("")
    in_window = df[(df["complete_date"] >= "2018-01-01") & (df["complete_date"] <= "2026-04-30")].copy()
    out = DATASETS / "enforcement_action" / "fact_occ_enforcement_action.parquet"
    in_window.to_parquet(out, compression="zstd", index=False)
    log(f"built fact_occ_enforcement_action: {len(in_window)} rows (in window) of {len(df)} total → {out.name}")
    occ_dir = DATASETS / "enforcement_action" / "occ_enforcement"
    move_dst = DOCUMENTS / "enforcement_action" / "occ_enforcement"
    move_dst.mkdir(parents=True, exist_ok=True)
    for f in occ_dir.glob("*.json"):
        shutil.move(str(f), str(move_dst / f"_fetch_{f.name}"))
    if occ_dir.exists() and not any(occ_dir.iterdir()):
        occ_dir.rmdir()


def build_fact_cfpb_enforcement() -> None:
    doc_dir = DOCUMENTS / "enforcement_action" / "cfpb_enforcement"
    if not doc_dir.exists():
        log("cfpb_enforcement documents/ missing — skipping")
        return
    rows = []
    for html_file in doc_dir.glob("*.html"):
        slug = html_file.stem
        slug_pdfs = list((doc_dir / slug).glob("*.pdf")) if (doc_dir / slug).is_dir() else []
        rows.append({
            "action_id": slug,
            "slug": slug,
            "html_url": f"https://www.consumerfinance.gov/enforcement/actions/{slug}/",
            "html_path": str(html_file.relative_to(ROOT)),
            "pdf_count": len(slug_pdfs),
            "pdf_paths": ";".join(str(p.relative_to(ROOT)) for p in slug_pdfs),
        })
    df = pd.DataFrame(rows).sort_values("action_id").reset_index(drop=True)
    out = DATASETS / "enforcement_action" / "fact_cfpb_enforcement_action.parquet"
    df.to_parquet(out, compression="zstd", index=False)
    out_csv = DATASETS / "enforcement_action" / "fact_cfpb_enforcement_action.csv"
    df.to_csv(out_csv, index=False)
    log(f"built fact_cfpb_enforcement_action: {len(df)} rows (slug-level, doc-pointer) → {out.name} + .csv")
    src_dir = DATASETS / "enforcement_action" / "cfpb_enforcement"
    if src_dir.exists():
        for f in src_dir.glob("*"):
            if f.suffix in {".jsonl", ".json"} and f.stat().st_size == 0:
                f.unlink()
        if not any(src_dir.iterdir()):
            src_dir.rmdir()


def relocate_fdic_enforcement_artifacts() -> None:
    src_dir = DATASETS / "enforcement_action" / "fdic_enforcement"
    if not src_dir.exists():
        return
    move_dst = DOCUMENTS / "enforcement_action" / "fdic_enforcement"
    move_dst.mkdir(parents=True, exist_ok=True)
    for f in src_dir.glob("*"):
        shutil.move(str(f), str(move_dst / f"_fallback_ladder_{f.name}"))
    if src_dir.exists() and not any(src_dir.iterdir()):
        src_dir.rmdir()
    log("relocated fdic_enforcement fallback-ladder candidate JSON to documents/")


def relocate_credit_card_search_results() -> None:
    src_dir = DATASETS / "judicial_opinion" / "credit_card_late_fee_litigation"
    if not src_dir.exists():
        return
    move_dst = DOCUMENTS / "judicial_opinion" / "credit_card_late_fee_litigation"
    move_dst.mkdir(parents=True, exist_ok=True)
    for f in src_dir.glob("*.json"):
        shutil.move(str(f), str(move_dst / f"_fetch_{f.name}"))
    if src_dir.exists() and not any(src_dir.iterdir()):
        src_dir.rmdir()
    log("relocated credit_card_late_fee search metadata to documents/")


def remove_empty_subdirs() -> None:
    removed = 0
    for path in sorted(DATASETS.rglob("*"), key=lambda p: -len(p.parts)):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
            removed += 1
    log(f"removed {removed} empty sub-directories")


def main() -> None:
    log("=== normalize_datasets START ===")
    move_ecfr_xml()
    build_fact_federal_register_notice()
    build_fact_fed_enforcement()
    build_fact_occ_enforcement()
    build_fact_cfpb_enforcement()
    relocate_fdic_enforcement_artifacts()
    relocate_credit_card_search_results()
    remove_empty_subdirs()
    log("=== normalize_datasets DONE ===")


if __name__ == "__main__":
    main()
