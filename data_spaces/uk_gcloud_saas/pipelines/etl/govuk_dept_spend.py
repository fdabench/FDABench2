#!/usr/bin/env python3
import argparse, csv, io, json, os, re, sys, time, urllib.request, datetime, calendar

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL = os.path.join(ROOT, "output/datasets/procurement/tables/fact_procurement_award_panel/2026-05.csv")
RAW = os.path.join(ROOT, "output/datasets/spending/raw/govuk_dept_spend_over25k")
TBL = os.path.join(ROOT, "output/datasets/spending/tables/fact_dept_spend_over25k")
DEPT_SLUG = {"hmrc": "hmrc", "moj": "moj", "dwp": "dwp",
             "cabinet-office": "cabinet-office", "ho": "home-office"}
MON = {i: calendar.month_name[i].lower() for i in range(1, 13)}


def fetch(url, binary=True):
    req = urllib.request.Request(url, headers={"User-Agent": "datacollect/uk_gcloud_saas"})
    for a in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except Exception:
            time.sleep(2 * (a + 1))
    return None


def find_csv(dept_slug, year, month):
    page = f"https://www.gov.uk/government/publications/{dept_slug}-spending-over-25000-{MON[month]}-{year}"
    html = fetch(page)
    if not html:
        return None, page
    m = re.search(r'https://[^"\']+\.csv', html.decode("utf-8", "ignore"))
    return (m.group(0) if m else None), page


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--depts", nargs="+", default=["hmrc", "moj", "dwp"])
    ap.add_argument("--months", default="2024-01:2024-06")
    args = ap.parse_args()
    os.makedirs(RAW, exist_ok=True); os.makedirs(TBL, exist_ok=True)

    a, b = args.months.split(":")
    y0, m0 = map(int, a.split("-")); y1, m1 = map(int, b.split("-"))
    months = []
    y, m = y0, m0
    while (y, m) <= (y1, m1):
        months.append((y, m))
        m += 1
        if m > 12: m = 1; y += 1

    gcloud = set()
    with open(PANEL) as f:
        for row in csv.DictReader(f):
            gcloud.add(norm(row.get("supplier_name")))

    out_rows, log = [], []
    for dept in args.depts:
        slug = DEPT_SLUG.get(dept, dept)
        for (y, m) in months:
            csv_url, page = find_csv(slug, y, m)
            if not csv_url:
                log.append({"dept": dept, "month": f"{y}-{m:02d}", "status": "no_csv", "page": page}); continue
            data = fetch(csv_url)
            if not data:
                log.append({"dept": dept, "month": f"{y}-{m:02d}", "status": "fetch_fail"}); continue
            open(os.path.join(RAW, f"{dept}_{y}-{m:02d}.csv"), "wb").write(data)
            try:
                rdr = csv.DictReader(io.StringIO(data.decode("utf-8", "ignore")))
                n = 0
                for r in rdr:
                    rr = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
                    sup = rr.get("supplier") or rr.get("supplier name") or ""
                    amt = rr.get("amount") or rr.get("amount (£)") or ""
                    dt = rr.get("date") or rr.get("payment date") or ""
                    out_rows.append([dept, rr.get("entity", dept), f"{y}-{m:02d}", dt, sup, amt,
                                     rr.get("expense type", ""), rr.get("description", ""),
                                     rr.get("supplier postcode", ""),
                                     "true" if norm(sup) in gcloud else "false"])
                    n += 1
                log.append({"dept": dept, "month": f"{y}-{m:02d}", "status": "ok", "rows": n})
                print(f"  {dept} {y}-{m:02d}: {n} rows")
            except Exception as e:
                log.append({"dept": dept, "month": f"{y}-{m:02d}", "status": f"parse_fail:{e}"})
            time.sleep(0.4)

    with open(os.path.join(TBL, "_firstpass.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["department", "entity", "return_month_iso", "payment_date", "supplier_name",
                    "amount_gbp", "expense_type", "description", "supplier_postcode",
                    "is_gcloud_panel_supplier"])
        w.writerows(out_rows)
    gc = sum(1 for r in out_rows if r[-1] == "true")
    json.dump({"depts": args.depts, "months": args.months, "rows": len(out_rows),
               "gcloud_supplier_rows": gc, "log": log,
               "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()},
              open(os.path.join(RAW, "_manifest.json"), "w"), indent=2)
    print(f"OK rows={len(out_rows)} gcloud_supplier_matched_rows={gc}")


if __name__ == "__main__":
    main()
