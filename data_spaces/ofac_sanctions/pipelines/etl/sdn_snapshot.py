from __future__ import annotations

import hashlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, Md5Tracker, already_ok, check_xml, detect_script,
    fetch_with_retry, log_decision, make_client, now_iso, polite_sleep,
    record_bootstrap_row, record_dataset_slice, record_failure, sha16, write_csv, write_tables,
)

SNAPSHOT_DATE = "2026-04-30"
SNAPSHOT_KEY = f"snapshot_{SNAPSHOT_DATE}"

SDN_SOURCE_ID = "ofac_sdn_list"
SDN_LAYER = "sdn_designation"
SDN_RAW = SCENARIO_ROOT / "output" / "datasets" / SDN_LAYER / "raw" / SDN_SOURCE_ID
SDN_TABLES = SCENARIO_ROOT / "output" / "datasets" / SDN_LAYER / "tables" / SDN_SOURCE_ID
SDN_RAW.mkdir(parents=True, exist_ok=True)
SDN_TABLES.mkdir(parents=True, exist_ok=True)

CONS_SOURCE_ID = "ofac_consolidated_list"
CONS_LAYER = "consolidated_designation"
CONS_RAW = SCENARIO_ROOT / "output" / "datasets" / CONS_LAYER / "raw" / CONS_SOURCE_ID
CONS_TABLES = SCENARIO_ROOT / "output" / "datasets" / CONS_LAYER / "tables" / CONS_SOURCE_ID
CONS_RAW.mkdir(parents=True, exist_ok=True)
CONS_TABLES.mkdir(parents=True, exist_ok=True)

OFAC_DL_BASE = "https://www.treasury.gov/ofac/downloads"
SLS_BASE = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports"

SDN_URLS = [
    ("sdn_advanced.xml", f"{SLS_BASE}/SDN_ENHANCED.XML"),
    ("SDN.CSV", f"{OFAC_DL_BASE}/SDN.CSV"),
    ("ADD.CSV", f"{OFAC_DL_BASE}/ADD.CSV"),
    ("ALT.CSV", f"{OFAC_DL_BASE}/ALT.CSV"),
]

CONS_URLS = [
    ("cons_advanced.xml", f"{SLS_BASE}/CONS_ENHANCED.XML"),
    ("CONS_PRIM.CSV", f"{OFAC_DL_BASE}/consolidated/CONS_PRIM.CSV"),
    ("CONS_ADD.CSV", f"{OFAC_DL_BASE}/consolidated/CONS_ADD.CSV"),
    ("CONS_ALT.CSV", f"{OFAC_DL_BASE}/consolidated/CONS_ALT.CSV"),
]

OFAC_NS = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ENHANCED_XML"


def ns(tag: str) -> str:
    return f"{{{OFAC_NS}}}{tag}"


def t(el, tag: str) -> str:
    child = el.find(ns(tag))
    return (child.text or "").strip() if child is not None else ""


def fetch_file(client, filename: str, url: str, raw_dir: Path, tracker: Md5Tracker,
               source_id: str, kind: str) -> tuple[bytes | None, str]:
    path = raw_dir / filename
    if path.exists() and path.stat().st_size > 0:
        content = path.read_bytes()
        print(f"  {filename}: already on disk ({len(content):,} B)")
        return content, "cached"

    try:
        print(f"  fetching {url}")
        resp = fetch_with_retry(client, "GET", url)
        if resp.status_code == 404:
            return None, "http_404"
        if resp.status_code != 200:
            return None, f"http_{resp.status_code}"
        content = resp.content
    except Exception as exc:
        return None, f"fetch_error:{exc}"

    ext = Path(filename).suffix.lower()
    if ext == ".xml":
        ok, reason = check_xml(content)
    elif ext == ".csv":
        ok = len(content) > 100
        reason = "" if ok else "csv_too_small"
    else:
        ok, reason = True, ""

    if not ok:
        return None, reason

    md5_ok, md5_val = tracker.check(source_id, kind, filename, content)
    if not md5_ok:
        return None, md5_val

    path.write_bytes(content)
    return content, f"ok:md5={md5_val}"


