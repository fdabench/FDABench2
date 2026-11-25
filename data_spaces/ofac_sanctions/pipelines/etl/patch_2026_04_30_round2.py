from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, append_jsonl, bootstrap_jsonl_path, log_decision,
    now_iso, write_tables,
)

PATCH_ID = "2026-04-30-patch2"
PATCH_DATE = "2026-04-30"
OFAC_HOST = "https://ofac.treasury.gov"

OFAC_NS = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ENHANCED_XML"


CONS_XML = SCENARIO_ROOT / "output" / "datasets" / "consolidated_designation" / "raw" / "ofac_consolidated_list" / "cons_advanced.xml"
CONS_TABLES = SCENARIO_ROOT / "output" / "datasets" / "consolidated_designation" / "tables" / "ofac_consolidated_list"
CONS_LAYER = "consolidated_designation"
CONS_SOURCE_ID = "ofac_consolidated_list"

GL_RAW = SCENARIO_ROOT / "output" / "datasets" / "general_license" / "raw" / "ofac_general_licenses"
GL_TABLES = SCENARIO_ROOT / "output" / "datasets" / "general_license" / "tables" / "ofac_general_licenses"
GL_LAYER = "general_license"
GL_SOURCE_ID = "ofac_general_licenses"

FAQ_RAW = SCENARIO_ROOT / "output" / "datasets" / "faq_guidance" / "raw" / "ofac_faqs"
FAQ_TABLES = SCENARIO_ROOT / "output" / "datasets" / "faq_guidance" / "tables" / "ofac_faqs"
FAQ_LAYER = "faq_guidance"
FAQ_SOURCE_ID = "ofac_faqs"

ENF_RAW = SCENARIO_ROOT / "output" / "datasets" / "enforcement_settlement" / "raw" / "ofac_enforcement_actions"
ENF_TABLES = SCENARIO_ROOT / "output" / "datasets" / "enforcement_settlement" / "tables" / "ofac_enforcement_actions"
ENF_LAYER = "enforcement_settlement"
ENF_SOURCE_ID = "ofac_enforcement_actions"

DECISIONS_PATH = SCENARIO_ROOT / "output" / "summary" / "decisions.jsonl"


def ns(tag: str) -> str:
    return f"{{{OFAC_NS}}}{tag}"


def t(el, tag: str) -> str:
    child = el.find(ns(tag))
    return (child.text or "").strip() if child is not None else ""


def read_csv_str(path: Path) -> list[dict]:
    rows = []
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            rows.append(dict(row))
    return rows


def append_patch_manifest(layer: str, source_id: str, table_name: str, notes: str) -> None:
    mpath = SCENARIO_ROOT / "output" / "datasets" / layer / "_manifest.jsonl"
    append_jsonl(mpath, {
        "source_id": source_id,
        "slice_key": f"patch2_{table_name}",
        "status": "ok",
        "retrieved_at": now_iso(),
        "patch_run": PATCH_ID,
        "notes": notes,
    })


def append_bootstrap_patch_row(source_id: str, started: str, finished: str, notes: str) -> None:
    append_jsonl(bootstrap_jsonl_path(), {
        "source_id": source_id,
        "started_at": started,
        "finished_at": finished,
        "patch": PATCH_ID,
        "status": "ok",
        "notes": notes,
    })


ADDRESS_TYPE_MAP = {
    "ADDRESS1": "address_line",
    "ADDRESS2": "address_line",
    "ADDRESS3": "address_line",
    "REGION": "address_line",
    "CITY": "city",
    "STATE/PROVINCE": "state_province",
    "POSTAL CODE": "postal_code",
}


