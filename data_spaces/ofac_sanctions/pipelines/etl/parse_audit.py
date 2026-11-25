from __future__ import annotations
import csv
import json
import random
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SQLITE = ROOT / "output" / "sqlite" / "ofac_sanctions.sqlite"
SDN_XML = ROOT / "output" / "datasets" / "sdn_designation" / "raw" / "ofac_sdn_list" / "sdn_advanced.xml"
CONS_XML = ROOT / "output" / "datasets" / "consolidated_designation" / "raw" / "ofac_consolidated_list" / "cons_advanced.xml"
ECFR_XML_DIR = ROOT / "output" / "datasets" / "regulation_text" / "raw" / "ecfr_31_chapter_v"
EO_JSON_DIR = ROOT / "output" / "datasets" / "executive_authority" / "raw" / "whitehouse_executive_orders"

SEED = 0
SAMPLE_N = 50
EMPTINESS_FLAG = 0.99
WARN_RATE = 0.01

EXPECTED_EMPTY_COLUMNS: list[tuple[str, str, str, str]] = [
    ("fact_enforcement_settlement", "statutory_max_usd",
     "hook7_pdf_only", "only stated in per-case settlement PDF body (Hook 7)"),
    ("fact_enforcement_settlement", "aggregate_value_apparent_usd",
     "hook7_pdf_only", "only stated in per-case settlement PDF body (Hook 7)"),
    ("fact_enforcement_settlement", "voluntary_self_disclosure",
     "hook7_pdf_only", "only stated in per-case settlement PDF body (Hook 7)"),
    ("fact_enforcement_settlement", "egregious",
     "hook7_pdf_only", "only stated in per-case settlement PDF body (Hook 7)"),
    ("dim_entity", "first_seen_date",
     "designed_empty", "requires name→entity_uid resolution across time windows (Hooks 8+9)"),
    ("fact_general_license_event", "superseded_by",
     "designed_empty", "NULL by definition for active / current-revision GLs"),
    ("fact_recent_action", "press_release_path",
     "designed_empty", "only a partial subset of actions had press-release HTML captured"),
    ("fact_consolidated_entity", "title",
     "designed_empty", "many non-SDN entities (sectoral/13599/FSE) have no title upstream"),
    ("fact_enforcement_settlement", "respondent_country",
     "designed_empty", "not consistently surfaced on per-year landing pages"),
    ("fact_faq", "release_date",
     "designed_empty", "OFAC FAQ page has no per-FAQ publication/issue date field in HTML"),
    ("fact_enforcement_settlement", "programs_raw",
     "designed_empty", "program citations only appear in per-case PDFs (Hook 7), not landing pages"),
]

_EXPECTED_EMPTY_SET: set[tuple[str, str]] = {(t, c) for t, c, _, _ in EXPECTED_EMPTY_COLUMNS}

random.seed(SEED)


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag

def _iter_local(elem: ET.Element, local: str):
    for e in elem.iter():
        if _strip_ns(e.tag) == local:
            yield e

def _findtext_local(elem: ET.Element, local: str) -> str:
    for c in elem:
        if _strip_ns(c.tag) == local:
            return (c.text or "").strip()
    return ""

def parse_sdn_xml(path: Path) -> dict[str, ET.Element]:
    tree = ET.parse(path)
    root = tree.getroot()
    out = {}
    for entity in _iter_local(root, "entity"):
        eid = entity.get("id")
        if eid:
            out[eid] = entity
    return out

