from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, Md5Tracker, already_ok, check_html, check_pdf,
    fetch_with_retry, log_decision, make_client, now_iso, polite_sleep,
    record_bootstrap_row, record_dataset_slice, record_doc_slice, record_failure,
    sha16, write_csv, write_tables,
)

SOURCE_ID = "ofac_general_licenses"
LAYER = "general_license"

RAW_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_ID
TABLES_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_ID
DOCS_DIR = SCENARIO_ROOT / "output" / "documents" / LAYER / "ofac_gl_pdfs"
RAW_DIR.mkdir(parents=True, exist_ok=True)
TABLES_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

OFAC_HOST = "https://ofac.treasury.gov"
PROGRAMS_ROOT = f"{OFAC_HOST}/sanctions-programs-and-country-information"

PROGRAM_PAGES = [
    ("RUSSIA-EO14024", "russia-related-sanctions"),
    ("UKRAINE-EO13685", "ukraine-related-sanctions"),
    ("UKRAINE-EO13661", "ukraine-related-sanctions"),
    ("UKRAINE-EO13660", "ukraine-related-sanctions"),
    ("IRAN", "iran-sanctions"),
    ("CUBA", "cuba-sanctions"),
    ("VENEZUELA", "venezuela-sanctions"),
    ("SYRIA", "syria-sanctions"),
    ("BURMA", "burma-myanmar-sanctions"),
    ("BELARUS", "belarus-sanctions"),
    ("DPRK", "north-korea-dprk-sanctions"),
    ("SDGT", "counter-terrorism-sanctions"),
    ("SDNTK", "narcotics-sanctions"),
    ("NPWMD", "non-proliferation-sanctions"),
    ("CYBER2", "cyber-related-sanctions"),
    ("MAGNIT", "magnitsky-sanctions"),
    ("GLOMAG", "global-magnitsky-sanctions"),
    ("NICARAGUA", "nicaragua-sanctions"),
    ("ETHIOPIA", "ethiopia-sanctions"),
    ("CAPTA", "capta-list"),
]


def parse_gl_id(raw: str) -> tuple[str, str, str]:
    raw = raw.strip()
    m = re.search(r'(?:General License\s+|GL[-\s]?)(\d+)([A-Za-z]*)', raw, re.IGNORECASE)
    if m:
        base = m.group(1)
        suffix = m.group(2).upper()
        gl_id = f"GL-{base}{suffix}" if suffix else f"GL-{base}"
        return gl_id, base, suffix
    return raw, "", ""


def parse_program_gl_page(html: str, program_code: str, program_url: str) -> list[dict]:
    gls: list[dict] = []
    clean = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<style[^>]*>.*?</style>", "", clean, flags=re.DOTALL | re.IGNORECASE)

    gl_section = ""
    gl_section_match = re.search(
        r'(?:General License|GL)[s\s]*(?:</h[234]>|</strong>|</b>)(.*?)(?:<h[234]|<footer)',
        clean, re.DOTALL | re.IGNORECASE
    )
    if gl_section_match:
        gl_section = gl_section_match.group(1)
    else:
        gl_section = clean

    links = re.findall(
        r'<a\s+[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        gl_section, re.DOTALL | re.IGNORECASE
    )

    seen_urls: set[str] = set()
    for href, link_text in links:
        text = re.sub(r"<[^>]+>", "", link_text).strip()
        if not text:
            continue

        if not re.search(r'(?:general.?licen|GL[-\s]?\d)', text + href, re.IGNORECASE):
            continue

        full_url = href if href.startswith("http") else OFAC_HOST + href
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        gl_id, gl_base, gl_revision = parse_gl_id(text)

        context = ""
        pos = gl_section.find(href)
        if pos > 0:
            context = re.sub(r"<[^>]+>", "", gl_section[max(0, pos-200):pos+200]).lower()

        if any(w in context for w in ["superseded", "revoked", "expired", "replaced"]):
            status = "superseded"
        elif any(w in context for w in ["active", "current", "in effect"]):
            status = "active"
        else:
            status = "active"

        issue_date = ""
        m_date = re.search(
            r'(\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}\b|\d{4}-\d{2}-\d{2})',
            context
        )
        if m_date:
            raw = m_date.group(1)
            try:
                for fmt in ["%B %d, %Y", "%Y-%m-%d"]:
                    try:
                        issue_date = datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
                        break
                    except ValueError:
                        pass
            except Exception:
                issue_date = raw

        is_pdf = href.lower().endswith(".pdf") or "pdf" in href.lower()
        gls.append({
            "gl_id": gl_id,
            "gl_base": gl_base,
            "gl_revision": gl_revision,
            "program_code": program_code,
            "current_status": status,
            "issue_date": issue_date,
            "short_title": text[:200],
            "pdf_url": full_url if is_pdf else "",
            "page_url": full_url if not is_pdf else "",
            "source_id": SOURCE_ID,
        })

    return gls