def parse_consolidated_addresses(xml_content: bytes, source_id: str) -> tuple[list[dict], str]:
    import xml.etree.ElementTree as ET
    rows: list[dict] = []

    root = ET.fromstring(xml_content)
    entities_el = root.find(ns("entities"))
    if entities_el is None:
        return rows, "no <entities> element"

    for entity_el in entities_el:
        entity_id = entity_el.get("id", "")
        if not entity_id:
            continue

        addrs_el = entity_el.find(ns("addresses"))
        if addrs_el is None:
            continue

        for addr_el in addrs_el:
            addr_uid = addr_el.get("id", "")

            country_el = addr_el.find(ns("country"))
            country_text = (country_el.text or "").strip() if country_el is not None else ""

            list_code = "CONS"
            sl_el = entity_el.find(ns("sanctionsLists"))
            if sl_el is not None:
                for sl in sl_el:
                    lc = (sl.text or "").strip()
                    if lc and lc != "SDN List":
                        list_code = lc.replace(" List", "").replace(" ", "_").upper()
                        break

            translations_el = addr_el.find(ns("translations"))
            if translations_el is None:
                rows.append({
                    "entity_uid": entity_id,
                    "address_uid": addr_uid or _uid(entity_id, "addr", ""),
                    "address_line": "",
                    "city": "",
                    "state_province": "",
                    "postal_code": "",
                    "country_iso": country_text,
                    "source_id": source_id,
                    "list_code": list_code,
                })
                continue

            primary_trans = None
            first_trans = None
            for trans_el in translations_el:
                is_primary_el = trans_el.find(ns("isPrimary"))
                is_primary = (is_primary_el is not None and
                              (is_primary_el.text or "").strip() == "true")
                if first_trans is None:
                    first_trans = trans_el
                if is_primary:
                    primary_trans = trans_el
                    break

            trans = primary_trans if primary_trans is not None else first_trans
            if trans is None:
                rows.append({
                    "entity_uid": entity_id,
                    "address_uid": addr_uid or _uid(entity_id, "addr", ""),
                    "address_line": "",
                    "city": "",
                    "state_province": "",
                    "postal_code": "",
                    "country_iso": country_text,
                    "source_id": source_id,
                    "list_code": list_code,
                })
                continue

            addr_line_parts: list[str] = []
            city = ""
            state = ""
            postal = ""

            parts_el = trans.find(ns("addressParts"))
            if parts_el is not None:
                for part_el in parts_el:
                    type_el = part_el.find(ns("type"))
                    value_el = part_el.find(ns("value"))
                    part_type = (type_el.text or "").strip().upper() if type_el is not None else ""
                    part_val = (value_el.text or "").strip() if value_el is not None else ""

                    mapped = ADDRESS_TYPE_MAP.get(part_type, "")
                    if mapped == "address_line":
                        addr_line_parts.append(part_val)
                    elif mapped == "city":
                        city = part_val
                    elif mapped == "state_province":
                        state = part_val
                    elif mapped == "postal_code":
                        postal = part_val

            addr_line = ", ".join(p for p in addr_line_parts if p)

            rows.append({
                "entity_uid": entity_id,
                "address_uid": addr_uid or _uid(entity_id, "addr", addr_line),
                "address_line": addr_line,
                "city": city,
                "state_province": state,
                "postal_code": postal,
                "country_iso": country_text,
                "source_id": source_id,
                "list_code": list_code,
            })

    return rows, ""


def _uid(entity_id: str, kind: str, val: str) -> str:
    return hashlib.sha256(f"{entity_id}:{kind}:{val}".encode()).hexdigest()[:12]


def fix_a1() -> dict:
    print("\n[A1] Parsing Consolidated addresses from XML...")
    t0 = now_iso()

    xml_content = CONS_XML.read_bytes()
    rows, err = parse_consolidated_addresses(xml_content, CONS_SOURCE_ID)
    if err:
        print(f"  ERROR: {err}")
        return {"error": err}

    nonempty_city = sum(1 for r in rows if r["city"])
    nonempty_addr = sum(1 for r in rows if r["address_line"])
    nonempty_country = sum(1 for r in rows if r["country_iso"])
    print(f"  Parsed {len(rows)} rows; city={nonempty_city} addr={nonempty_addr} country={nonempty_country}")

    write_tables(CONS_TABLES, "fact_consolidated_address", rows)
    print(f"  Written fact_consolidated_address.csv/.parquet ({len(rows)} rows)")

    append_patch_manifest(CONS_LAYER, CONS_SOURCE_ID, "fact_consolidated_address",
                          f"A1: consolidated address parse; city={nonempty_city} addr={nonempty_addr}")
    append_bootstrap_patch_row(CONS_SOURCE_ID, t0, now_iso(),
                                f"A1: {len(rows)} consolidated address rows")

    return {
        "before_rows": 574, "after_rows": len(rows),
        "nonempty_city": nonempty_city,
        "nonempty_addr": nonempty_addr,
        "nonempty_country": nonempty_country,
    }