def parse_sls_enhanced_xml(xml_content: bytes, source_id: str,
                            list_code: str | None = None) -> dict[str, list[dict]]:
    rows: dict[str, list[dict]] = {
        "entities": [], "programs": [], "aliases": [],
        "addresses": [], "ids": [], "births": [],
    }

    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as exc:
        print(f"  XML parse error: {exc}")
        return rows

    entities_el = root.find(ns("entities"))
    if entities_el is None:
        print("  no <entities> element found")
        return rows

    for entity_el in entities_el:
        entity_id = entity_el.get("id", "")
        if not entity_id:
            continue

        gi = entity_el.find(ns("generalInfo"))
        entity_type = ""
        title = ""
        remarks = ""
        if gi is not None:
            entity_type = t(gi, "entityType").lower()
            title = t(gi, "title")
            remarks = t(gi, "remarks")

        actual_list_code = list_code or "SDN"
        sl_el = entity_el.find(ns("sanctionsLists"))
        if sl_el is not None:
            for sl in sl_el:
                lc = sl.text.strip() if sl.text else ""
                if lc and lc != "SDN List":
                    actual_list_code = lc.replace(" List", "").replace(" ", "_").upper()
                    break

        primary_name = ""
        names_el = entity_el.find(ns("names"))
        if names_el is not None:
            for name_el in names_el:
                is_primary = t(name_el, "isPrimary") == "true"
                alias_type_raw = t(name_el, "aliasType")
                is_low_quality = t(name_el, "isLowQuality") == "true"
                alias_strength = "weak" if is_low_quality else "strong"

                translations_el = name_el.find(ns("translations"))
                if translations_el is None:
                    continue

                for trans_el in translations_el:
                    formatted_name = t(trans_el, "formattedFullName") or t(trans_el, "formattedLastName")
                    script_raw = t(trans_el, "script") or "Latin"
                    if script_raw in ("Latin", "Cyrillic", "Arabic", "Chinese", "Japanese",
                                      "Korean", "Thai", "Greek", "Hebrew"):
                        alias_script = script_raw
                    else:
                        alias_script = detect_script(formatted_name)

                    if is_primary and not alias_type_raw:
                        primary_name = formatted_name
                    else:
                        alias_uid_base = hashlib.sha256(
                            f"{entity_id}:{formatted_name}".encode()
                        ).hexdigest()[:12]
                        rows["aliases"].append({
                            "entity_uid": entity_id,
                            "alias_uid": alias_uid_base,
                            "alias_type": alias_type_raw.lower() if alias_type_raw else "aka",
                            "alias_strength": alias_strength,
                            "alias_name": formatted_name,
                            "alias_script": alias_script,
                            "source_id": source_id,
                        })

        entity_row: dict = {
            "entity_uid": entity_id,
            "snapshot_date": SNAPSHOT_DATE,
            "primary_name": primary_name,
            "entity_type": entity_type,
            "title": title,
            "remarks": remarks,
            "source_id": source_id,
        }
        if list_code:
            entity_row["list_code"] = actual_list_code
        rows["entities"].append(entity_row)

        progs_el = entity_el.find(ns("sanctionsPrograms"))
        if progs_el is not None:
            for prog_el in progs_el:
                prog_code = prog_el.text.strip() if prog_el.text else ""
                if prog_code:
                    prog_row: dict = {
                        "entity_uid": entity_id,
                        "program_code": prog_code,
                        "snapshot_date": SNAPSHOT_DATE,
                        "source_id": source_id,
                    }
                    if list_code:
                        prog_row["list_code"] = actual_list_code
                    rows["programs"].append(prog_row)

        addrs_el = entity_el.find(ns("addresses"))
        if addrs_el is not None:
            for addr_el in addrs_el:
                addr_uid = addr_el.get("id", "")
                addr_line = ""
                city = ""
                state = ""
                postal = ""
                country = ""
                parts_el = addr_el.find(ns("addressParts"))
                if parts_el is not None:
                    for part in parts_el:
                        part_type = t(part, "addressPartType") or ""
                        part_val = t(part, "value") or ""
                        if "address" in part_type.lower() or "street" in part_type.lower():
                            addr_line = part_val
                        elif "city" in part_type.lower():
                            city = part_val
                        elif "state" in part_type.lower() or "province" in part_type.lower():
                            state = part_val
                        elif "postal" in part_type.lower() or "zip" in part_type.lower():
                            postal = part_val
                        elif "country" in part_type.lower():
                            country = part_val
                addr_row: dict = {
                    "entity_uid": entity_id,
                    "address_uid": addr_uid or hashlib.sha256(f"{entity_id}:addr:{addr_line}".encode()).hexdigest()[:12],
                    "address_line": addr_line,
                    "city": city,
                    "state_province": state,
                    "postal_code": postal,
                    "country_iso": country,
                    "source_id": source_id,
                }
                if list_code:
                    addr_row["list_code"] = actual_list_code
                rows["addresses"].append(addr_row)

        features_el = entity_el.find(ns("features"))
        if features_el is not None:
            for feat_el in features_el:
                feat_id = feat_el.get("id", "")
                type_el = feat_el.find(ns("type"))
                feat_type = type_el.text.strip() if type_el is not None and type_el.text else ""
                val_el = feat_el.find(ns("value"))
                feat_val = val_el.text.strip() if val_el is not None and val_el.text else ""

                if not feat_val:
                    continue

                if "birthdate" in feat_type.lower() or (feat_type.lower() in ("dob", "date of birth")):
                    rows["births"].append({
                        "entity_uid": entity_id,
                        "dob_uid": feat_id or hashlib.sha256(f"{entity_id}:dob:{feat_val}".encode()).hexdigest()[:12],
                        "dob_value": feat_val,
                        "pob_value": "",
                        "source_id": source_id,
                    })
                elif "birthplace" in feat_type.lower() or feat_type.lower() in ("place of birth", "pob"):
                    for br in reversed(rows["births"]):
                        if br["entity_uid"] == entity_id:
                            br["pob_value"] = feat_val
                            break
                    else:
                        rows["births"].append({
                            "entity_uid": entity_id,
                            "dob_uid": feat_id or hashlib.sha256(f"{entity_id}:pob:{feat_val}".encode()).hexdigest()[:12],
                            "dob_value": "",
                            "pob_value": feat_val,
                            "source_id": source_id,
                        })
                else:
                    rows["ids"].append({
                        "entity_uid": entity_id,
                        "doc_uid": feat_id or hashlib.sha256(f"{entity_id}:id:{feat_type}:{feat_val}".encode()).hexdigest()[:12],
                        "doc_type": feat_type,
                        "doc_value": feat_val,
                        "issuing_country_iso": "",
                        "source_id": source_id,
                    })

    print(f"  parsed {len(rows['entities'])} entities, "
          f"{len(rows['aliases'])} aliases, "
          f"{len(rows['programs'])} program designations")
    return rows


