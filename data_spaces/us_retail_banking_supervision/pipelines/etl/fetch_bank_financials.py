#!/usr/bin/env python3
import csv, json, os, urllib.request, urllib.parse, datetime, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TBL = os.path.join(ROOT, "output/datasets/bank_financials/tables")
RAW = os.path.join(ROOT, "output/datasets/bank_financials/raw")
FDIC = "https://banks.data.fdic.gov/api/financials"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
UA = "datacollect research@example.org"

REPDTES = [f"{y}{mmdd}" for y in range(2018, 2027) for mmdd in ("0331", "0630", "0930", "1231")
           if f"{y}{mmdd}" <= "20260331"]
FIELDS = ["CERT", "NAME", "STALP", "REPDTE", "ASSET", "DEP", "NETINC", "NONII", "INTINC",
          "EINTEXP", "ROA", "ROE", "NIMY", "EQ", "NUMEMP", "DEPDOM"]
FRED_SERIES = {
    "DRCCLACBS": "credit_card_delinquency_rate_pct",
    "CORCCACBS": "credit_card_chargeoff_rate_pct",
    "DRCLACBS": "consumer_loan_delinquency_rate_pct",
    "TOTALSL": "consumer_credit_outstanding_bil",
    "REVOLSL": "revolving_consumer_credit_bil",
    "TDSP": "household_debt_service_ratio_pct",
}


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for a in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(2 * (a + 1))
    return None


def get_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for a in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception:
            time.sleep(2 * (a + 1))
    return None


def main():
    os.makedirs(TBL, exist_ok=True); os.makedirs(RAW, exist_ok=True)

    fin = []
    for rd in REPDTES:
        url = (f"{FDIC}?filters=REPDTE:{rd}&fields={','.join(FIELDS)}"
               f"&limit=10000&format=json")
        d = get_json(url)
        if not d:
            print(f"  FDIC {rd}: fetch failed"); continue
        recs = [r.get("data", r) for r in d.get("data", [])]
        for x in recs:
            x["_repdte"] = rd
            fin.append(x)
        print(f"  FDIC {rd}: {len(recs)} banks", flush=True)
        time.sleep(0.3)
    with open(os.path.join(TBL, "fact_fdic_financials_quarterly.csv"), "w", newline="") as f:
        cols = [c for c in FIELDS]
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader()
        for x in fin: w.writerow(x)
    open(os.path.join(RAW, "fdic_sample.json"), "w").write(json.dumps(fin[:50]))

    macro = []
    for sid, label in FRED_SERIES.items():
        txt = get_text(FRED + sid)
        if not txt:
            print(f"  FRED {sid}: failed"); continue
        open(os.path.join(RAW, f"fred_{sid}.csv"), "w").write(txt)
        rdr = csv.reader(txt.splitlines())
        hdr = next(rdr, None)
        n = 0
        for row in rdr:
            if len(row) < 2 or not row[1].strip() or row[1] == ".":
                continue
            macro.append({"series_id": sid, "series_label": label, "date": row[0], "value": row[1]})
            n += 1
        print(f"  FRED {sid} ({label}): {n} points", flush=True)
        time.sleep(0.3)
    with open(os.path.join(TBL, "fact_bank_macro_series.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["series_id", "series_label", "date", "value"])
        w.writeheader(); w.writerows(macro)

    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    open(os.path.join(ROOT, "output/datasets/bank_financials/_manifest.jsonl"), "w").write(
        json.dumps({"source_id": "fdic_financials", "slice_key": "2018Q1-2026Q1", "status": "ok",
                    "rows": len(fin), "retrieved_at": ts}) + "\n" +
        json.dumps({"source_id": "fred_banking_series", "slice_key": "full", "status": "ok",
                    "rows": len(macro), "retrieved_at": ts}) + "\n")
    print(f"DONE fdic_financials={len(fin)} rows ({len(REPDTES)} quarters) | "
          f"fred_macro={len(macro)} rows ({len(FRED_SERIES)} series)")


if __name__ == "__main__":
    main()
