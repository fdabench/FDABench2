from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, already_ok, check_html, check_json, check_xml,
    fetch_with_retry, log_decision, make_client, now_iso, polite_sleep,
    record_bootstrap_row, record_dataset_slice, record_failure,
    sha16, write_csv, write_parquet, write_tables,
)

SOURCE_ID = "ecfr_31_chapter_v"
LAYER = "regulation_text"
SNAPSHOT_KEY = "snapshot_2026-03"

RAW_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_ID
TABLES_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_ID
DOCS_DIR = SCENARIO_ROOT / "output" / "documents" / LAYER / "ecfr_31_chapter_v_html"
RAW_DIR.mkdir(parents=True, exist_ok=True)
TABLES_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

ECFR_BASE = "https://www.ecfr.gov"
TODAY = "2026-03-30"

CHAPTER_V_RANGE = range(500, 600)

PART_PROGRAM_MAP = {
    500: ("General Definitions and Interpretive Rules", "general"),
    501: ("Reporting, Procedures and Penalties Regulations", "general"),
    510: ("North Korea Sanctions Regulations", "country"),
    515: ("Cuban Assets Control Regulations", "country"),
    535: ("Iranian Assets Control Regulations", "country"),
    536: ("Narcotics Trafficking Sanctions Regulations", "counter_narcotics"),
    537: ("Burmese Sanctions Regulations", "country"),
    538: ("Sudan Sanctions Regulations", "country"),
    539: ("Weapons of Mass Destruction Proliferators Sanctions Regulations", "proliferation"),
    540: ("Narcotics Trafficking Sanctions Regulations (Kingpin)", "counter_narcotics"),
    541: ("Western Balkans Stabilization Regulations", "other"),
    542: ("Syrian Sanctions Regulations", "country"),
    543: ("Zimbabwe Sanctions Regulations", "country"),
    544: ("Global Terrorism Sanctions Regulations", "counter_terrorism"),
    545: ("Iraqi Sanctions Regulations", "country"),
    546: ("Diamond Trading Sanctions Regulations", "other"),
    547: ("Democratic Republic of the Congo Sanctions Regulations", "country"),
    548: ("Foreign Narcotics Kingpin Sanctions Regulations", "counter_narcotics"),
    549: ("Belarus Sanctions Regulations", "country"),
    560: ("Iranian Transactions and Sanctions Regulations", "country"),
    561: ("Iranian Financial Sanctions Regulations", "country"),
    562: ("Iranian Human Rights Abuses Sanctions Regulations", "human_rights"),
    563: ("Iranian Transactions Regulations", "country"),
    566: ("Hizballah Financial Sanctions Regulations", "counter_terrorism"),
    570: ("Libyan Sanctions Regulations", "country"),
    574: ("Yemen Sanctions Regulations", "country"),
    576: ("Somalia Sanctions Regulations", "country"),
    578: ("Iran Freedom and Counter-Proliferation Act Sanctions Regulations", "proliferation"),
    582: ("Syria Sanctions Regulations", "country"),
    583: ("Ukraine-Related Sanctions Regulations", "country"),
    584: ("Ukraine-Related Sanctions Regulations (Crimea)", "country"),
    585: ("Ukraine-Related Sanctions Regulations (Russia)", "country"),
    586: ("Rough Diamond Control Regulations", "other"),
    587: ("Russia Harmful Foreign Activities Sanctions Regulations", "country"),
    588: ("Venezuela Sanctions Regulations", "country"),
    589: ("Magnitsky Sanctions Regulations", "human_rights"),
    590: ("Nicaragua Sanctions Regulations", "country"),
    591: ("Venezuela Sanctions Regulations", "country"),
    592: ("Global Magnitsky Sanctions Regulations", "human_rights"),
    593: ("Ethiopia Sanctions Regulations", "country"),
    594: ("Global Terrorism Sanctions Regulations", "counter_terrorism"),
    595: ("Counter Narcotics Trafficking Sanctions Regulations", "counter_narcotics"),
    596: ("Weapons of Mass Destruction Proliferators Sanctions Regulations", "proliferation"),
    597: ("Foreign Interference Sanctions Regulations", "other"),
    598: ("Cyber-Related Sanctions Regulations", "cyber"),
}