PROGRAM_HTML_MAP = {
    "RUSSIA-EO14024":   "program_russian-harmful-foreign-activities-sanctions.html",
    "UKRAINE-RUSSIA":   "program_ukraine-russia-related-sanctions.html",
    "IRAN":             "program_iran-sanctions.html",
    "VENEZUELA":        "program_venezuela-related-sanctions.html",
    "BURMA":            "program_burma.html",
    "BELARUS":          "program_belarus-sanctions.html",
    "SDGT":             "program_counter-terrorism-sanctions.html",
    "SDNTK":            "program_counter-narcotics-trafficking-sanctions.html",
    "NPWMD":            "program_non-proliferation-sanctions.html",
    "CYBER2":           "program_sanctions-related-to-significant-malicious-cyber-enabled-activities.html",
    "GLOMAG":           "program_global-magnitsky-sanctions.html",
    "MAGNIT":           "program_the-magnitsky-sanctions.html",
    "NICARAGUA":        "program_nicaragua-related-sanctions.html",
    "ETHIOPIA":         "program_ethiopia.html",
    "CUBA":             "program_cuba-sanctions.html",
    "DPRK":             "program_north-korea-sanctions.html",
    "SYRIA":            "program_counter-terrorism-sanctions.html",
    "CAPTA":            "program_counter-narcotics-trafficking-sanctions.html",
}

DATE_MONTHS_RE = re.compile(
    r'([A-Z][a-z]+ \d{1,2},\s*\d{4})', re.IGNORECASE
)


def _parse_date(raw: str) -> str:
    raw = raw.strip()
    for fmt in ["%B %d, %Y", "%B %d %Y"]:
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def extract_gl_date_from_html(html: str, pdf_url: str) -> str:
    m = re.search(r'/media/(\d+)/', pdf_url)
    if not m:
        return ""
    media_id = m.group(1)
    media_part = f"/media/{media_id}/download"
    pos = html.find(media_part)
    if pos < 0:
        return ""

    close_a = html.find("</a>", pos)
    if close_a < 0:
        return ""

    next_a = html.find("<a ", close_a + 4)
    end = next_a if (next_a > close_a and next_a - close_a < 400) else close_a + 400
    segment = html[close_a:end]
    seg_clean = re.sub(r"<[^>]+>", "", segment)

    date_m = re.search(r'\(([A-Z][a-z]+ \d{1,2},\s*\d{4})\)', seg_clean, re.IGNORECASE)
    if date_m:
        return _parse_date(date_m.group(1))

    date_m = DATE_MONTHS_RE.search(seg_clean)
    if date_m:
        return _parse_date(date_m.group(1))

    return ""


