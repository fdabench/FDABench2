#!/usr/bin/env python3
import csv, json, os, sys, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TBL = os.path.join(ROOT, "output/datasets/policy/tables")
DOC = os.path.join(ROOT, "output/documents/policy/ccs_buyer_eligibility")
SLICE = "2026-06"

ELIGIBLE = [
    ("central_government",  "UK central government departments and arm's-length bodies"),
    ("wider_public_sector", "Wider public sector bodies procuring under PCR/Procurement Act"),
    ("local_authority",     "Local authorities and combined authorities"),
    ("health",              "NHS and health-sector bodies"),
    ("education",           "Schools, colleges, universities and education bodies"),
    ("blue_light",          "Police, fire, ambulance, search and rescue"),
    ("charity_vcse",        "Registered charities and VCSE organisations"),
    ("devolved_admin",      "Scottish/Welsh/NI devolved administrations"),
    ("overseas_territory",  "British overseas territories (where named eligible)"),
]
INELIGIBLE = [
    ("private_company",     "Private-sector company buying for its own commercial use"),
    ("foreign_government",  "Non-UK foreign government body (not a named eligible customer)"),
]
FRAMEWORK = "RM1557.14"

DOCS = [
    ("rm1557_14_ccs.html",  "https://www.crowncommercial.gov.uk/agreements/RM1557.14"),
    ("rm1557_14_gca.html",  "https://www.gca.gov.uk/agreements/RM1557.14"),
]


def fetch(url, dest):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "datacollect/uk_gcloud_saas"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        if len(data) < 2000:
            return f"too_small({len(data)})"
        open(dest, "wb").write(data)
        return f"ok({len(data)})"
    except Exception as e:
        return f"fail({e})"


def main():
    os.makedirs(TBL + "/dim_buyer_role", exist_ok=True)
    os.makedirs(TBL + "/fact_buyer_eligibility_rule", exist_ok=True)
    os.makedirs(DOC, exist_ok=True)

    with open(f"{TBL}/dim_buyer_role/{SLICE}.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["buyer_role", "description", "eligible_default"])
        for role, desc in ELIGIBLE:   w.writerow([role, desc, "true"])
        for role, desc in INELIGIBLE: w.writerow([role, desc, "false"])

    rows = []
    for role, _ in ELIGIBLE:
        rows.append([role, FRAMEWORK, "true",  "ccs_gca_eligible_customers", "RM1557.14 right-to-use; CCS/GCA eligible-customer categories", "2024-11-11"])
    for role, _ in INELIGIBLE:
        rows.append([role, FRAMEWORK, "false", "ccs_gca_eligible_customers", "Not a named eligible customer under RM1557 right-to-use", "2024-11-11"])
    with open(f"{TBL}/fact_buyer_eligibility_rule/{SLICE}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["buyer_role", "framework_id", "allowed", "source_ppn_id", "clause_text_ref", "rule_effective_date"])
        w.writerows(rows)

    manifest = []
    for name, url in DOCS:
        st = fetch(url, os.path.join(DOC, name))
        manifest.append({"file": name, "url": url, "status": st})
        print(f"  doc {name}: {st}")
    json.dump({"slice": SLICE, "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "docs": manifest}, open(os.path.join(DOC, "_manifest.json"), "w"), indent=2)

    print(f"OK dim_buyer_role={len(ELIGIBLE)+len(INELIGIBLE)} rows, "
          f"fact_buyer_eligibility_rule={len(rows)} rows -> {TBL}")


if __name__ == "__main__":
    main()