def fetch_structure(client) -> dict | None:
    url = f"{ECFR_BASE}/api/versioner/v1/structure/{TODAY}/title-31.json"
    try:
        resp = fetch_with_retry(client, "GET", url)
        if resp.status_code != 200:
            print(f"  structure fetch failed: HTTP {resp.status_code}")
            return None
        ok, reason = check_json(resp.content)
        if not ok:
            print(f"  structure JSON integrity fail: {reason}")
            return None
        raw_path = RAW_DIR / "title31_structure.json"
        raw_path.write_bytes(resp.content)
        return resp.json()
    except Exception as exc:
        print(f"  structure fetch error: {exc}")
        return None


def fetch_title31_xml(client) -> bytes | None:
    url = f"{ECFR_BASE}/api/versioner/v1/full/{TODAY}/title-31.xml"
    try:
        print(f"  fetching {url}")
        resp = fetch_with_retry(client, "GET", url)
        if resp.status_code != 200:
            print(f"  XML fetch HTTP {resp.status_code}")
            return None
        ok, reason = check_xml(resp.content)
        if not ok:
            print(f"  XML integrity fail: {reason}")
            return None
        raw_path = RAW_DIR / "title31_chapter_v.xml"
        raw_path.write_bytes(resp.content)
        print(f"  saved {len(resp.content):,} bytes -> {raw_path.name}")
        return resp.content
    except Exception as exc:
        print(f"  XML fetch error: {exc}")
        return None


def parse_sections_from_xml(xml_content: bytes, snapshot_date: str) -> tuple[list[dict], list[dict], list[dict]]:
    dim_parts: list[dict] = []
    fact_sections: list[dict] = []
    bridge_rows: list[dict] = []

    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as exc:
        print(f"  XML parse error: {exc}")
        return dim_parts, fact_sections, bridge_rows

    ns = {"": ""}

    def find_text(el, tag: str) -> str:
        child = el.find(tag)
        return (child.text or "").strip() if child is not None else ""

    seen_parts: set[int] = set()

    def walk(el, in_chapter_v: bool = False) -> None:
        tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
        n_attr = el.get("N", "")

        if tag == "DIV3" and "V" in n_attr:
            in_chapter_v = True
        if tag == "DIV2" and ("B" in n_attr or "Subtitle B" in (el.get("TYPE") or "")):
            in_chapter_v = True

        if tag == "DIV5" and in_chapter_v:
            try:
                part_num = int(n_attr)
            except (ValueError, TypeError):
                for child in el:
                    walk(child, in_chapter_v)
                return

            if part_num not in CHAPTER_V_RANGE:
                for child in el:
                    walk(child, in_chapter_v)
                return

            if part_num not in seen_parts:
                seen_parts.add(part_num)
                info = PART_PROGRAM_MAP.get(part_num, ("", "other"))
                dim_parts.append({
                    "cfr_part": str(part_num),
                    "cfr_part_title": info[0] or el.get("HEADING", ""),
                    "program_family": info[1],
                    "source_id": SOURCE_ID,
                })
                if part_num in PART_PROGRAM_MAP:
                    prog = _part_to_program(part_num)
                    if prog:
                        bridge_rows.append({
                            "cfr_part": str(part_num),
                            "program_code": prog,
                        })

            for child in el:
                walk_section(child, part_num)
        else:
            for child in el:
                walk(child, in_chapter_v)

    def walk_section(el, part_num: int) -> None:
        tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
        if tag == "DIV8":
            section_num = el.get("N", "")
            title_el = el.find("HEAD")
            section_title = (title_el.text or "").strip() if title_el is not None else ""
            texts: list[str] = []
            for p in el.iter():
                if p.text:
                    texts.append(p.text.strip())
                if p.tail:
                    texts.append(p.tail.strip())
            section_text = " ".join(t for t in texts if t)[:50000]
            fact_sections.append({
                "cfr_part": str(part_num),
                "cfr_section": section_num,
                "snapshot_date": snapshot_date,
                "section_title": section_title,
                "section_text": section_text,
                "source_id": SOURCE_ID,
            })
        else:
            for child in el:
                walk_section(child, part_num)

    walk(root)
    print(f"  parsed {len(dim_parts)} parts, {len(fact_sections)} sections, {len(bridge_rows)} bridge rows")
    return dim_parts, fact_sections, bridge_rows


