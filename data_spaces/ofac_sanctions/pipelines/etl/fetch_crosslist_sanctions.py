#!/usr/bin/env python3
import csv, json, os, re, sys, urllib.request, datetime, xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TBL = lambda layer: os.path.join(ROOT, f"output/datasets/{layer}/tables")
RAW = lambda layer: os.path.join(ROOT, f"output/datasets/{layer}/raw")
SDN = os.path.join(ROOT, "output/datasets/sdn_designation/tables/ofac_sdn_list/fact_sdn_entity.csv")
UA = "Mozilla/5.0 datacollect"
UN_URL = "https://scsanctions.un.org/resources/xml/en/consolidated.xml"
UK_URL = "https://ofsistorage.blob.core.windows.net/publishlive/2022format/ConList.csv"
EU_URL = "https://webgate.ec.europa.eu/fsd/fsf/public/files/csvFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw"
csv.field_size_limit(10_000_000)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for a in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except Exception:
            import time; time.sleep(3 * (a + 1))
    return None


def nrm(s):
    s = (s or "").upper()
    s = re.sub(r"\b(LTD|LIMITED|LLC|INC|CO|COMPANY|CORP|THE|AL|AL-|EL)\b", " ", s)
    return re.sub(r"[^A-Z0-9]", "", s)


def save_raw(layer, name, data):
    os.makedirs(RAW(layer), exist_ok=True)
    open(os.path.join(RAW(layer), name), "wb").write(data)


def write(layer, table, cols, rows):
    os.makedirs(TBL(layer), exist_ok=True)
    with open(os.path.join(TBL(layer), f"{table}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader()
        for r in rows: w.writerow({c: r.get(c, "") for c in cols})


def parse_un(data):
    root = ET.fromstring(data)
    rows = []
    def txt(el, tag):
        e = el.find(tag); return (e.text or "").strip() if e is not None else ""
    for ind in root.findall(".//INDIVIDUAL"):
        nm = " ".join(filter(None, [txt(ind, "FIRST_NAME"), txt(ind, "SECOND_NAME"),
                                    txt(ind, "THIRD_NAME"), txt(ind, "FOURTH_NAME")]))
        rows.append({"un_reference": txt(ind, "REFERENCE_NUMBER"), "name": nm, "entity_type": "individual",
                     "un_list_type": txt(ind, "UN_LIST_TYPE"), "listed_on": txt(ind, "LISTED_ON"),
                     "nationality": "", "comments": txt(ind, "COMMENTS1")[:300]})
    for ent in root.findall(".//ENTITY"):
        rows.append({"un_reference": txt(ent, "REFERENCE_NUMBER"), "name": txt(ent, "FIRST_NAME"),
                     "entity_type": "entity", "un_list_type": txt(ent, "UN_LIST_TYPE"),
                     "listed_on": txt(ent, "LISTED_ON"), "nationality": "", "comments": txt(ent, "COMMENTS1")[:300]})
    return rows


def parse_uk(data):
    rows = []
    rdr = csv.DictReader(data.decode("utf-8", "ignore").splitlines()[1:])
    for r in rdr:
        nm = " ".join(filter(None, [(r.get(f"Name {i}") or "").strip() for i in (1, 2, 3, 4, 5, 6)]))
        rows.append({"uk_group_id": (r.get("Group ID") or "").strip(), "name": nm,
                     "entity_type": (r.get("Group Type") or "").strip().lower(),
                     "regime": (r.get("Regime") or r.get("OFSI Group Type") or "").strip(),
                     "dob": (r.get("DOB") or "").strip(), "nationality": (r.get("Nationality") or "").strip(),
                     "listed_on": (r.get("Listed On") or r.get("Last Updated") or "").strip()})
    return rows


def parse_eu(data):
    rows = []
    txt = data.decode("utf-8", "ignore")
    delim = ";" if txt[:2000].count(";") > txt[:2000].count(",") else ","
    rdr = csv.DictReader(txt.splitlines(), delimiter=delim)
    for r in rdr:
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k}
        nm = (low.get("naal_wholename") or low.get("name_1") or low.get("wholename")
              or low.get("namealias_wholename") or "")
        if not nm:
            nm = " ".join(filter(None, [low.get("naal_firstname", ""), low.get("naal_lastname", "")]))
        rows.append({"eu_reference": low.get("entity_logical_id") or low.get("entity_eu_reference_number") or "",
                     "name": nm, "entity_type": low.get("entity_subjecttype") or low.get("subjecttype") or "",
                     "regime": low.get("entity_regulation_programme") or low.get("programme") or "",
                     "listed_on": low.get("entity_regulation_publicationdate") or low.get("publicationdate") or "",
                     "country": low.get("addr_countrydescription") or ""})
    return rows


def main():
    out = {}
    d = fetch(UN_URL); save_raw("un_designation", "consolidated.xml", d)
    un = parse_un(d)
    write("un_designation", "fact_un_sanction_entity",
          ["un_reference", "name", "entity_type", "un_list_type", "listed_on", "nationality", "comments"], un)
    out["un"] = un
    d = fetch(UK_URL); save_raw("uk_designation", "ConList.csv", d)
    uk = parse_uk(d)
    write("uk_designation", "fact_uk_sanction_entity",
          ["uk_group_id", "name", "entity_type", "regime", "dob", "nationality", "listed_on"], uk)
    out["uk"] = uk
    d = fetch(EU_URL); save_raw("eu_designation", "eu_full_list.csv", d)
    eu = parse_eu(d)
    write("eu_designation", "fact_eu_sanction_entity",
          ["eu_reference", "name", "entity_type", "regime", "listed_on", "country"], eu)
    out["eu"] = eu

    sdn = {}
    with open(SDN) as f:
        for r in csv.DictReader(f):
            k = nrm(r["primary_name"])
            if k: sdn.setdefault(k, r["primary_name"])
    bridge = []
    for lst, rows in out.items():
        for r in rows:
            k = nrm(r["name"])
            if not k: continue
            on_ofac = k in sdn
            bridge.append({"crosslist_id": f"{lst}:{k[:40]}", "norm_name": k, "list": lst,
                           "list_name": r["name"], "on_ofac_sdn": "true" if on_ofac else "false",
                           "ofac_primary_name": sdn.get(k, ""), "match_strength": "moderate" if on_ofac else "n/a",
                           "extracted_at": "2026-06-26"})
    os.makedirs(TBL("sdn_designation"), exist_ok=True)
    write("sdn_designation", "bridge_crosslist_entity",
          ["crosslist_id", "norm_name", "list", "list_name", "on_ofac_sdn", "ofac_primary_name",
           "match_strength", "extracted_at"], bridge)
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for layer, sid, n in [("un_designation", "un_consolidated_list", len(un)),
                          ("uk_designation", "uk_ofsi_consolidated_list", len(uk)),
                          ("eu_designation", "eu_consolidated_list", len(eu))]:
        open(os.path.join(ROOT, f"output/datasets/{layer}/_manifest.jsonl"), "w").write(json.dumps(
            {"source_id": sid, "slice_key": "2026-06", "status": "ok", "rows": n, "retrieved_at": ts}) + "\n")
    overlap = sum(1 for b in bridge if b["on_ofac_sdn"] == "true")
    on_ofac_names = {b["norm_name"] for b in bridge if b["on_ofac_sdn"] == "true"}
    print(f"UN={len(un)} UK={len(uk)} EU={len(eu)} | bridge rows={len(bridge)} "
          f"| matched-to-OFAC rows={overlap} | distinct overlapping entities={len(on_ofac_names)}")


if __name__ == "__main__":
    main()
