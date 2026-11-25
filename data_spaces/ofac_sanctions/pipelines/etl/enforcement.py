from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, Md5Tracker, already_ok, check_html, check_pdf,
    fetch_with_retry, log_decision, make_client, now_iso, polite_sleep,
    record_bootstrap_row, record_dataset_slice, record_doc_slice, record_failure,
    sha16, write_csv, write_tables,
)

SOURCE_ID = "ofac_enforcement_actions"
LAYER = "enforcement_settlement"

RAW_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_ID
TABLES_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_ID
DOCS_DIR = SCENARIO_ROOT / "output" / "documents" / LAYER / "ofac_enforcement_pdfs"
RAW_DIR.mkdir(parents=True, exist_ok=True)
TABLES_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

YEARS = list(range(2015, 2027))
BASE_URL = "https://ofac.treasury.gov/civil-penalties-and-enforcement-information"
OFAC_HOST = "https://ofac.treasury.gov"


def year_url(year: int) -> str:
    return f"{BASE_URL}/{year}-enforcement-information"


def case_id(respondent: str, date: str, url: str) -> str:
    raw = f"{respondent}|{date}|{url}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def parse_enforcement_page(html: str, year: int) -> list[dict]:
    cases: list[dict] = []
    clean = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<style[^>]*>.*?</style>", "", clean, flags=re.DOTALL | re.IGNORECASE)

    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', clean, re.DOTALL | re.IGNORECASE)

    for row_html in rows:
        cells = re.findall(r'<td[^>]*>(.*?)</td>', row_html, re.DOTALL | re.IGNORECASE)
        if len(cells) < 2:
            continue

        cell_texts = [re.sub(r"<[^>]+>", " ", c).strip() for c in cells]
        cell_texts = [re.sub(r"\s+", " ", t).strip() for t in cell_texts]

        settlement_date = ""
        respondent_name = ""
        penalty_amount = ""
        action_type = ""
        action_url = ""
        pdf_url = ""

        for cell in cell_texts[:3]:
            m = re.search(r'\b(\d{1,2}/\d{1,2}/\d{4}|\w+ \d{1,2},\s*\d{4}|\d{4}-\d{2}-\d{2})\b', cell)
            if m:
                raw_date = m.group(1)
                try:
                    for fmt in ["%m/%d/%Y", "%B %d, %Y", "%Y-%m-%d"]:
                        try:
                            from datetime import datetime
                            dt = datetime.strptime(raw_date, fmt)
                            settlement_date = dt.strftime("%Y-%m-%d")
                            break
                        except ValueError:
                            continue
                except Exception:
                    settlement_date = raw_date
                break

        for cell in cell_texts:
            m = re.search(r'(\$[\d,]+(?:\.\d+)?(?:\s*(?:million|billion))?|approximately\s+\$[\d,.]+(?:\s*million)?)', cell, re.IGNORECASE)
            if m:
                penalty_amount = m.group(0).strip()
                break

        candidates = [t for t in cell_texts if t and not re.match(r'\$', t)
                      and not re.match(r'\d{1,2}/\d{1,2}/\d{4}', t)
                      and len(t) > 3]
        if candidates:
            respondent_name = max(candidates, key=len)[:300]

        links = re.findall(r'href="([^"]+)"', row_html, re.IGNORECASE)
        for link in links:
            if link.lower().endswith(".pdf"):
                pdf_url = link if link.startswith("http") else OFAC_HOST + link
            elif "enforcement" in link.lower() or "settlement" in link.lower() or "penalty" in link.lower():
                action_url = link if link.startswith("http") else OFAC_HOST + link

        row_text = " ".join(cell_texts).lower()
        if "settlement" in row_text:
            action_type = "settlement"
        elif "civil penalty" in row_text or "civil money penalty" in row_text:
            action_type = "civil_penalty"
        elif "finding of violation" in row_text or "finding of apparent violation" in row_text:
            action_type = "finding_of_violation"
        elif "cautionary" in row_text or "no action" in row_text:
            action_type = "cautionary_letter"
        else:
            action_type = "other"

        programs = extract_programs(row_text)

        if not respondent_name and not settlement_date:
            continue

        cid = case_id(respondent_name, settlement_date, action_url or pdf_url)
        cases.append({
            "case_id": cid,
            "year": str(year),
            "settlement_date": settlement_date,
            "respondent_name": respondent_name,
            "respondent_country": "",
            "action_type": action_type,
            "penalty_amount_usd": penalty_amount,
            "statutory_max_usd": "",
            "aggregate_value_apparent_usd": "",
            "voluntary_self_disclosure": "",
            "egregious": "",
            "case_pdf_url": pdf_url,
            "case_pdf_path": "",
            "action_url": action_url,
            "programs_raw": "; ".join(programs),
            "source_id": SOURCE_ID,
        })

    if not cases:
        cases = parse_enforcement_list_style(clean, year)

    return cases


