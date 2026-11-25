#!/usr/bin/env python3
import csv, json, os, collections, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TBL = os.path.join(ROOT, "output/datasets/tables")
INV = os.path.join(TBL, "fact_defect_investigation.csv")
csv.field_size_limit(10_000_000)


def ym(d):
    d = (d or "").strip()
    if len(d) >= 6 and d[:8].isdigit():
        return f"{d[:4]}-{d[4:6]}"
    return d[:7]


def main():
    seq = collections.Counter()
    rows = []
    with open(INV) as f:
        for r in csv.DictReader(f):
            camp = (r.get("recall_campaign_number") or "").strip()
            if not camp or camp.lower() in ("", "na", "none"):
                continue
            seq[camp] += 1
            rows.append({
                "nhtsa_campaign_number": camp, "amendment_seq": seq[camp],
                "amendment_date": (r.get("closed_date") or "").strip(),
                "amendment_month": ym(r.get("closed_date")),
                "change_type": "investigation_converted_to_recall",
                "prior_units_affected": "", "new_units_affected": "",
                "prior_component": r.get("component", ""), "new_component": "",
                "prior_remedy": f"investigation {r.get('action_number','')} status={r.get('status','')}",
                "new_remedy": f"recall {camp}",
                "amendment_note": (r.get("subject", "") or "")[:200],
                "source_url": "https://static.nhtsa.gov/odi/ffdd/inv/INV.txt",
                "extracted_at": "2026-06-26"})
    cols = ["nhtsa_campaign_number", "amendment_seq", "amendment_date", "amendment_month",
            "change_type", "prior_units_affected", "new_units_affected", "prior_component",
            "new_component", "prior_remedy", "new_remedy", "amendment_note", "source_url", "extracted_at"]
    with open(f"{TBL}/fact_recall_amendment.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    open(f"{ROOT}/output/datasets/nhtsa_recalls_flat/_manifest.jsonl", "a").write(json.dumps(
        {"source_id": "nhtsa_recall_amendments", "slice_key": "inv_to_recall", "status": "ok",
         "rows": len(rows), "saved_as": "output/datasets/tables/fact_recall_amendment.csv",
         "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
    multi = sum(1 for c, n in seq.items() if n > 1)
    print(f"fact_recall_amendment: {len(rows)} supersession rows | distinct campaigns: {len(seq)} "
          f"| campaigns with multiple converting investigations: {multi}")


if __name__ == "__main__":
    main()
