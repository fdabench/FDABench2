#!/usr/bin/env python3
import csv, os, re, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "output/datasets/card_terms/raw")
TBL = os.path.join(ROOT, "output/datasets/card_terms/tables")
URL = "https://files.consumerfinance.gov/f/documents/cfpb_tccp-data_2025-12-31.xlsx"
UA = "datacollect research@example.org"


def clean(v):
    if v is None:
        return ""
    s = str(v).strip()
    m = re.match(r'^="(.*)"$', s)
    return m.group(1) if m else s


def main():
    os.makedirs(RAW, exist_ok=True); os.makedirs(TBL, exist_ok=True)
    xlsx = os.path.join(RAW, "tccp_2025-12-31.xlsx")
    if not (os.path.exists(xlsx) and os.path.getsize(xlsx) > 10000):
        req = urllib.request.Request(URL, headers={"User-Agent": UA})
        open(xlsx, "wb").write(urllib.request.urlopen(req, timeout=60).read())

    import openpyxl
    ws = openpyxl.load_workbook(xlsx, read_only=True)[0] if False else \
        openpyxl.load_workbook(xlsx, read_only=True).active
    rows = list(ws.iter_rows(values_only=True))

    hdr_i = next(i for i, r in enumerate(rows)
                 if any(c and str(c).strip() == "Institution Name" for c in r))
    header = [clean(c) for c in rows[hdr_i]]
    keep = [i for i, h in enumerate(header) if h]
    cols = [header[i] for i in keep]
    out = []
    for r in rows[hdr_i + 1:]:
        if not any(c is not None and str(c).strip() for c in r):
            continue
        out.append([clean(r[i]) if i < len(r) else "" for i in keep])

    with open(os.path.join(TBL, "fact_cc_terms_survey.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(cols); w.writerows(out)
    import json
    open(os.path.join(ROOT, "output/datasets/card_terms/_manifest.jsonl"), "w").write(json.dumps(
        {"source_id": "cfpb_tccp_survey", "slice_key": "2025-12", "status": "ok",
         "rows": len(out), "cols": len(cols), "raw": "raw/tccp_2025-12-31.xlsx",
         "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
    print(f"TCCP: {len(out)} rows x {len(cols)} cols (header row {hdr_i}); xlsx preserved in raw/")


if __name__ == "__main__":
    main()