def _part_to_program(part_num: int) -> str:
    mapping = {
        510: "DPRK",
        515: "CUBA",
        535: "IRAN",
        536: "SDNTK",
        537: "BURMA",
        538: "SUDAN",
        539: "NPWMD",
        540: "SDNTK",
        542: "SYRIA",
        543: "ZIMBABWE",
        544: "SDGT",
        545: "IRAQ2",
        547: "DRC",
        548: "SDNTK",
        549: "BELARUS",
        560: "IRAN",
        561: "IRAN",
        562: "IRAN",
        566: "HIZBALLAH",
        570: "LIBYA2",
        574: "YEMEN",
        576: "SOMALIA",
        582: "SYRIA",
        583: "UKRAINE-EO13660",
        584: "UKRAINE-EO13685",
        585: "UKRAINE-EO13661",
        587: "RUSSIA-EO14024",
        588: "VENEZUELA",
        589: "MAGNIT",
        590: "NICARAGUA",
        591: "VENEZUELA",
        592: "GLOMAG",
        593: "ETHIOPIA",
        594: "SDGT",
        595: "SDNTK",
        596: "NPWMD",
        597: "EO13848",
        598: "CYBER2",
    }
    return mapping.get(part_num, "")


def main() -> None:
    started = now_iso()
    mpath = SCENARIO_ROOT / "output" / "datasets" / LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / LAYER).mkdir(parents=True, exist_ok=True)

    if already_ok(mpath, SOURCE_ID, SNAPSHOT_KEY):
        print(f"[ecfr_chapter_v] already ok — skipping")
        return

    print(f"[ecfr_chapter_v] fetching 31 CFR Chapter V via eCFR API")
    with make_client(timeout=120.0) as client:
        print("  fetching structure...")
        struct = fetch_structure(client)
        polite_sleep()

        print("  fetching title 31 XML...")
        xml_content = fetch_title31_xml(client)
        polite_sleep()

    if xml_content is None:
        print("  trying alternate endpoint...")
        with make_client(timeout=120.0) as client:
            try:
                alt_url = f"{ECFR_BASE}/api/versioner/v1/full/{TODAY}/title-31.xml?part=500-598"
                resp = fetch_with_retry(client, "GET", alt_url)
                if resp.status_code == 200:
                    xml_content = resp.content
                    (RAW_DIR / "title31_chapter_v_alt.xml").write_bytes(xml_content)
            except Exception as exc:
                print(f"  alternate also failed: {exc}")

    if xml_content is None:
        record_dataset_slice(LAYER, SOURCE_ID, SNAPSHOT_KEY, "fail",
                             error="xml_fetch_failed_both_endpoints")
        record_failure(LAYER, SOURCE_ID,
                       f"{ECFR_BASE}/api/versioner/v1/full/{TODAY}/title-31.xml",
                       "xml_fetch_failed")
        log_decision("bootstrap", SOURCE_ID, "slice_fail", "ecfr XML unreachable after retry")
        record_bootstrap_row(SOURCE_ID, started, now_iso(), 1, 0, 1, "failed",
                             notes="eCFR XML endpoint unreachable")
        return

    snapshot_date = TODAY
    dim_parts, fact_sections, bridge_rows = parse_sections_from_xml(xml_content, snapshot_date)

    if dim_parts:
        write_csv(TABLES_DIR / "dim_cfr_part.csv", dim_parts)
        print(f"  wrote dim_cfr_part.csv ({len(dim_parts)} rows)")
    if bridge_rows:
        write_csv(TABLES_DIR / "bridge_cfr_part_program.csv", bridge_rows)
        print(f"  wrote bridge_cfr_part_program.csv ({len(bridge_rows)} rows)")
    if fact_sections:
        write_tables(TABLES_DIR, "fact_cfr_section", fact_sections)
        print(f"  wrote fact_cfr_section ({len(fact_sections)} rows)")

    ok = bool(dim_parts or fact_sections)
    record_dataset_slice(
        LAYER, SOURCE_ID, SNAPSHOT_KEY,
        "ok" if ok else "fail",
        byte_size=len(xml_content),
        md5=sha16(xml_content),
        integrity_check_result="pass" if ok else "no_chapter_v_sections",
        notes=f"parts={len(dim_parts)} sections={len(fact_sections)}",
    )

    finished = now_iso()
    record_bootstrap_row(
        SOURCE_ID, started, finished,
        slice_count_expected=1,
        slice_count_ok=1 if ok else 0,
        slice_count_failed=0 if ok else 1,
        status="ok" if ok else "partial",
        notes=f"{len(dim_parts)} parts, {len(fact_sections)} sections",
    )
    print(f"[ecfr_chapter_v] done — {len(dim_parts)} parts, {len(fact_sections)} sections")


if __name__ == "__main__":
    main()
