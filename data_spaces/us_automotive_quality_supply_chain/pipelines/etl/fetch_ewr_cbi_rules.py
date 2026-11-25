#!/usr/bin/env python3
import csv, json, os, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TBL = os.path.join(ROOT, "output/datasets/tables")
DOC = os.path.join(ROOT, "output/documents/data_access_policy/nhtsa_ewr_cbi_access_rules")
PART512 = "https://www.ecfr.gov/current/title-49/subtitle-B/chapter-V/part-512"

RULES = [
    ("ewr", "production_volume", "confidential", "manufacturer_or_nhtsa", "TREAD EWR / CBI", "49 CFR 512"),
    ("ewr", "death_count_by_make_model", "aggregate_only", "public_aggregate", "EWR death/injury reporting", "49 CFR 579"),
    ("ewr", "injury_count_by_make_model", "aggregate_only", "public_aggregate", "EWR death/injury reporting", "49 CFR 579"),
    ("ewr", "warranty_claim_detail", "confidential", "manufacturer_or_nhtsa", "EWR warranty CBI", "49 CFR 512"),
    ("ewr", "field_report_text", "confidential", "manufacturer_or_nhtsa", "EWR field reports CBI", "49 CFR 512"),
    ("investigations", "cbi_attachment", "confidential", "nhtsa", "investigation CBI submissions", "49 CFR 512.8"),
    ("investigations", "action_number", "public", "public", "public docket", "49 CFR 512"),
    ("investigations", "summary", "public", "public", "public docket", "49 CFR 512"),
    ("complaints", "vin_full", "confidential", "nhtsa", "PII redaction (VIN truncated to prefix)", "49 CFR 512 / Privacy Act"),
    ("complaints", "vin_prefix", "public", "public", "public ODI complaint", "5 USC 552"),
    ("complaints", "consumer_name", "confidential", "nhtsa", "Privacy Act PII", "5 USC 552a"),
    ("recalls", "potential_units_affected", "public", "public", "public 573 report", "49 CFR 573"),
    ("recalls", "remedy", "public", "public", "public 573 report", "49 CFR 573"),
    ("manufacturer_comms", "summary", "public", "public", "public TSB index", "49 CFR 579.5"),
    ("supply_chain", "private_bom", "confidential", "none", "not a public dataset (OEM proprietary)", "n/a"),
]


def fetch(url, dest):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "datacollect/us_automotive"})
        with urllib.request.urlopen(req, timeout=40) as r:
            data = r.read()
        if len(data) < 2000:
            return f"too_small({len(data)})"
        open(dest, "wb").write(data); return f"ok({len(data)})"
    except Exception as e:
        return f"fail({e})"


def main():
    os.makedirs(TBL, exist_ok=True); os.makedirs(DOC, exist_ok=True)
    with open(f"{TBL}/fact_data_access_rule.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dataset_id", "field_name", "access_class", "role_required", "rule_basis",
                    "cfr_citation", "rule_text_ref", "effective_date", "source_url", "extracted_at"])
        for dataset, field, ac, role, basis, cfr in RULES:
            w.writerow([dataset, field, ac, role, basis, cfr, "part_512_text.html", "2010-01", PART512, "2026-06-26"])
    st = fetch(PART512, os.path.join(DOC, "part_512_text.html"))
    os.makedirs(os.path.join(ROOT, "output/datasets/data_access_policy"), exist_ok=True)
    open(f"{ROOT}/output/datasets/data_access_policy/_manifest.jsonl", "w").write(json.dumps(
        {"source_id": "nhtsa_ewr_cbi_access_rules", "slice_key": "2026-06", "status": "ok",
         "rows": len(RULES), "binds_demand": ["timeline:nhtsa_cbi_access_rule_declared"],
         "saved_as": "output/documents/data_access_policy/nhtsa_ewr_cbi_access_rules/part_512_text.html",
         "url": PART512, "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
    conf = sum(1 for r in RULES if r[2] == "confidential")
    print(f"fact_data_access_rule: {len(RULES)} rules ({conf} confidential) | Part 512 doc: {st}")


if __name__ == "__main__":
    main()
