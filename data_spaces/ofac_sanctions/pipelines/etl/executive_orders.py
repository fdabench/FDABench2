from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, Md5Tracker, already_ok, check_html, check_json, check_pdf,
    fetch_with_retry, log_decision, make_client, now_iso, polite_sleep,
    record_bootstrap_row, record_dataset_slice, record_doc_slice, record_failure,
    sha16, write_csv, write_tables,
)

SOURCE_ID = "whitehouse_executive_orders"
LAYER = "executive_authority"

RAW_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_ID
TABLES_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_ID
DOCS_DIR = SCENARIO_ROOT / "output" / "documents" / LAYER / "eo_pdfs"
RAW_DIR.mkdir(parents=True, exist_ok=True)
TABLES_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

FR_API = "https://www.federalregister.gov/api/v1/documents.json"

CURATED_EOS = [
    (12947, "1995-01-25", ["SDGT"], ""),
    (13099, "1998-08-20", ["SDGT"], ""),
    (13224, "2001-09-23", ["SDGT"], ""),
    (13268, "2002-07-02", ["SDGT"], ""),
    (13284, "2003-01-23", ["SDGT"], ""),
    (13372, "2005-02-17", ["SDGT"], ""),
    (13886, "2019-09-10", ["SDGT"], "2019-19552"),
    (12978, "1995-10-21", ["SDNTK"], ""),
    (13477, "2008-10-16", ["SDNTK"], "2008-24050"),
    (13430, "2007-05-29", ["CUBA"], ""),
    (12957, "1995-03-15", ["IRAN"], ""),
    (12959, "1995-05-06", ["IRAN"], ""),
    (13059, "1997-08-19", ["IRAN"], ""),
    (13553, "2010-09-28", ["IRAN"], "2010-25026"),
    (13574, "2011-05-23", ["IRAN"], "2011-13267"),
    (13590, "2011-11-21", ["IRAN"], "2011-30300"),
    (13599, "2012-02-05", ["IRAN"], "2012-3293"),
    (13608, "2012-05-01", ["IRAN"], "2012-10869"),
    (13622, "2012-07-30", ["IRAN"], "2012-19332"),
    (13628, "2012-10-09", ["IRAN"], "2012-25280"),
    (13645, "2013-06-03", ["IRAN"], "2013-13594"),
    (13716, "2016-01-16", ["IRAN"], "2016-1329"),
    (13660, "2014-03-06", ["UKRAINE-EO13660"], "2014-5484"),
    (13661, "2014-03-16", ["UKRAINE-EO13661"], "2014-6141"),
    (13662, "2014-03-20", ["UKRAINE-EO13662"], "2014-6387"),
    (13685, "2014-12-19", ["UKRAINE-EO13685"], "2014-30323"),
    (13694, "2015-04-01", ["CYBER2"], "2015-8160"),
    (13757, "2016-12-28", ["EO13757"], "2017-281"),
    (13848, "2018-09-12", ["EO13848"], "2018-20203"),
    (14024, "2021-04-15", ["RUSSIA-EO14024"], "2021-8098"),
    (14039, "2021-08-09", ["RUSSIA-EO14039"], "2021-17232"),
    (14066, "2022-03-08", ["RUSSIA-EO14066"], "2022-5197"),
    (14068, "2022-03-11", ["RUSSIA-EO14068"], "2022-5554"),
    (14071, "2022-04-06", ["RUSSIA-EO14071"], "2022-7757"),
    (13692, "2015-03-08", ["VENEZUELA"], "2015-5677"),
    (13808, "2017-08-24", ["VENEZUELA"], "2017-18364"),
    (13827, "2018-03-19", ["VENEZUELA"], "2018-5932"),
    (13835, "2018-05-21", ["VENEZUELA"], "2018-11366"),
    (13850, "2018-11-01", ["VENEZUELA"], "2018-24021"),
    (13857, "2019-01-28", ["VENEZUELA"], "2019-01023"),
    (13884, "2019-08-05", ["VENEZUELA"], "2019-17068"),
    (13405, "2006-06-16", ["BELARUS"], ""),
    (14038, "2021-08-09", ["BELARUS"], "2021-17373"),
    (13310, "2003-07-28", ["BURMA"], ""),
    (13448, "2007-10-19", ["BURMA"], ""),
    (13464, "2008-04-30", ["BURMA"], ""),
    (13619, "2012-07-11", ["BURMA"], "2012-17356"),
    (13651, "2013-08-06", ["BURMA"], "2013-19413"),
    (14014, "2021-02-10", ["BURMA"], "2021-03196"),
    (13466, "2008-06-26", ["DPRK"], "2008-14636"),
    (13551, "2010-08-30", ["DPRK"], "2010-21924"),
    (13570, "2011-04-18", ["DPRK"], "2011-9993"),
    (13687, "2015-01-02", ["DPRK"], "2015-00246"),
    (13722, "2016-03-15", ["DPRK"], "2016-6618"),
    (13810, "2017-09-20", ["DPRK"], "2017-20428"),
    (13685, "2014-12-19", ["MAGNIT"], "2014-30323"),
    (13818, "2017-12-20", ["GLOMAG"], "2017-27925"),
    (13757, "2016-12-28", ["CYBER2"], "2017-281"),
    (13800, "2017-05-11", ["CYBER2"], "2017-10004"),
    (13984, "2021-01-19", ["CYBER2"], "2021-01714"),
    (13382, "2005-06-28", ["NPWMD"], "2005-13214"),
    (13581, "2011-07-25", ["SDNTK"], "2011-19156"),
]