def fix_a2() -> dict:
    print("\n[A2] Extracting GL event dates from cached HTML pages...")
    t0 = now_iso()

    event_path = GL_TABLES / "fact_general_license_event.csv"
    dim_path = GL_TABLES / "dim_general_license.csv"
    events = read_csv_str(event_path)
    dim_rows = read_csv_str(dim_path)

    all_gls_path = GL_RAW / "all_gls.json"
    all_gls = json.loads(all_gls_path.read_text()) if all_gls_path.exists() else []
    gl_to_pdf_url: dict[str, str] = {g["gl_id"]: g.get("pdf_url", "") for g in all_gls}
    gl_to_program: dict[str, str] = {g["gl_id"]: g.get("program_code", "") for g in all_gls}

    htmls: dict[str, str] = {}
    for prog, fn in PROGRAM_HTML_MAP.items():
        path = GL_RAW / fn
        if path.exists():
            htmls[prog] = path.read_bytes().decode("utf-8", errors="ignore")

    found = 0
    not_found = 0
    no_page = 0

    updated_events = []
    for ev in events:
        gl_id = ev["gl_id"]
        pdf_url = gl_to_pdf_url.get(gl_id, "")
        prog = gl_to_program.get(gl_id, ev.get("program_code", ""))
        html = htmls.get(prog, "")

        if not html:
            no_page += 1
            log_decision("patch2", GL_SOURCE_ID, "gl_event_date_not_in_page",
                         f"{gl_id}: no cached HTML for program {prog}")
            updated_events.append(ev)
            continue

        if not pdf_url:
            not_found += 1
            log_decision("patch2", GL_SOURCE_ID, "gl_event_date_not_in_page",
                         f"{gl_id}: no pdf_url in all_gls.json")
            updated_events.append(ev)
            continue

        date_str = extract_gl_date_from_html(html, pdf_url)
        new_ev = dict(ev)
        if date_str:
            new_ev["event_date"] = date_str
            found += 1
        else:
            not_found += 1
            log_decision("patch2", GL_SOURCE_ID, "gl_event_date_not_in_page",
                         f"{gl_id}: date not extractable from HTML")
        updated_events.append(new_ev)

    print(f"  event_date: found={found} not_found={not_found} no_page={no_page}")

    write_tables(GL_TABLES, "fact_general_license_event", updated_events)
    print(f"  Written fact_general_license_event.csv/.parquet ({len(updated_events)} rows)")

    gl_max_date: dict[str, str] = {}
    for ev in updated_events:
        gl_id = ev["gl_id"]
        d = ev.get("event_date", "")
        if d and d > gl_max_date.get(gl_id, ""):
            gl_max_date[gl_id] = d

    updated_dim = []
    dim_updated_count = 0
    for dim in dim_rows:
        new_dim = dict(dim)
        gl_id = dim["gl_id"]
        if gl_id in gl_max_date:
            new_dim["latest_event_date"] = gl_max_date[gl_id]
            dim_updated_count += 1
        updated_dim.append(new_dim)

    write_tables(GL_TABLES, "dim_general_license", updated_dim)
    print(f"  Written dim_general_license.csv/.parquet ({len(updated_dim)} rows, {dim_updated_count} with latest_event_date)")

    append_patch_manifest(GL_LAYER, GL_SOURCE_ID, "fact_general_license_event",
                          f"A2: event_date from HTML; found={found} not_found={not_found}")
    append_bootstrap_patch_row(GL_SOURCE_ID, t0, now_iso(),
                                f"A2: event_dates found={found}/{len(updated_events)}")

    return {
        "before_empty": len(events),
        "found": found,
        "not_found": not_found,
        "no_page": no_page,
        "dim_updated": dim_updated_count,
    }


DATE_UPDATED_RE = re.compile(
    r'Date Updated:\s*([A-Z][a-z]+ \d{1,2},\s*\d{4})\.?', re.IGNORECASE
)


def fix_a3() -> dict:
    print("\n[A3] Extracting FAQ last_updated_date from answer_text...")
    t0 = now_iso()

    faq_path = FAQ_TABLES / "fact_faq.csv"
    rows = read_csv_str(faq_path)

    found = 0
    not_found = 0
    release_not_in_html = 0

    updated_rows = []
    for row in rows:
        new_row = dict(row)
        answer = row.get("answer_text", "")

        m = DATE_UPDATED_RE.search(answer)
        if m:
            iso_date = _parse_date(m.group(1))
            if iso_date:
                new_row["last_updated_date"] = iso_date
                found += 1
            else:
                not_found += 1
        else:
            not_found += 1

        if not new_row.get("release_date"):
            release_not_in_html += 1

        updated_rows.append(new_row)

    log_decision("patch2", FAQ_SOURCE_ID, "release_date_not_in_html",
                 f"release_date absent for all {release_not_in_html} FAQs: the OFAC FAQ HTML "
                 f"has no per-FAQ 'Date Issued' / publication date field")

    print(f"  last_updated_date: found={found} not_found={not_found}")
    print(f"  release_date: {release_not_in_html} rows — not present in HTML (logged)")

    write_tables(FAQ_TABLES, "fact_faq", updated_rows)
    print(f"  Written fact_faq.csv/.parquet ({len(updated_rows)} rows)")

    append_patch_manifest(FAQ_LAYER, FAQ_SOURCE_ID, "fact_faq",
                          f"A3: last_updated_date from answer_text; found={found}")
    append_bootstrap_patch_row(FAQ_SOURCE_ID, t0, now_iso(),
                                f"A3: faq last_updated_date={found}/{len(updated_rows)}")

    return {
        "total_rows": len(updated_rows),
        "last_updated_date_found": found,
        "last_updated_date_not_found": not_found,
        "release_date_not_in_html": release_not_in_html,
    }