def get_addr_parts(entity: ET.Element, address_uid: str) -> dict[str, str] | None:
    for addr in _iter_local(entity, "address"):
        if addr.get("id") != address_uid:
            continue
        country = _findtext_local(addr, "country")
        primary = None
        for t in _iter_local(addr, "translation"):
            if _findtext_local(t, "isPrimary").lower() == "true":
                primary = t; break
        primary = primary or next(_iter_local(addr, "translation"), None)
        parts = {"city": "", "state_province": "", "address_line": "", "postal_code": ""}
        if primary is not None:
            for ap in _iter_local(primary, "addressPart"):
                tp = _findtext_local(ap, "type").upper()
                val = _findtext_local(ap, "value")
                if tp == "CITY": parts["city"] = val
                elif tp == "STATE/PROVINCE": parts["state_province"] = val
                elif tp.startswith("ADDRESS") or "STREET" in tp or tp == "REGION":
                    parts["address_line"] = (parts["address_line"] + " " + val).strip()
                elif "POSTAL" in tp or tp == "ZIP": parts["postal_code"] = val
        return {**parts, "country_iso": country}
    return None

def get_alias(entity: ET.Element, alias_uid: str) -> dict[str, str] | None:
    return None

def get_id_doc(entity: ET.Element, doc_uid: str) -> dict[str, str] | None:
    for d in _iter_local(entity, "identityDocument"):
        if d.get("id") != doc_uid: continue
        return {
            "doc_value": _findtext_local(d, "documentNumber"),
            "issuing_country_iso": _findtext_local(d, "issuingCountry"),
        }
    return None


def emptiness_rates(con: sqlite3.Connection, table: str) -> dict[str, float]:
    cur = con.execute(f"SELECT * FROM {table} LIMIT 1")
    cols = [c[0] for c in cur.description]
    n = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    if n == 0:
        return {c: 0.0 for c in cols}
    rates = {}
    for c in cols:
        empty = con.execute(
            f"SELECT COUNT(*) FROM {table} WHERE {c} IS NULL OR CAST({c} AS TEXT)=''"
        ).fetchone()[0]
        rates[c] = empty / n
    return rates

def _norm(s: str) -> str:
    return re.sub(r"[\s,]+", " ", (s or "").strip()).strip()

def audit_sdn_addresses(con: sqlite3.Connection, sdn_idx) -> dict:
    rows = con.execute(
        "SELECT entity_uid, address_uid, address_line, city, state_province, postal_code, country_iso "
        "FROM fact_sdn_address ORDER BY entity_uid, address_uid"
    ).fetchall()
    sample = random.sample(rows, min(SAMPLE_N, len(rows)))
    mism = 0
    detail = []
    for eu, au, al, ci, sp, pc, co in sample:
        ent = sdn_idx.get(eu)
        if ent is None:
            mism += 1
            detail.append({"pk": (eu, au), "issue": "entity_uid not in raw XML"})
            continue
        raw = get_addr_parts(ent, au)
        if raw is None:
            mism += 1
            detail.append({"pk": (eu, au), "issue": "address_uid not found in entity"})
            continue
        for fld, parsed_v, raw_v in [
            ("address_line", al, raw["address_line"]),
            ("city", ci, raw["city"]),
            ("state_province", sp, raw["state_province"]),
            ("postal_code", pc, raw["postal_code"]),
            ("country_iso", co, raw["country_iso"]),
        ]:
            if fld == "address_line":
                if _norm(parsed_v) != _norm(raw_v):
                    mism += 1
                    detail.append({"pk": (eu, au), "field": fld, "parsed": parsed_v, "raw": raw_v})
                continue
            if (parsed_v or "").strip() != (raw_v or "").strip():
                mism += 1
                detail.append({
                    "pk": (eu, au), "field": fld,
                    "parsed": parsed_v, "raw": raw_v,
                })
    return {"sampled": len(sample), "mismatches": mism, "detail": detail[:10]}

