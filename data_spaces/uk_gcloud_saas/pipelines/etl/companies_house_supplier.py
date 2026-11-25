#!/usr/bin/env python3
import argparse, base64, csv, json, os, re, sys, time, urllib.request, urllib.parse, datetime, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL = os.path.join(ROOT, "output/datasets/procurement/tables/fact_procurement_award_panel/2026-05.csv")
RAW = os.path.join(ROOT, "output/datasets/supplier/raw/companies_house_supplier")
TBL = os.path.join(ROOT, "output/datasets/supplier/tables")
API = "https://api.company-information.service.gov.uk"
SLICE = "2026-06"
THROTTLE = 0.45


def get_key():
    k = os.environ.get("COMPANIES_HOUSE_API_KEY")
    if k: return k.strip()
    p = os.path.join(ROOT, ".ch_api_key")
    if os.path.exists(p): return open(p).read().strip()
    sys.exit("ERROR: no Companies House API key ($COMPANIES_HOUSE_API_KEY or .ch_api_key)")


def call(path, key):
    url = API + path
    req = urllib.request.Request(url, headers={
        "Authorization": "Basic " + base64.b64encode((key + ":").encode()).decode(),
        "User-Agent": "datacollect/uk_gcloud_saas"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(5 * (attempt + 1)); continue
            if e.code == 404:
                return None
            time.sleep(1.5 * (attempt + 1))
        except Exception:
            time.sleep(1.5 * (attempt + 1))
    return None


def norm(s):
    s = (s or "").upper()
    s = re.sub(r"\b(LIMITED|LTD|LLP|PLC|UK|GROUP|HOLDINGS)\b", "", s)
    return re.sub(r"[^A-Z0-9 ]", "", s).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top-n", type=int, default=200)
    args = ap.parse_args()
    key = get_key()
    os.makedirs(RAW, exist_ok=True)
    os.makedirs(TBL + "/dim_company", exist_ok=True)
    os.makedirs(TBL + "/fact_company_event", exist_ok=True)

    cnt = collections.Counter()
    with open(PANEL) as f:
        for row in csv.DictReader(f):
            s = (row.get("supplier_name") or "").strip()
            if s and s.lower() not in ("", "n/a", "redacted", "not applicable"):
                cnt[s] += 1
    suppliers = [s for s, _ in cnt.most_common(args.top_n)]
    print(f"resolving {len(suppliers)} of {len(cnt)} distinct suppliers (top by award count)")

    companies, events = [], []
    matched = 0
    for i, name in enumerate(suppliers):
        sr = call("/search/companies?" + urllib.parse.urlencode({"q": name, "items_per_page": 5}), key)
        time.sleep(THROTTLE)
        best = None
        if sr and sr.get("items"):
            nn = norm(name)
            for it in sr["items"]:
                if norm(it.get("title", "")) == nn:
                    best = it; break
            best = best or sr["items"][0]
        if not best:
            continue
        num = best.get("company_number")
        strength = "strong" if best is not None and norm(best.get("title", "")) == norm(name) else "weak"
        prof = call(f"/company/{num}", key)
        time.sleep(THROTTLE)
        if not prof:
            continue
        matched += 1
        open(os.path.join(RAW, f"{num}.json"), "w").write(json.dumps(prof))
        status = prof.get("company_status", "")
        diss = prof.get("date_of_cessation", "")
        companies.append([num, prof.get("company_name", ""), status,
                          prof.get("date_of_creation", ""), diss,
                          "|".join(prof.get("sic_codes", []) or []),
                          (prof.get("registered_office_address", {}) or {}).get("postal_code", ""),
                          name, strength])
        if status and status not in ("active",):
            events.append([num, f"status_{status}", diss or "", f"company_status={status}"])
        for pn in (prof.get("previous_company_names") or []):
            events.append([num, "name_change", pn.get("ceased_on", ""),
                           f"was '{pn.get('name','')}' until {pn.get('ceased_on','')}"])
        if (i + 1) % 25 == 0:
            print(f"  {i+1}/{len(suppliers)} processed, {matched} matched, {len(events)} events")

    with open(f"{TBL}/dim_company/{SLICE}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company_number", "company_name", "company_status", "incorporation_date",
                    "dissolution_date", "sic_codes", "registered_office_postcode",
                    "matched_supplier_name", "match_strength"])
        w.writerows(companies)
    with open(f"{TBL}/fact_company_event/{SLICE}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company_number", "event_type", "event_date", "event_description"])
        w.writerows(events)

    nonactive = sum(1 for c in companies if c[2] not in ("active", ""))
    json.dump({"slice": SLICE, "suppliers_requested": len(suppliers), "matched": matched,
               "events": len(events), "non_active_companies": nonactive,
               "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()},
              open(os.path.join(RAW, "_manifest.json"), "w"), indent=2)
    print(f"OK matched={matched}/{len(suppliers)}  companies={len(companies)}  "
          f"events={len(events)}  non_active={nonactive}")


if __name__ == "__main__":
    main()