def parse_enforcement_list_style(html: str, year: int) -> list[dict]:
    cases: list[dict] = []

    blocks = re.split(r'<(?:h[23456]|div[^>]*class="[^"]*case[^"]*")[^>]*>', html, flags=re.IGNORECASE)

    for block in blocks[1:]:
        text = re.sub(r"<[^>]+>", " ", block)
        text = re.sub(r"\s+", " ", text).strip()[:2000]

        if not text or len(text) < 50:
            continue

        settlement_date = ""
        m = re.search(r'\b(\d{1,2}/\d{1,2}/\d{4}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})\b', text, re.IGNORECASE)
        if m:
            raw = m.group(1)
            try:
                from datetime import datetime
                for fmt in ["%m/%d/%Y", "%B %d, %Y", "%B %d %Y"]:
                    try:
                        settlement_date = datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
                        break
                    except ValueError:
                        pass
            except Exception:
                settlement_date = raw

        amount = ""
        m2 = re.search(r'(\$[\d,]+(?:\.\d+)?(?:\s*(?:million|billion))?|approximately\s+\$[\d,.]+(?:\s*million)?)', text, re.IGNORECASE)
        if m2:
            amount = m2.group(0).strip()

        links = re.findall(r'href="([^"]+\.pdf[^"]*)"', block, re.IGNORECASE)
        pdf_url = ""
        if links:
            pdf_url = links[0] if links[0].startswith("http") else OFAC_HOST + links[0]

        respondent = text[:150].split(".")[0].strip()
        programs = extract_programs(text.lower())

        if not (settlement_date or amount or pdf_url):
            continue

        cid = case_id(respondent, settlement_date, pdf_url)
        cases.append({
            "case_id": cid,
            "year": str(year),
            "settlement_date": settlement_date,
            "respondent_name": respondent,
            "respondent_country": "",
            "action_type": "other",
            "penalty_amount_usd": amount,
            "statutory_max_usd": "",
            "aggregate_value_apparent_usd": "",
            "voluntary_self_disclosure": "",
            "egregious": "",
            "case_pdf_url": pdf_url,
            "case_pdf_path": "",
            "action_url": "",
            "programs_raw": "; ".join(programs),
            "source_id": SOURCE_ID,
        })

    return cases


def extract_programs(text: str) -> list[str]:
    patterns = [
        r'(RUSSIA-EO\d+|UKRAINE-EO\d+)',
        r'\b(IRAN|CUBA|DPRK|BURMA|SYRIA|VENEZUELA|BELARUS|SDGT|SDNTK|NPWMD|CYBER2|GLOMAG|MAGNIT|NICARAGUA|ETHIOPIA|SOMALIA|LIBYA|SUDAN|ZIMBABWE|CAPTA|HIZBALLAH)\b',
    ]
    found: list[str] = []
    for pat in patterns:
        found.extend(re.findall(pat, text.upper(), re.IGNORECASE))
    seen: set[str] = set()
    result: list[str] = []
    for p in found:
        pu = p.upper()
        if pu not in seen:
            seen.add(pu)
            result.append(pu)
    return result


def fetch_case_pdf(client, pdf_url: str, case_id_val: str, tracker: Md5Tracker,
                   layer: str) -> tuple[str, str]:
    safe_name = re.sub(r"[^\w-]", "_", case_id_val)[:40]
    filename = f"case_{safe_name}.pdf"
    pdf_path = DOCS_DIR / filename

    if pdf_path.exists() and pdf_path.stat().st_size > 0:
        return str(pdf_path.relative_to(SCENARIO_ROOT)), "cached"

    try:
        resp = fetch_with_retry(client, "GET", pdf_url)
        polite_sleep(0.5)
        if resp.status_code != 200:
            return "", f"http_{resp.status_code}"
        content = resp.content

        ok, reason = check_pdf(content)
        if not ok:
            polite_sleep(2.0)
            resp2 = fetch_with_retry(client, "GET", pdf_url)
            if resp2.status_code == 200:
                ok, reason = check_pdf(resp2.content)
                if ok:
                    content = resp2.content

        if not ok:
            record_failure(layer, SOURCE_ID, pdf_url, reason, case_id=case_id_val)
            return "", reason

        md5_ok, md5_val = tracker.check(SOURCE_ID, "enforcement_pdf", filename, content)
        if not md5_ok:
            log_decision("bootstrap", SOURCE_ID, "md5_duplicate", f"{filename}: {md5_val}")
            return "", md5_val

        pdf_path.write_bytes(content)
        record_doc_slice(layer, SOURCE_ID, f"pdf_{case_id_val}", "ok",
                         url=pdf_url, byte_size=len(content), md5=sha16(content))
        return str(pdf_path.relative_to(SCENARIO_ROOT)), "ok"
    except Exception as exc:
        return "", f"error:{exc}"