def run_sdn(client) -> tuple[int, int]:
    mpath = SCENARIO_ROOT / "output" / "datasets" / SDN_LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / SDN_LAYER).mkdir(parents=True, exist_ok=True)

    if already_ok(mpath, SDN_SOURCE_ID, SNAPSHOT_KEY):
        print("[sdn_snapshot] SDN already ok — skipping")
        return 1, 0

    tracker = Md5Tracker()
    xml_content: bytes | None = None
    ok_files, fail_files = 0, 0

    for filename, url in SDN_URLS:
        content, result = fetch_file(client, filename, url, SDN_RAW, tracker, SDN_SOURCE_ID, "sdn")
        polite_sleep()
        if content is None:
            fail_files += 1
            record_failure(SDN_LAYER, SDN_SOURCE_ID, url, result)
            log_decision("bootstrap", SDN_SOURCE_ID, "file_fail", f"{filename}: {result}")
        else:
            ok_files += 1
            if filename.endswith(".xml"):
                xml_content = content

    if xml_content is None:
        record_dataset_slice(SDN_LAYER, SDN_SOURCE_ID, SNAPSHOT_KEY, "fail",
                             error="xml_not_fetched", integrity_check_result="fail")
        return 0, 1

    print("  parsing SDN enhanced XML...")
    rows = parse_sls_enhanced_xml(xml_content, SDN_SOURCE_ID, list_code=None)

    if rows["entities"]:
        write_tables(SDN_TABLES, "fact_sdn_entity", rows["entities"])
    if rows["programs"]:
        write_tables(SDN_TABLES, "fact_sdn_program_designation", rows["programs"])
    if rows["aliases"]:
        write_tables(SDN_TABLES, "fact_sdn_alias", rows["aliases"])
    if rows["addresses"]:
        write_tables(SDN_TABLES, "fact_sdn_address", rows["addresses"])
    if rows["ids"]:
        write_tables(SDN_TABLES, "fact_sdn_id_document", rows["ids"])
    if rows["births"]:
        write_tables(SDN_TABLES, "fact_sdn_birth_data", rows["births"])

    dim_entity_rows = [
        {"entity_uid": r["entity_uid"], "primary_name": r["primary_name"],
         "entity_type": r["entity_type"], "first_seen_date": ""}
        for r in rows["entities"]
    ]
    write_csv(SDN_TABLES / "dim_entity.csv", dim_entity_rows)

    record_dataset_slice(
        SDN_LAYER, SDN_SOURCE_ID, SNAPSHOT_KEY, "ok" if rows["entities"] else "fail",
        byte_size=len(xml_content),
        md5=sha16(xml_content),
        integrity_check_result="pass" if rows["entities"] else "no_rows",
        notes=f"entities={len(rows['entities'])} aliases={len(rows['aliases'])}",
    )
    return 1, 0