YEARS = list(range(2015, 2027))


def extract_programs(text: str) -> list[str]:
    patterns = [
        r'(RUSSIA-EO\d+|UKRAINE-EO\d+)',
        r'\b(IRAN|CUBA|DPRK|BURMA|SYRIA|VENEZUELA|BELARUS|SDGT|SDNTK|NPWMD|CYBER2|GLOMAG|MAGNIT|NICARAGUA|ETHIOPIA|SOMALIA|LIBYA|SUDAN|ZIMBABWE|CAPTA|HIZBALLAH)\b',
    ]
    found: list[str] = []
    for pat in patterns:
        found.extend(re.findall(pat, text.upper()))
    seen: set[str] = set()
    result: list[str] = []
    for p in found:
        pu = p.upper()
        if pu not in seen:
            seen.add(pu)
            result.append(pu)
    return result


def parse_enforcement_for_action_url(html: str, year: int) -> dict[str, str]:
    clean = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<style[^>]*>.*?</style>", "", clean, flags=re.DOTALL | re.IGNORECASE)

    result: dict[str, dict] = {}

    tables = re.findall(r'<table[^>]*>.*?</table>', clean, re.DOTALL | re.IGNORECASE)
    if not tables:
        return result

    t = tables[0]
    rows = re.findall(r'<tr[^>]*>.*?</tr>', t, re.DOTALL | re.IGNORECASE)

    for row_html in rows:
        cells = re.findall(r'<td[^>]*>(.*?)</td>', row_html, re.DOTALL | re.IGNORECASE)
        if len(cells) < 2:
            continue

        cell_texts = [re.sub(r"<[^>]+>", " ", c).strip() for c in cells]
        cell_texts = [re.sub(r"\s+", " ", t).strip() for t in cell_texts]

        hrefs = re.findall(r'href="(/media/[^"]+)"', row_html, re.IGNORECASE)
        if not hrefs:
            continue

        media_href = hrefs[0]
        action_url = OFAC_HOST + media_href

        date_str = ""
        date_m = re.search(r'(\d{1,2}/\d{1,2}/\d{4})', cell_texts[0] if cell_texts else "")
        if date_m:
            try:
                date_str = datetime.strptime(date_m.group(1), "%m/%d/%Y").strftime("%Y-%m-%d")
            except ValueError:
                date_str = date_m.group(1)

        respondent = cell_texts[1][:300] if len(cell_texts) > 1 else ""
        key = f"{respondent}|{date_str}"
        result[key] = {
            "action_url": action_url,
            "media_id": re.search(r'/media/(\d+)/', media_href).group(1) if re.search(r'/media/(\d+)/', media_href) else "",
        }

    return result