def fetch_gl_pdf(client, pdf_url: str, gl_id: str, tracker: Md5Tracker) -> tuple[str, str]:
    safe_id = re.sub(r"[^\w-]", "_", gl_id)[:40]
    filename = f"{safe_id}.pdf"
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
            record_failure(LAYER, SOURCE_ID, pdf_url, reason, gl_id=gl_id)
            return "", reason

        md5_ok, md5_val = tracker.check(SOURCE_ID, "gl_pdf", filename, content)
        if not md5_ok:
            log_decision("bootstrap", SOURCE_ID, "md5_duplicate", f"{filename}: {md5_val}")
            return "", md5_val

        pdf_path.write_bytes(content)
        record_doc_slice(LAYER, SOURCE_ID, f"gl_{gl_id}", "ok",
                         url=pdf_url, byte_size=len(content), md5=sha16(content))
        return str(pdf_path.relative_to(SCENARIO_ROOT)), "ok"
    except Exception as exc:
        return "", f"error:{exc}"


def main() -> None:
    started = now_iso()
    mpath = SCENARIO_ROOT / "output" / "datasets" / LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / LAYER).mkdir(parents=True, exist_ok=True)

    if already_ok(mpath, SOURCE_ID, "all_programs"):
        print("[general_licenses] already ok — skipping")
        return

    tracker = Md5Tracker()
    all_gls: list[dict] = []
    ok_count = 0
    fail_count = 0

    with make_client(timeout=60.0) as client:
        print(f"[general_licenses] fetching program index: {PROGRAMS_ROOT}")
        try:
            resp = fetch_with_retry(client, "GET", PROGRAMS_ROOT)
            polite_sleep()
            if resp.status_code == 200:
                (RAW_DIR / "programs_index.html").write_bytes(resp.content)
        except Exception as exc:
            print(f"  program index fetch failed: {exc}")
            log_decision("bootstrap", SOURCE_ID, "index_fail", str(exc))

        for program_code, slug in PROGRAM_PAGES:
            slice_key = f"program_{slug}"
            if already_ok(mpath, SOURCE_ID, slice_key):
                print(f"  {program_code}: already ok")
                ok_count += 1
                continue

            candidates = [
                f"{OFAC_HOST}/sanctions-programs-and-country-information/{slug}",
                f"{OFAC_HOST}/sanctions-programs/{slug}",
                f"{OFAC_HOST}/{slug}",
            ]

            page_html: bytes | None = None
            used_url = ""
            for url in candidates:
                try:
                    print(f"  {program_code}: {url}")
                    resp = fetch_with_retry(client, "GET", url)
                    polite_sleep()
                    if resp.status_code == 200:
                        ok_int, reason = check_html(resp.content)
                        if ok_int:
                            page_html = resp.content
                            used_url = url
                            break
                        else:
                            print(f"    integrity fail: {reason}")
                    elif resp.status_code == 404:
                        continue
                except Exception as exc:
                    print(f"    error: {exc}")
                    continue

            if page_html is None:
                log_decision("bootstrap", SOURCE_ID, "slice_fail",
                             f"{program_code}: no working URL found")
                record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                     error="no_working_url",
                                     integrity_check_result="fail")
                fail_count += 1
                continue

            safe_slug = re.sub(r"[^\w-]", "_", slug)
            (RAW_DIR / f"program_{safe_slug}.html").write_bytes(page_html)

            html = page_html.decode("utf-8", errors="ignore")
            gls = parse_program_gl_page(html, program_code, used_url)
            print(f"  {program_code}: {len(gls)} GLs found")

            for gl in gls:
                if gl["pdf_url"]:
                    pdf_rel, pdf_result = fetch_gl_pdf(client, gl["pdf_url"], gl["gl_id"], tracker)
                    gl["pdf_path"] = pdf_rel
                    if not pdf_rel:
                        log_decision("bootstrap", SOURCE_ID, "pdf_fail",
                                     f"{gl['gl_id']}: {pdf_result}")
                    polite_sleep(0.5)
                else:
                    gl["pdf_path"] = ""

            all_gls.extend(gls)
            record_dataset_slice(
                LAYER, SOURCE_ID, slice_key, "ok",
                byte_size=len(page_html),
                md5=sha16(page_html),
                integrity_check_result="pass",
                notes=f"gls={len(gls)}",
            )
            ok_count += 1

    gl_by_id: dict[str, dict] = {}
    for gl in all_gls:
        gl_id = gl["gl_id"]
        if gl_id not in gl_by_id:
            gl_by_id[gl_id] = gl
        else:
            if gl["current_status"] == "active":
                gl_by_id[gl_id] = gl

    dim_rows = [
        {
            "gl_id": g["gl_id"],
            "gl_base": g["gl_base"],
            "gl_revision": g["gl_revision"],
            "program_code": g["program_code"],
            "current_status": g["current_status"],
            "latest_event_date": g["issue_date"],
            "short_title": g["short_title"],
            "pdf_path": g.get("pdf_path", ""),
        }
        for g in gl_by_id.values()
    ]

    event_rows: list[dict] = []
    for i, gl in enumerate(all_gls):
        event_rows.append({
            "gl_id": gl["gl_id"],
            "event_seq": 1,
            "event_type": "issued" if gl["current_status"] == "active" else "superseded",
            "event_date": gl["issue_date"],
            "program_code": gl["program_code"],
            "superseded_by": "",
            "pdf_path": gl.get("pdf_path", ""),
            "source_id": SOURCE_ID,
        })

    if dim_rows:
        write_csv(TABLES_DIR / "dim_general_license.csv", dim_rows)
        write_tables(TABLES_DIR, "dim_general_license", dim_rows)
        print(f"  dim_general_license: {len(dim_rows)} rows")
    if event_rows:
        write_tables(TABLES_DIR, "fact_general_license_event", event_rows)
        print(f"  fact_general_license_event: {len(event_rows)} rows (Hook 4)")

    (RAW_DIR / "all_gls.json").write_bytes(
        json.dumps(all_gls, ensure_ascii=False).encode()
    )

    ok = bool(dim_rows)
    record_dataset_slice(
        LAYER, SOURCE_ID, "all_programs", "ok" if ok else "fail",
        integrity_check_result="pass" if ok else "no_rows",
        notes=f"gls={len(dim_rows)} programs={ok_count}",
    )
    record_bootstrap_row(
        SOURCE_ID, started, now_iso(),
        slice_count_expected=len(PROGRAM_PAGES),
        slice_count_ok=ok_count,
        slice_count_failed=fail_count,
        status="ok" if ok else "partial",
        notes=f"Hook 4: GL revision chain in fact_general_license_event; {len(dim_rows)} GLs",
    )
    print(f"[general_licenses] done — {len(dim_rows)} GLs from {ok_count}/{len(PROGRAM_PAGES)} programs")


if __name__ == "__main__":
    main()
