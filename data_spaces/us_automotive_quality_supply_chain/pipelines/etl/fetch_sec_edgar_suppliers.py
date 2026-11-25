#!/usr/bin/env python3
import csv, json, os, time, urllib.request, urllib.parse, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "output/datasets/supply_chain/raw")
TBL = os.path.join(ROOT, "output/datasets/tables")
DOC = os.path.join(ROOT, "output/documents/supply_chain/sec_edgar_oem_suppliers")
UA = "datacollect research@example.org"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
FTS = "https://efts.sec.gov/LATEST/search-index"

OEM_NAMES = ["FORD MOTOR", "GENERAL MOTORS", "TESLA", "RIVIAN", "LUCID GROUP",
             "PACCAR", "HARLEY-DAVIDSON", "NIKOLA", "FERRARI", "STELLANTIS",
             "TOYOTA MOTOR", "HONDA MOTOR"]
PHRASES = {
    "single source": ("unspecified", "true"),
    "sole supplier": ("unspecified", "true"),
    "semiconductor": ("electronics_semiconductor", "false"),
    "battery cell": ("battery", "false"),
    "supplied by": ("unspecified", "false"),
    "key supplier": ("unspecified", "false"),
}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for a in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(2 * (a + 1))
    return None


def main():
    os.makedirs(RAW, exist_ok=True); os.makedirs(TBL, exist_ok=True); os.makedirs(DOC, exist_ok=True)
    tk = get(TICKERS) or {}
    oems = []
    for v in tk.values():
        t = v["title"].upper()
        for nm in OEM_NAMES:
            if nm in t:
                oems.append({"cik": f"{int(v['cik_str']):010d}", "oem_name": v["title"],
                             "ticker": v["ticker"], "matched_name": nm}); break
    seen = {};
    for o in oems: seen.setdefault(o["cik"], o)
    oems = list(seen.values())

    disclosures = []
    for o in oems:
        for phrase, (fam, ss) in PHRASES.items():
            q = urllib.parse.quote(f'"{phrase}"')
            url = f"{FTS}?q={q}&forms=10-K&ciks={o['cik']}"
            d = get(url); time.sleep(0.3)
            if not d:
                continue
            hits = d.get("hits", {}).get("hits", [])
            for h in hits[:8]:
                s = h.get("_source", {})
                acc = (h.get("_id") or "").split(":")[0]
                disclosures.append({
                    "disclosure_id": f"{o['cik']}:{acc}:{phrase.replace(' ','_')}",
                    "cik": o["cik"], "oem_name": o["oem_name"],
                    "filing_type": s.get("root_form") or s.get("file_type") or "10-K",
                    "filing_date": s.get("file_date", ""), "filing_month": (s.get("file_date") or "")[:7],
                    "accession_number": acc, "supplier_name": "",
                    "component_family": fam, "relationship_type": phrase,
                    "single_source_flag": ss,
                    "snippet": " ".join(s.get("display_names", []))[:200],
                    "source_url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={o['cik']}",
                    "extracted_at": "2026-06-26", "bridge_confidence": "weak"})
    with open(f"{TBL}/dim_oem.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["cik", "oem_name", "ticker", "sic_code",
                                       "matched_manufacturer_name", "match_strength", "extracted_at"])
        for o in oems:
            w.writerow([o["cik"], o["oem_name"], o["ticker"], "", o["matched_name"], "moderate", "2026-06-26"])
    cols = ["disclosure_id", "cik", "oem_name", "filing_type", "filing_date", "filing_month",
            "accession_number", "supplier_name", "component_family", "relationship_type",
            "single_source_flag", "snippet", "source_url", "extracted_at", "bridge_confidence"]
    with open(f"{TBL}/fact_oem_supplier_disclosure.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(disclosures)
    os.makedirs(os.path.join(ROOT, "output/datasets/supply_chain"), exist_ok=True)
    open(f"{ROOT}/output/datasets/supply_chain/_manifest.jsonl", "w").write(json.dumps(
        {"source_id": "sec_edgar_oem_suppliers", "slice_key": "fts_2026-06", "status": "ok",
         "rows": len(disclosures), "binds_demand": ["timeline:sec_supplier_disclosure_declared"],
         "saved_as": "output/datasets/tables/fact_oem_supplier_disclosure.csv",
         "url": "https://efts.sec.gov/LATEST/search-index",
         "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
    ss = sum(1 for d in disclosures if d["single_source_flag"] == "true")
    print(f"OEMs resolved: {len(oems)} | disclosures: {len(disclosures)} | single-source: {ss}")


if __name__ == "__main__":
    main()