def audit_sdn_id_docs(con: sqlite3.Connection, sdn_idx) -> dict:
    rows = con.execute(
        "SELECT entity_uid, doc_uid, doc_value, issuing_country_iso FROM fact_sdn_id_document "
        "WHERE doc_uid GLOB '[0-9]*' ORDER BY entity_uid, doc_uid"
    ).fetchall()
    sample = random.sample(rows, min(SAMPLE_N, len(rows)))
    mism = 0
    detail = []
    found = 0
    for eu, du, dv, ic in sample:
        ent = sdn_idx.get(eu)
        if ent is None:
            mism += 1
            detail.append({"pk": (eu, du), "issue": "entity not in raw"})
            continue
        raw = get_id_doc(ent, du)
        if raw is None:
            continue
        found += 1
        if (dv or "").strip() != (raw["doc_value"] or "").strip():
            mism += 1
            detail.append({"pk": (eu, du), "field": "doc_value", "parsed": dv, "raw": raw["doc_value"]})
        if (ic or "").strip() != (raw["issuing_country_iso"] or "").strip():
            mism += 1
            detail.append({"pk": (eu, du), "field": "issuing_country_iso", "parsed": ic, "raw": raw["issuing_country_iso"]})
    return {"sampled": len(sample), "matched_in_raw": found, "mismatches": mism, "detail": detail[:10]}

def audit_sdn_aliases_count(con: sqlite3.Connection, sdn_idx) -> dict:
    sample_eu = [r[0] for r in con.execute(
        "SELECT DISTINCT entity_uid FROM fact_sdn_alias ORDER BY entity_uid"
    ).fetchall()]
    sample_eu = random.sample(sample_eu, min(SAMPLE_N, len(sample_eu)))
    mism = 0
    detail = []
    for eu in sample_eu:
        ent = sdn_idx.get(eu)
        if ent is None:
            mism += 1; detail.append({"entity_uid": eu, "issue": "not in raw"}); continue
        raw_names = list(_iter_local(ent, "name"))
        raw_translation_count = 0
        for nm in raw_names:
            for t in _iter_local(nm, "translation"):
                raw_translation_count += 1
        parsed_count = con.execute(
            "SELECT COUNT(*) FROM fact_sdn_alias WHERE entity_uid=?", (eu,)
        ).fetchone()[0]
        if parsed_count > raw_translation_count + 5:
            mism += 1
            detail.append({"entity_uid": eu, "parsed": parsed_count, "raw_translations": raw_translation_count})
    return {"sampled": len(sample_eu), "mismatches": mism, "detail": detail[:10]}

def audit_sdn_program_designation(con, sdn_idx) -> dict:
    rows = con.execute(
        "SELECT entity_uid, program_code FROM fact_sdn_program_designation ORDER BY entity_uid"
    ).fetchall()
    eus = list({r[0] for r in rows})
    sample_eu = random.sample(eus, min(SAMPLE_N, len(eus)))
    mism = 0; detail = []
    for eu in sample_eu:
        ent = sdn_idx.get(eu)
        if ent is None:
            mism += 1; continue
        raw_progs = set()
        for sl in _iter_local(ent, "sanctionsProgram"):
            txt = (sl.text or "").strip()
            if txt: raw_progs.add(txt)
        parsed_progs = {r[0] for r in con.execute(
            "SELECT program_code FROM fact_sdn_program_designation WHERE entity_uid=?", (eu,)
        ).fetchall()}
        if parsed_progs and not (parsed_progs & raw_progs) and raw_progs:
            mism += 1
            detail.append({"entity_uid": eu, "parsed": list(parsed_progs)[:3], "raw": list(raw_progs)[:3]})
    return {"sampled": len(sample_eu), "mismatches": mism, "detail": detail[:10]}