def fetch_eo_from_fr_api(client, eo_number: int, fr_doc_number: str | None) -> dict | None:
    if fr_doc_number:
        url = f"https://www.federalregister.gov/api/v1/documents/{fr_doc_number}.json"
        try:
            resp = fetch_with_retry(client, "GET", url)
            polite_sleep(0.6)
            if resp.status_code == 200:
                ok, reason = check_json(resp.content)
                if ok:
                    return resp.json()
        except Exception as exc:
            print(f"    FR doc lookup failed: {exc}")

    params = {
        "conditions[type][]": "PRESDOCU",
        "conditions[presidential_document_type][]": "executive_order",
        "conditions[executive_order_number]": str(eo_number),
        "per_page": 5,
        "fields[]": ["executive_order_number", "title", "signing_date",
                     "president", "citation", "pdf_url", "full_text_xml_url",
                     "document_number"],
    }
    try:
        resp = fetch_with_retry(client, "GET", FR_API, params=params)
        polite_sleep(0.6)
        if resp.status_code != 200:
            return None
        ok, reason = check_json(resp.content)
        if not ok:
            return None
        data = resp.json()
        results = data.get("results", [])
        if results:
            return results[0]
    except Exception as exc:
        print(f"    EO {eo_number} FR API error: {exc}")
    return None


def fetch_eo_pdf(client, pdf_url: str, eo_number: int, tracker: Md5Tracker) -> tuple[str, str]:
    filename = f"EO{eo_number}.pdf"
    pdf_path = DOCS_DIR / filename
    slice_key = f"eo_{eo_number}_pdf"

    doc_mpath = SCENARIO_ROOT / "output" / "documents" / LAYER / "eo_pdfs" / "_manifest.jsonl"
    (DOCS_DIR).mkdir(parents=True, exist_ok=True)

    if already_ok(doc_mpath, SOURCE_ID, slice_key):
        return str(pdf_path.relative_to(SCENARIO_ROOT)), "cached"

    if pdf_path.exists() and pdf_path.stat().st_size > 0:
        return str(pdf_path.relative_to(SCENARIO_ROOT)), "cached"

    try:
        resp = fetch_with_retry(client, "GET", pdf_url)
        polite_sleep(0.8)
        if resp.status_code != 200:
            return "", f"http_{resp.status_code}"
        content = resp.content

        ok, reason = check_pdf(content)
        if not ok:
            resp2 = fetch_with_retry(client, "GET", pdf_url)
            polite_sleep(1.0)
            if resp2.status_code == 200:
                content = resp2.content
                ok, reason = check_pdf(content)

        if not ok:
            record_failure(LAYER, SOURCE_ID, pdf_url, reason, eo_number=eo_number)
            return "", reason

        md5_ok, md5_val = tracker.check(SOURCE_ID, "eo_pdf", filename, content)
        if not md5_ok:
            return "", md5_val

        pdf_path.write_bytes(content)
        record_doc_slice(LAYER, SOURCE_ID, slice_key, "ok",
                         url=pdf_url, byte_size=len(content),
                         md5=sha16(content))
        return str(pdf_path.relative_to(SCENARIO_ROOT)), "ok"
    except Exception as exc:
        return "", f"error:{exc}"