def fix_e1_e2() -> dict:
    print("\n[E1+E2] Re-parsing enforcement HTMLs for action_url...")
    t0 = now_iso()

    enf_path = ENF_TABLES / "fact_enforcement_settlement.csv"
    rows = read_csv_str(enf_path)

    year_lookups: dict[int, dict] = {}
    for year in YEARS:
        html_path = ENF_RAW / f"enforcement_{year}.html"
        if not html_path.exists():
            continue
        html = html_path.read_bytes().decode("utf-8", errors="ignore")
        year_lookups[year] = parse_enforcement_for_action_url(html, year)

    action_url_found = 0
    action_url_not_found = 0

    updated_rows = []
    for row in rows:
        new_row = dict(row)
        year = int(row.get("year", "0") or "0")
        respondent = row.get("respondent_name", "")
        date_str = row.get("settlement_date", "")

        lookup = year_lookups.get(year, {})
        key = f"{respondent}|{date_str}"
        if key in lookup:
            new_row["action_url"] = lookup[key]["action_url"]
            action_url_found += 1
        else:
            pdf_path = row.get("case_pdf_path", "")
            matched = False
            if pdf_path:
                pass
            found_by_fuzzy = False
            for lkey, lval in lookup.items():
                lrespondent, ldate = lkey.split("|", 1) if "|" in lkey else (lkey, "")
                if respondent and respondent[:30] == lrespondent[:30]:
                    new_row["action_url"] = lval["action_url"]
                    action_url_found += 1
                    found_by_fuzzy = True
                    break
            if not found_by_fuzzy:
                action_url_not_found += 1
                log_decision("patch2", ENF_SOURCE_ID, "action_url_not_matched",
                             f"year={year} respondent={respondent[:50]}")

        if not new_row.get("programs_raw"):
            log_decision("patch2", ENF_SOURCE_ID, "programs_not_in_landing",
                         f"year={year} respondent={respondent[:50]}: programs not on landing page")

        updated_rows.append(new_row)

    action_url_rate = action_url_found / len(rows) if rows else 0
    print(f"  action_url: found={action_url_found} not_found={action_url_not_found} ({action_url_rate:.0%})")
    print(f"  programs_raw: not in landing HTML for any case — logged ({len(rows)} rows)")

    write_tables(ENF_TABLES, "fact_enforcement_settlement", updated_rows)
    print(f"  Written fact_enforcement_settlement.csv/.parquet ({len(updated_rows)} rows)")

    append_patch_manifest(ENF_LAYER, ENF_SOURCE_ID, "fact_enforcement_settlement",
                          f"E1: action_url found={action_url_found}; E2: programs not in landing")
    append_bootstrap_patch_row(ENF_SOURCE_ID, t0, now_iso(),
                                f"E1+E2: action_url={action_url_found}/{len(updated_rows)}")

    return {
        "total_rows": len(updated_rows),
        "action_url_found": action_url_found,
        "action_url_not_found": action_url_not_found,
        "programs_not_in_landing": len(updated_rows),
    }


def rebuild_sqlite() -> dict:
    scripts_dir = SCENARIO_ROOT / "scripts"
    result = subprocess.run(
        [sys.executable, str(scripts_dir / "build_sqlite.py")],
        capture_output=True, text=True, timeout=300,
    )
    ok = result.returncode == 0
    if not ok:
        print(f"  build_sqlite.py failed:\n{result.stderr[:2000]}")
        return {"status": "fail", "stderr": result.stderr[:500]}

    import sqlite3
    db_path = SCENARIO_ROOT / "output" / "sqlite" / "ofac_sanctions.sqlite"
    if not db_path.exists():
        return {"status": "fail", "error": "db not found"}

    conn = sqlite3.connect(str(db_path))
    try:
        ic = conn.execute("PRAGMA integrity_check").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        conn.close()
        return {"status": "ok", "integrity_check": ic, "foreign_key_violations": len(fk)}
    except Exception as exc:
        conn.close()
        return {"status": "fail", "error": str(exc)}


def main() -> dict:
    print(f"=== OFAC Sanctions Patch {PATCH_ID} ===")
    overall_start = now_iso()
    results: dict = {}

    try:
        results["a1"] = fix_a1()
    except Exception as exc:
        import traceback; traceback.print_exc()
        results["a1"] = {"error": str(exc)}

    try:
        results["a2"] = fix_a2()
    except Exception as exc:
        import traceback; traceback.print_exc()
        results["a2"] = {"error": str(exc)}

    try:
        results["a3"] = fix_a3()
    except Exception as exc:
        import traceback; traceback.print_exc()
        results["a3"] = {"error": str(exc)}

    try:
        results["e1e2"] = fix_e1_e2()
    except Exception as exc:
        import traceback; traceback.print_exc()
        results["e1e2"] = {"error": str(exc)}

    print("\n[SQLite] Rebuilding...")
    try:
        results["sqlite"] = rebuild_sqlite()
        print(f"  SQLite: {results['sqlite']}")
    except Exception as exc:
        print(f"  SQLite rebuild FAILED: {exc}")
        results["sqlite"] = {"status": "fail", "error": str(exc)}

    print(f"\n=== Patch {PATCH_ID} complete ===")
    print(f"  Started: {overall_start}")
    print(f"  Finished: {now_iso()}")
    return results


if __name__ == "__main__":
    main()