def run_consolidated(client) -> tuple[int, int]:
    mpath = SCENARIO_ROOT / "output" / "datasets" / CONS_LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / CONS_LAYER).mkdir(parents=True, exist_ok=True)

    if already_ok(mpath, CONS_SOURCE_ID, SNAPSHOT_KEY):
        print("[sdn_snapshot] consolidated already ok — skipping")
        return 1, 0

    tracker = Md5Tracker()
    xml_content: bytes | None = None
    ok_files, fail_files = 0, 0

    for filename, url in CONS_URLS:
        content, result = fetch_file(client, filename, url, CONS_RAW, tracker, CONS_SOURCE_ID, "cons")
        polite_sleep()
        if content is None:
            fail_files += 1
            record_failure(CONS_LAYER, CONS_SOURCE_ID, url, result)
            log_decision("bootstrap", CONS_SOURCE_ID, "file_fail", f"{filename}: {result}")
        else:
            ok_files += 1
            if filename.endswith(".xml"):
                xml_content = content

    if xml_content is None:
        record_dataset_slice(CONS_LAYER, CONS_SOURCE_ID, SNAPSHOT_KEY, "fail",
                             error="xml_not_fetched", integrity_check_result="fail")
        return 0, 1

    print("  parsing consolidated enhanced XML...")
    rows = parse_sls_enhanced_xml(xml_content, CONS_SOURCE_ID, list_code="CONS")

    if rows["entities"]:
        write_tables(CONS_TABLES, "fact_consolidated_entity", rows["entities"])
    if rows["programs"]:
        write_tables(CONS_TABLES, "fact_consolidated_program_designation", rows["programs"])
    if rows["aliases"]:
        write_tables(CONS_TABLES, "fact_consolidated_alias", rows["aliases"])
    if rows["addresses"]:
        write_tables(CONS_TABLES, "fact_consolidated_address", rows["addresses"])

    record_dataset_slice(
        CONS_LAYER, CONS_SOURCE_ID, SNAPSHOT_KEY, "ok" if rows["entities"] else "fail",
        byte_size=len(xml_content),
        md5=sha16(xml_content),
        integrity_check_result="pass" if rows["entities"] else "no_rows",
        notes=f"entities={len(rows['entities'])} aliases={len(rows['aliases'])}",
    )
    return 1, 0


def main() -> None:
    with make_client(timeout=300.0) as client:
        started_sdn = now_iso()
        print("[sdn_snapshot] running SDN list...")
        sdn_ok, sdn_fail = run_sdn(client)
        record_bootstrap_row(
            SDN_SOURCE_ID, started_sdn, now_iso(), 1, sdn_ok, sdn_fail,
            status="ok" if sdn_ok else "failed",
            notes="Hook 1: single snapshot only",
        )

        polite_sleep(1.0)

        started_cons = now_iso()
        print("[sdn_snapshot] running consolidated list...")
        cons_ok, cons_fail = run_consolidated(client)
        record_bootstrap_row(
            CONS_SOURCE_ID, started_cons, now_iso(), 1, cons_ok, cons_fail,
            status="ok" if cons_ok else "failed",
            notes="Hook 1: single snapshot only",
        )


if __name__ == "__main__":
    main()