def main() -> None:
    started = now_iso()
    mpath = SCENARIO_ROOT / "output" / "datasets" / LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / LAYER).mkdir(parents=True, exist_ok=True)

    if already_ok(mpath, SOURCE_ID, "all_eos"):
        print("[executive_orders] already ok — skipping")
        return

    print(f"[executive_orders] fetching {len(CURATED_EOS)} curated EOs")

    tracker = Md5Tracker()
    dim_rows: list[dict] = []
    bridge_rows: list[dict] = []
    ok_count = 0
    fail_count = 0

    seen_eos: dict[int, dict] = {}

    with make_client(timeout=60.0) as client:
        print("  fetching EO index from Federal Register API...")
        api_eos: dict[int, dict] = {}

        for yr in range(2015, 2027):
            url = FR_API
            params = {
                "conditions[type][]": "PRESDOCU",
                "conditions[presidential_document_type][]": "executive_order",
                "conditions[publication_date][gte]": f"{yr}-01-01",
                "conditions[publication_date][lte]": f"{yr}-12-31",
                "per_page": 200,
                "fields[]": ["executive_order_number", "title", "signing_date",
                             "president", "citation", "pdf_url", "document_number",
                             "agencies"],
                "order": "executive_order_number",
            }
            try:
                resp = fetch_with_retry(client, "GET", url, params=params)
                polite_sleep(0.8)
                if resp.status_code != 200:
                    continue
                ok, reason = check_json(resp.content)
                if not ok:
                    continue
                data = resp.json()
                for item in data.get("results", []):
                    eo_num = item.get("executive_order_number")
                    if eo_num:
                        api_eos[int(eo_num)] = item
                print(f"    {yr}: {len(data.get('results', []))} EOs")
            except Exception as exc:
                print(f"    {yr} fetch error: {exc}")
                log_decision("bootstrap", SOURCE_ID, "slice_fail", f"{yr}: {exc}")

        (RAW_DIR / "fr_api_eos.json").write_bytes(
            json.dumps(api_eos, default=str, ensure_ascii=False).encode()
        )

        for eo_num, signing_date, prog_codes, fr_doc in CURATED_EOS:
            if eo_num in seen_eos:
                for prog in prog_codes:
                    bridge_rows.append({"eo_number": str(eo_num), "program_code": prog})
                continue

            meta = api_eos.get(eo_num)
            if meta is None and fr_doc:
                meta = fetch_eo_from_fr_api(client, eo_num, fr_doc)
                polite_sleep()

            title = ""
            president = ""
            fr_citation = ""
            pdf_url = ""
            pdf_path_rel = ""

            if meta:
                title = meta.get("title", "")
                president = meta.get("president", {})
                if isinstance(president, dict):
                    president = president.get("name", "")
                fr_citation = meta.get("citation", "")
                pdf_url = meta.get("pdf_url", "")

            if pdf_url:
                pdf_path_rel, pdf_result = fetch_eo_pdf(client, pdf_url, eo_num, tracker)
                if not pdf_path_rel:
                    print(f"    EO {eo_num} PDF fail: {pdf_result}")
                    log_decision("bootstrap", SOURCE_ID, "pdf_fail", f"EO {eo_num}: {pdf_result}")
                polite_sleep(0.5)

            dim_row = {
                "eo_number": str(eo_num),
                "eo_title": title,
                "signing_date": signing_date,
                "signing_president": president,
                "federal_register_citation": fr_citation,
                "pdf_path": pdf_path_rel,
                "source_id": SOURCE_ID,
            }
            dim_rows.append(dim_row)
            seen_eos[eo_num] = dim_row

            for prog in prog_codes:
                bridge_rows.append({"eo_number": str(eo_num), "program_code": prog})

            ok_count += 1

    bridge_dedup = list({(r["eo_number"], r["program_code"]): r for r in bridge_rows}.values())

    if dim_rows:
        write_csv(TABLES_DIR / "dim_executive_order.csv", dim_rows)
        write_tables(TABLES_DIR, "dim_executive_order", dim_rows)
        print(f"  dim_executive_order: {len(dim_rows)} rows")
    if bridge_dedup:
        write_csv(TABLES_DIR / "bridge_eo_program.csv", bridge_dedup)
        print(f"  bridge_eo_program: {len(bridge_dedup)} rows (Hook 5: m:n)")

    record_dataset_slice(
        LAYER, SOURCE_ID, "all_eos", "ok" if dim_rows else "fail",
        byte_size=len(json.dumps(api_eos).encode()),
        md5=sha16(json.dumps(dim_rows, ensure_ascii=False).encode()),
        integrity_check_result="pass" if dim_rows else "no_rows",
        notes=f"eos={len(dim_rows)} bridge={len(bridge_dedup)}",
    )
    record_bootstrap_row(
        SOURCE_ID, started, now_iso(),
        slice_count_expected=len(CURATED_EOS),
        slice_count_ok=ok_count,
        slice_count_failed=fail_count,
        status="ok" if dim_rows else "failed",
        notes=f"Hook 5: EO-program bridge is m:n; {len(dim_rows)} EOs, {len(bridge_dedup)} bridges",
    )
    print(f"[executive_orders] done — {len(dim_rows)} EOs, {len(bridge_dedup)} program bridges")


if __name__ == "__main__":
    main()
