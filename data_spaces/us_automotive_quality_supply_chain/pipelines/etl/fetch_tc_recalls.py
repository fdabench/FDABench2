#!/usr/bin/env python3
import csv, json, os, re, sys, urllib.request, datetime, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "output/datasets/transport_canada_recalls/raw")
TBL = os.path.join(ROOT, "output/datasets/tables")
NHTSA = os.path.join(ROOT, "output/datasets/tables/fact_recall_campaign.csv")
URL = "https://opendatatc.tc.canada.ca/vrdb_full_monthly.csv"
CACHE = "/tmp/tc.csv"
VEHICLE_CATS = ("car", "vehicle", "light truck", "truck", "suv", "van", "motorcycle", "bus")
csv.field_size_limit(10_000_000)


def nrm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def main():
    os.makedirs(RAW, exist_ok=True); os.makedirs(TBL, exist_ok=True)
    raw_path = os.path.join(RAW, "vrdb_full_monthly.csv")
    if os.path.exists(CACHE) and os.path.getsize(CACHE) > 1_000_000:
        data = open(CACHE, "rb").read()
    else:
        req = urllib.request.Request(URL, headers={"User-Agent": "datacollect/us_automotive"})
        data = urllib.request.urlopen(req, timeout=90).read()
    open(raw_path, "wb").write(data)
    text = data.decode("utf-8", "ignore")

    rows = list(csv.DictReader(text.splitlines()))
    ca = []
    for r in rows:
        cat = (r.get("CATEGORY_ETXT") or "").lower()
        if not any(v in cat for v in VEHICLE_CATS):
            continue
        rd = (r.get("RECALL_DATE_DTE") or "")[:10]
        ca.append({
            "tc_recall_row_id": f"{r.get('RECALL_NUMBER_NUM','')}-{r.get('MAKE_NAME_NM','')}-{r.get('MODEL_NAME_NM','')}",
            "tc_recall_number": r.get("RECALL_NUMBER_NUM", ""),
            "recall_date": rd, "recall_month": rd[:7],
            "manufacturer": r.get("MANUFACTURER_RECALL_NO_TXT", ""),
            "make": r.get("MAKE_NAME_NM", ""), "model": r.get("MODEL_NAME_NM", ""),
            "model_year": r.get("YEAR", ""), "component": r.get("SYSTEM_TYPE_ETXT", ""),
            "system_type": r.get("SYSTEM_TYPE_ETXT", ""),
            "units_affected": r.get("UNIT_AFFECTED_NBR", ""),
            "notification_type": r.get("NOTIFICATION_TYPE_ETXT", ""),
            "summary": (r.get("COMMENT_ETXT", "") or "")[:500],
            "source_url": URL, "extracted_at": "2026-06-26",
        })
    cols = ["tc_recall_row_id", "tc_recall_number", "recall_date", "recall_month", "manufacturer",
            "make", "model", "model_year", "component", "system_type", "units_affected",
            "notification_type", "summary", "source_url", "extracted_at"]
    with open(f"{TBL}/fact_recall_campaign_ca.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(ca)

    nh = collections.defaultdict(list)
    with open(NHTSA) as f:
        for r in csv.DictReader(f):
            nh[(nrm(r["make"]), nrm(r["model"]), str(r.get("model_year", "")).strip())].append(r)
    bridge = []
    matched_keys = set()
    for c in ca:
        k = (nrm(c["make"]), nrm(c["model"]), str(c["model_year"]).strip())
        if k[0] and k[1] and k in nh:
            for r in nh[k][:1]:
                cu = c["units_affected"]; nu = r.get("potential_units_affected", "")
                bridge.append({
                    "crossjur_id": f"{r['nhtsa_campaign_number']}|{c['tc_recall_number']}",
                    "match_key": "|".join(k), "make": c["make"], "model": c["model"],
                    "model_year": c["model_year"], "component_family": c["system_type"],
                    "nhtsa_campaign_number": r["nhtsa_campaign_number"],
                    "tc_recall_number": c["tc_recall_number"], "eu_alert_number": "",
                    "match_strength": "moderate",
                    "value_disagreement_flag": "true" if (cu and nu and nrm(cu) != nrm(nu)) else "false",
                    "extracted_at": "2026-06-26"})
            matched_keys.add(k)
    bcols = ["crossjur_id", "match_key", "make", "model", "model_year", "component_family",
             "nhtsa_campaign_number", "tc_recall_number", "eu_alert_number", "match_strength",
             "value_disagreement_flag", "extracted_at"]
    with open(f"{TBL}/bridge_recall_crossjurisdiction.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=bcols); w.writeheader(); w.writerows(bridge)

    os.makedirs(os.path.join(ROOT, "output/datasets/transport_canada_recalls"), exist_ok=True)
    open(f"{ROOT}/output/datasets/transport_canada_recalls/_manifest.jsonl", "w").write(json.dumps(
        {"source_id": "transport_canada_recalls", "slice_key": "full_monthly", "status": "ok",
         "rows": len(ca), "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
         "saved_as": "output/datasets/tables/fact_recall_campaign_ca.csv"}) + "\n")
    disagree = sum(1 for b in bridge if b["value_disagreement_flag"] == "true")
    print(f"TC vehicle recalls: {len(ca)} | bridge matches: {len(bridge)} "
          f"(distinct make/model/yr keys: {len(matched_keys)}) | unit-count disagreements: {disagree}")


if __name__ == "__main__":
    main()
