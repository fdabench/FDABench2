from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, already_ok, check_html, check_json,
    fetch_with_retry, log_decision, make_client, now_iso, polite_sleep,
    record_bootstrap_row, record_dataset_slice, record_failure, sha16, write_csv, write_tables,
)

SOURCE_ID = "ofac_faqs"
LAYER = "faq_guidance"
SNAPSHOT_KEY = "snapshot_2026-04"
SNAPSHOT_DATE = "2026-04-30"

RAW_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_ID
TABLES_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_ID
RAW_DIR.mkdir(parents=True, exist_ok=True)
TABLES_DIR.mkdir(parents=True, exist_ok=True)

FAQ_JSON_CANDIDATES = [
    "https://ofac.treasury.gov/faqs/all",
    "https://ofac.treasury.gov/api/faqs",
    "https://ofac.treasury.gov/faqs?_format=json",
]
FAQ_HTML = "https://ofac.treasury.gov/faqs/all-faqs"


def try_json_endpoint(client) -> list[dict] | None:
    for url in FAQ_JSON_CANDIDATES:
        try:
            print(f"  trying {url}")
            resp = fetch_with_retry(client, "GET", url,
                                    headers={"Accept": "application/json, text/html, */*"})
            polite_sleep()
            if resp.status_code != 200:
                print(f"    HTTP {resp.status_code} — trying next")
                continue
            ct = resp.headers.get("content-type", "")
            if "json" not in ct and not resp.content.strip().startswith(b"[") and not resp.content.strip().startswith(b"{"):
                print(f"    content-type {ct!r} — not JSON")
                continue
            ok, reason = check_json(resp.content)
            if not ok:
                print(f"    JSON integrity fail: {reason}")
                continue
            data = resp.json()
            if isinstance(data, list) and len(data) > 0:
                print(f"    got {len(data)} FAQ entries from JSON")
                (RAW_DIR / "faqs_raw.json").write_bytes(resp.content)
                return data
            if isinstance(data, dict):
                for key in ("data", "faqs", "items", "results"):
                    if key in data and isinstance(data[key], list):
                        items = data[key]
                        print(f"    got {len(items)} FAQ entries (key={key!r})")
                        (RAW_DIR / "faqs_raw.json").write_bytes(resp.content)
                        return items
        except Exception as exc:
            print(f"    error: {exc}")
            continue
    return None


def scrape_faq_html(client) -> list[dict]:
    url = FAQ_HTML
    try:
        print(f"  scraping: {url}")
        resp = fetch_with_retry(client, "GET", url)
        polite_sleep()
        if resp.status_code != 200:
            print(f"    HTTP {resp.status_code}")
            return []
        ok, reason = check_html(resp.content)
        if not ok:
            print(f"    HTML integrity fail: {reason}")
            return []
        raw_path = RAW_DIR / "faq_all.html"
        raw_path.write_bytes(resp.content)
        text = resp.content.decode("utf-8", errors="ignore")
        return parse_faq_html(text)
    except Exception as exc:
        print(f"    error: {exc}")
        return []


def parse_faq_html(html: str) -> list[dict]:
    faqs: list[dict] = []

    blocks = re.split(r'(?=<div[^>]*class=\"[^\"]*ofac-faq-item[^\"]*\")', html)

    for block in blocks:
        if "ofac-faq-item" not in block:
            continue

        faq_id = ""
        question_text = ""
        h2_match = re.search(
            r'<h2[^>]*>.*?<a[^>]+href="/faqs/(\d+)"[^>]*>(.*?)</a>',
            block, re.DOTALL | re.IGNORECASE
        )
        if h2_match:
            faq_id = h2_match.group(1)
            question_text = re.sub(r"<[^>]+>", "", h2_match.group(2)).strip()
            question_text = re.sub(r"^\d+\.\s*", "", question_text).strip()
            question_text = re.sub(r"\s+", " ", question_text).strip()

        if not faq_id:
            continue

        answer_match = re.search(
            r'<div[^>]*class="[^"]*views-field-field-answer[^"]*"[^>]*>(.*?)</div>\s*</div>',
            block, re.DOTALL | re.IGNORECASE
        )
        answer_text = ""
        last_updated = ""
        if answer_match:
            answer_html = answer_match.group(1)
            date_match = re.search(r'Date Updated:\s*([A-Za-z]+ \d+, \d{4})', answer_html, re.IGNORECASE)
            if date_match:
                raw_date = date_match.group(1)
                try:
                    from datetime import datetime
                    last_updated = datetime.strptime(raw_date, "%B %d, %Y").strftime("%Y-%m-%d")
                except ValueError:
                    last_updated = raw_date
            answer_text = re.sub(r"<[^>]+>", " ", answer_html)
            answer_text = re.sub(r"\s+", " ", answer_text).strip()

        topic_match = re.search(
            r'<div[^>]*class="[^"]*views-field-field-topic[^"]*"[^>]*>(.*?)</div>',
            block, re.DOTALL | re.IGNORECASE
        )
        programs_raw = ""
        if topic_match:
            programs_raw = re.sub(r"<[^>]+>", "", topic_match.group(1)).strip()

        faqs.append({
            "faq_id": faq_id,
            "release_date": "",
            "last_updated_date": last_updated,
            "question_text": question_text,
            "answer_text": answer_text,
            "programs_raw": programs_raw,
        })

    return faqs


