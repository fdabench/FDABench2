#!/usr/bin/env python3
import argparse, csv, json, os, sys, time, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "output/datasets/procurement/raw/find_a_tender_saas_awards")
TBL = os.path.join(ROOT, "output/datasets/procurement/tables/fact_fts_award")
START = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages?limit=100"
KW = ("saas", "cloud", "software", "hosted software", "g-cloud", "gcloud",
      "software as a service", "digital marketplace", "platform as a service")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "datacollect/uk_gcloud_saas"})
    for a in range(6):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = int(e.headers.get("Retry-After", 0) or 0) or 30 * (a + 1)
                time.sleep(min(wait, 120)); continue
            time.sleep(3 * (a + 1))
        except Exception:
            time.sleep(3 * (a + 1))
    return None


def is_it(rel):
    txt = ((rel.get("tender", {}) or {}).get("title", "") + " " +
           (rel.get("tender", {}) or {}).get("description", "")).lower()
    if any(k in txt for k in KW):
        return True
    cls = (rel.get("tender", {}) or {}).get("classification", {}) or {}
    ids = [cls.get("id", "")]
    for ac in (rel.get("tender", {}) or {}).get("additionalClassifications", []) or []:
        ids.append(ac.get("id", ""))
    for it in (rel.get("tender", {}) or {}).get("items", []) or []:
        ids.append((it.get("classification", {}) or {}).get("id", ""))
    return any(str(c).startswith(("48", "72")) for c in ids if c)


BASE = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"


def month_windows(start, end):
    y, m = map(int, start.split("-")); ey, em = map(int, end.split("-"))
    while (y, m) <= (ey, em):
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        yield f"{y}-{m:02d}", f"{y}-{m:02d}-01T00:00:00", f"{ny}-{nm:02d}-01T00:00:00"
        y, m = ny, nm


def harvest_window(label, ufrom, uto, pages_cap, kept, raw_dir):
    url = f"{BASE}?limit=100&updatedFrom={ufrom}&updatedTo={uto}"
    page, scanned, wk = 0, 0, 0
    while url and page < pages_cap:
        pkg = fetch(url)
        if not pkg:
            break
        rels = pkg.get("releases", [])
        if not rels:
            break
        open(os.path.join(raw_dir, f"{label}_p{page:03d}.json"), "w").write(json.dumps(pkg))
        for rel in rels:
            scanned += 1
            awards = rel.get("awards") or []
            if not awards or not is_it(rel):
                continue
            buyer = rel.get("buyer", {}) or {}
            t = rel.get("tender", {}) or {}
            cls = (t.get("classification", {}) or {}).get("id", "")
            rd = (rel.get("date", "") or "")[:10]
            for aw in awards:
                if aw.get("status") and aw["status"] != "active":
                    continue
                val = aw.get("value", {}) or {}
                sup = (aw.get("suppliers") or [{}])
                kept.append({
                    "ocid": rel.get("ocid", ""), "release_id": rel.get("id", ""),
                    "published_date": rd, "award_date": (aw.get("date", "") or "")[:10],
                    "buyer_name": buyer.get("name", ""), "buyer_id": buyer.get("id", ""),
                    "supplier_name": sup[0].get("name", "") if sup else "",
                    "supplier_id": sup[0].get("id", "") if sup else "",
                    "award_value_gbp": val.get("amount", ""),
                    "award_value_gross_gbp": val.get("amountGross", ""),
                    "currency": val.get("currency", ""), "cpv": cls,
                    "title": t.get("title", ""),
                }); wk += 1
        url = (pkg.get("links") or {}).get("next")
        page += 1
        time.sleep(1.2)
    return page, scanned, wk, (url is not None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-month", default="2021-01")
    ap.add_argument("--end-month", default="2026-06")
    ap.add_argument("--pages-cap", type=int, default=40, help="max pages per month window")
    ap.add_argument("--max-pages", type=int, default=0, help="(legacy, ignored)")
    args = ap.parse_args()
    os.makedirs(RAW, exist_ok=True); os.makedirs(TBL, exist_ok=True)

    kept, log = [], []
    for label, ufrom, uto in month_windows(args.start_month, args.end_month):
        p, sc, wk, trunc = harvest_window(label, ufrom, uto, args.pages_cap, kept, RAW)
        log.append({"window": label, "pages": p, "scanned": sc, "kept": wk, "truncated": trunc})
        print(f"  {label}: pages={p} scanned={sc} kept_it_awards={wk} truncated={trunc}", flush=True)

    seen, ded = set(), []
    for r in kept:
        k = (r["ocid"], r["supplier_name"])
        if k in seen:
            continue
        seen.add(k); ded.append(r)
    cols = ["ocid", "release_id", "published_date", "award_date", "buyer_name", "buyer_id",
            "supplier_name", "supplier_id", "award_value_gbp", "award_value_gross_gbp",
            "currency", "cpv", "title"]
    out = os.path.join(TBL, "backfill_2021_2026.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(ded)
    json.dump({"start": args.start_month, "end": args.end_month, "pages_cap": args.pages_cap,
               "kept_raw": len(kept), "kept_dedup": len(ded), "windows": log,
               "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()},
              open(os.path.join(RAW, "_manifest.json"), "w"), indent=2)
    print(f"DONE windows={len(log)} kept_dedup={len(ded)} -> {out}")


if __name__ == "__main__":
    main()