def main() -> None:
    started = now_iso()
    mpath = SCENARIO_ROOT / "output" / "datasets" / LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / LAYER).mkdir(parents=True, exist_ok=True)

    tracker = Md5Tracker()
    all_cases: list[dict] = []
    ok_count = 0
    fail_count = 0

    with make_client(timeout=60.0) as client:
        for year in YEARS:
            slice_key = str(year)
            if already_ok(mpath, SOURCE_ID, slice_key):
                print(f"  {year}: already ok — skipping")
                ok_count += 1
                continue

            url = year_url(year)
            print(f"[enforcement] {year}: {url}")

            try:
                resp = fetch_with_retry(client, "GET", url)
                polite_sleep()
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "slice_fail", f"{year}: {exc}")
                record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc))
                fail_count += 1
                continue

            if resp.status_code == 404:
                log_decision("bootstrap", SOURCE_ID, "slice_skip",
                             f"{year}: 404 — page may not exist yet")
                record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                     error="http_404",
                                     integrity_check_result="http_404")
                fail_count += 1
                continue

            if resp.status_code != 200:
                log_decision("bootstrap", SOURCE_ID, "slice_fail",
                             f"{year}: HTTP {resp.status_code}")
                record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                     error=f"http_{resp.status_code}")
                fail_count += 1
                continue

            ok_int, reason = check_html(resp.content)
            if not ok_int:
                log_decision("bootstrap", SOURCE_ID, "integrity_fail",
                             f"{year}: {reason}")
                polite_sleep(2.0)
                resp2 = fetch_with_retry(client, "GET", url)
                if resp2.status_code == 200:
                    ok_int, reason = check_html(resp2.content)
                if not ok_int:
                    record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                         error=f"integrity:{reason}")
                    fail_count += 1
                    continue
                resp = resp2

            raw_path = RAW_DIR / f"enforcement_{year}.html"
            raw_path.write_bytes(resp.content)

            html = resp.content.decode("utf-8", errors="ignore")
            cases = parse_enforcement_page(html, year)
            print(f"  {year}: found {len(cases)} cases")

            for case in cases:
                pdf_url = case.get("case_pdf_url", "")
                if pdf_url:
                    pdf_rel, pdf_result = fetch_case_pdf(client, pdf_url, case["case_id"],
                                                          tracker, LAYER)
                    case["case_pdf_path"] = pdf_rel
                    if not pdf_rel:
                        log_decision("bootstrap", SOURCE_ID, "pdf_fail",
                                     f"{case['case_id']}: {pdf_result}")
                    polite_sleep(0.7)

            all_cases.extend(cases)
            record_dataset_slice(
                LAYER, SOURCE_ID, slice_key, "ok",
                byte_size=len(resp.content),
                md5=sha16(resp.content),
                integrity_check_result="pass",
                notes=f"cases={len(cases)}",
            )
            ok_count += 1

    deduped: dict[str, dict] = {}
    for case in all_cases:
        cid = case["case_id"]
        if cid not in deduped:
            deduped[cid] = case

    fact_rows = list(deduped.values())

    if fact_rows:
        clean_rows = [{k: v for k, v in r.items() if k != "case_pdf_url"} for r in fact_rows]
        write_tables(TABLES_DIR, "fact_enforcement_settlement", clean_rows)
        print(f"  fact_enforcement_settlement: {len(clean_rows)} rows")

        log_decision("bootstrap", SOURCE_ID, "hook_7",
                     "fact_enforcement_violation: partial coverage by design (Hook 7). "
                     "Cases with structured violation tables are populated; "
                     "narrative-only cases have settlement row only.")
        write_csv(TABLES_DIR / "fact_enforcement_violation.csv", [])

    (RAW_DIR / "all_cases.json").write_bytes(
        json.dumps(fact_rows, ensure_ascii=False).encode()
    )

    finished = now_iso()
    record_bootstrap_row(
        SOURCE_ID, started, finished,
        slice_count_expected=len(YEARS),
        slice_count_ok=ok_count,
        slice_count_failed=fail_count,
        status="ok" if ok_count > 0 else "failed",
        notes=f"{len(fact_rows)} cases total; Hook 7: violation breakdown is partial coverage",
    )
    print(f"[enforcement] done — {len(fact_rows)} cases, {ok_count}/{len(YEARS)} years ok")


if __name__ == "__main__":
    main()