def normalize_faqs(raw_faqs: list[dict], source: str) -> tuple[list[dict], list[dict]]:
    facts: list[dict] = []
    bridges: list[dict] = []

    for item in raw_faqs:
        if "id" in item:
            faq_id = str(item.get("id") or item.get("faq_number") or "")
        elif "faq_id" in item:
            faq_id = str(item["faq_id"]).strip().lstrip("#").strip()
        else:
            faq_id = str(item.get("nid") or item.get("number") or "")

        if not faq_id:
            continue

        question = (item.get("question") or item.get("question_text") or
                    item.get("title") or "").strip()
        answer = (item.get("answer") or item.get("answer_text") or
                  item.get("body") or "").strip()
        release_date = (item.get("date") or item.get("release_date") or
                        item.get("created") or "").strip()
        last_updated = (item.get("last_updated") or item.get("changed") or "").strip()

        if "<" in answer:
            answer = re.sub(r"<[^>]+>", " ", answer)
            answer = re.sub(r"\s+", " ", answer).strip()

        facts.append({
            "faq_id": faq_id,
            "release_date": release_date,
            "last_updated_date": last_updated,
            "question_text": question,
            "answer_text": answer,
            "source_id": SOURCE_ID,
        })

        programs_raw = (item.get("programs") or item.get("program") or
                        item.get("programs_raw") or item.get("field_program") or "")
        if isinstance(programs_raw, list):
            prog_list = [str(p).strip() for p in programs_raw if p]
        elif isinstance(programs_raw, str):
            prog_list = [p.strip() for p in re.split(r"[,;|]", programs_raw) if p.strip()]
        else:
            prog_list = []

        for prog in prog_list:
            if prog:
                bridges.append({"faq_id": faq_id, "program_code": prog})

    return facts, bridges


def main() -> None:
    started = now_iso()
    mpath = SCENARIO_ROOT / "output" / "datasets" / LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / LAYER).mkdir(parents=True, exist_ok=True)

    if already_ok(mpath, SOURCE_ID, SNAPSHOT_KEY):
        print("[faqs] already ok — skipping")
        return

    print("[faqs] fetching OFAC FAQ corpus")
    raw_faqs: list[dict] | None = None

    with make_client(timeout=60.0) as client:
        raw_faqs = try_json_endpoint(client)

        if not raw_faqs:
            print("  JSON endpoints failed — falling back to HTML scrape")
            raw_faqs = scrape_faq_html(client)
            if raw_faqs:
                (RAW_DIR / "faqs_scraped_raw.json").write_bytes(
                    json.dumps(raw_faqs, ensure_ascii=False).encode()
                )
            log_decision("bootstrap", SOURCE_ID, "fallback",
                         "JSON endpoint not available; used HTML scrape fallback")

    if not raw_faqs:
        record_dataset_slice(LAYER, SOURCE_ID, SNAPSHOT_KEY, "fail",
                             error="no_faqs_retrieved",
                             integrity_check_result="fail")
        record_bootstrap_row(SOURCE_ID, started, now_iso(), 1, 0, 1, "failed",
                             notes="Both JSON and HTML scrape returned no FAQs")
        return

    facts, bridges = normalize_faqs(raw_faqs, SOURCE_ID)
    print(f"  normalized {len(facts)} FAQs, {len(bridges)} program bridges")

    if facts:
        write_tables(TABLES_DIR, "fact_faq", facts)
    if bridges:
        write_csv(TABLES_DIR / "bridge_faq_program.csv", bridges)

    raw_bytes = (RAW_DIR / "faqs_raw.json").stat().st_size if (RAW_DIR / "faqs_raw.json").exists() else 0
    record_dataset_slice(
        LAYER, SOURCE_ID, SNAPSHOT_KEY, "ok",
        byte_size=raw_bytes,
        md5=sha16(json.dumps(raw_faqs, ensure_ascii=False).encode()),
        integrity_check_result="pass",
        notes=f"faq_count={len(facts)}",
    )
    record_bootstrap_row(
        SOURCE_ID, started, now_iso(), 1, 1, 0, "ok",
        notes=f"{len(facts)} FAQs, {len(bridges)} program bridges",
    )
    print(f"[faqs] done — {len(facts)} FAQs")


if __name__ == "__main__":
    main()