def main():
    print(f"[parse_audit] seed={SEED} N={SAMPLE_N}")
    con = sqlite3.connect(SQLITE)
    con.row_factory = sqlite3.Row

    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()]
    emptiness = {t: emptiness_rates(con, t) for t in tables}
    expected_empty_meta: dict[tuple[str,str], tuple[str,str]] = {
        (t, c): (tag, expl) for t, c, tag, expl in EXPECTED_EMPTY_COLUMNS
    }
    flagged = []
    for t, rates in emptiness.items():
        for col, r in rates.items():
            if r >= EMPTINESS_FLAG:
                entry: dict = {"table": t, "column": col, "empty_rate": round(r, 4)}
                if (t, col) in expected_empty_meta:
                    tag, expl = expected_empty_meta[(t, col)]
                    entry["expected_empty"] = True
                    entry["reason_tag"] = tag
                    entry["explanation"] = expl
                flagged.append(entry)

    print("[parse_audit] indexing SDN XML…")
    sdn_idx = parse_sdn_xml(SDN_XML)
    print(f"[parse_audit] SDN entities indexed: {len(sdn_idx)}")

    audits = {
        "fact_sdn_address":              audit_sdn_addresses(con, sdn_idx),
        "fact_sdn_id_document":          audit_sdn_id_docs(con, sdn_idx),
        "fact_sdn_alias":                audit_sdn_aliases_count(con, sdn_idx),
        "fact_sdn_program_designation":  audit_sdn_program_designation(con, sdn_idx),
    }

    skipped = {
        "fact_recent_action":           "raw is HTML — parsed table is derived index, not structural projection",
        "bridge_recent_action_program": "raw is HTML — derived",
        "fact_enforcement_settlement":  "raw is HTML — derived",
        "fact_general_license_event":   "raw is HTML — derived",
        "dim_general_license":          "raw is HTML — derived",
        "fact_faq":                     "raw is HTML — derived",
        "bridge_faq_program":           "raw is HTML — derived",
        "dim_executive_order":          "raw is FederalRegister JSON, ~60 rows; visual inspection is sufficient",
        "bridge_eo_program":            "derived from text scan of EO body",
        "fact_cfr_section":             "raw is eCFR XML — not_applicable in this audit (future)",
        "dim_cfr_part":                 "derived from fact_cfr_section",
        "bridge_cfr_part_program":      "derived",
    }

    table_results = {}
    for name, a in audits.items():
        sampled = a["sampled"]
        mism = a["mismatches"]
        rate = mism / sampled if sampled else 0
        if rate == 0:
            res = "PASS"
        elif rate <= WARN_RATE:
            res = "WARN"
        else:
            res = "FAIL"
        table_results[name] = {"result": res, "rate": round(rate, 4), **a}

    unexpected_flagged = [f for f in flagged if not f.get("expected_empty")]
    if any(v["result"] == "FAIL" for v in table_results.values()):
        gate = "FAIL"
    elif unexpected_flagged or any(v["result"] == "WARN" for v in table_results.values()):
        gate = "WARN"
    else:
        gate = "PASS"

    out_json = {
        "scenario_id": "ofac_sanctions",
        "audit_run_at": "2026-04-30",
        "seed": SEED,
        "sample_n": SAMPLE_N,
        "gate_result": gate,
        "audits": table_results,
        "skipped": skipped,
        "flagged_empty_columns": flagged,
        "unexpected_flagged_count": len(unexpected_flagged),
        "expected_empty_columns": [
            {"table": t, "column": c, "reason_tag": tag, "explanation": expl}
            for t, c, tag, expl in EXPECTED_EMPTY_COLUMNS
        ],
        "emptiness_summary": {
            t: {c: round(r, 3) for c, r in rates.items() if r > 0.01}
            for t, rates in emptiness.items()
        },
    }
    out_path = ROOT / "output" / "summary" / "parse_audit.json"
    out_path.write_text(json.dumps(out_json, indent=2, ensure_ascii=False))
    print(f"[parse_audit] wrote {out_path}")
    print(f"[parse_audit] gate: {gate}")
    print(f"[parse_audit] flagged columns (≥{int(EMPTINESS_FLAG*100)}% empty): {len(flagged)} total, {len(unexpected_flagged)} unexpected")
    for f in flagged:
        tag = f"[{f['reason_tag']}]" if f.get("expected_empty") else "[UNEXPECTED]"
        print(f"   {tag} {f['table']}.{f['column']} = {f['empty_rate']:.0%}")
    return out_json

if __name__ == "__main__":
    main()
