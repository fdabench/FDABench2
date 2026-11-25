from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, already_ok, check_html,
    fetch_with_retry, log_decision, make_client, now_iso, polite_sleep,
    record_bootstrap_row, record_dataset_slice, record_doc_slice, record_failure,
    sha16, write_csv, write_tables,
)

SOURCE_ID = "ofac_recent_actions"
LAYER = "chronological_action_log"
WINDOW_START = "2015-01-01"

RAW_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / SOURCE_ID
TABLES_DIR = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / SOURCE_ID
DOCS_DIR = SCENARIO_ROOT / "output" / "documents" / LAYER / "ofac_recent_actions_press_releases"
RAW_DIR.mkdir(parents=True, exist_ok=True)
TABLES_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://ofac.treasury.gov/recent-actions"
ITEMS_PER_PAGE = 100

CATEGORY_MAP = {
    "designation": "designation",
    "delisting": "delisting",
    "delistment": "delisting",
    "removed": "delisting",
    "identification update": "identification_update",
    "update": "identification_update",
    "general license": "general_license",
    "general licenses": "general_license",
    "enforcement": "enforcement",
    "enforcement action": "enforcement",
    "civil penalties": "enforcement",
    "faq": "faq_release",
    "faqs": "faq_release",
    "frequently asked questions": "faq_release",
    "executive order": "program_creation",
    "new program": "program_creation",
    "new sanctions program": "program_creation",
    "publication": "other",
    "guidance": "other",
    "other": "other",
}


def categorize(raw_badge: str) -> str:
    key = raw_badge.lower().strip()
    for k, v in CATEGORY_MAP.items():
        if k in key:
            return v
    return "other"


def action_id(action_date: str, action_url: str, short_title: str) -> str:
    raw = f"{action_date}|{action_url}|{short_title}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def parse_actions_page(html: str, base_url: str = "https://ofac.treasury.gov") -> list[dict]:
    actions: list[dict] = []

    html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)

    blocks = re.split(r'(?=<div[^>]*class="[^"]*search-result[^"]*views-row[^"]*")', html)

    for block in blocks:
        if "views-row" not in block or "search-result" not in block:
            continue

        title_match = re.search(
            r'<a\s+href="(/recent-actions/(\d{8}|[^"]+))"[^>]*>(.*?)</a>',
            block, re.DOTALL | re.IGNORECASE
        )
        if not title_match:
            continue

        href = title_match.group(1)
        short_title = re.sub(r"<[^>]+>", " ", title_match.group(3)).strip()
        short_title = re.sub(r"\s+", " ", short_title).strip()
        action_url = base_url + href if href.startswith("/") else href

        date_match = re.search(
            r'\b((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4})\b',
            block, re.IGNORECASE
        )
        if not date_match:
            continue

        raw_date = date_match.group(1)
        try:
            dt = datetime.strptime(raw_date, "%B %d, %Y")
            action_date = dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

        if action_date < WINDOW_START:
            return actions

        badge_raw = ""
        cat_match = re.search(
            r'[-–]\s*<a[^>]+href="/recent-actions/([^"]+)"[^>]*>([^<]+)</a>',
            block, re.IGNORECASE
        )
        if cat_match:
            badge_raw = cat_match.group(2).strip()

        programs = extract_programs_from_text(short_title)

        actions.append({
            "action_date": action_date,
            "action_url": action_url,
            "short_title": short_title[:500],
            "long_title": short_title,
            "badge_raw": badge_raw,
            "action_category": categorize(badge_raw) if badge_raw else "other",
            "programs_raw": "; ".join(programs),
        })

    return actions


def extract_programs_from_text(text: str) -> list[str]:
    clean = re.sub(r"<[^>]+>", " ", text)
    patterns = [
        r'\b(RUSSIA-EO\d+)\b',
        r'\b(UKRAINE-EO\d+)\b',
        r'\b(IRAN|CUBA|DPRK|BURMA|SYRIA|VENEZUELA|BELARUS|SDGT|SDNTK|NPWMD|CYBER2|GLOMAG|MAGNIT|NICARAGUA|ETHIOPIA|SOMALIA|LIBYA|SUDAN|ZIMBABWE)\b',
        r'\b(CAPTA|IFCA|ISA)\b',
    ]
    found: list[str] = []
    for pat in patterns:
        found.extend(re.findall(pat, clean, re.IGNORECASE))
    seen: set[str] = set()
    result: list[str] = []
    for p in found:
        pu = p.upper()
        if pu not in seen:
            seen.add(pu)
            result.append(pu)
    return result


def fetch_press_release(client, url: str) -> tuple[bytes | None, str]:
    try:
        resp = fetch_with_retry(client, "GET", url)
        if resp.status_code != 200:
            return None, f"http_{resp.status_code}"
        ok, reason = check_html(resp.content)
        if not ok:
            polite_sleep(2.0)
            resp2 = fetch_with_retry(client, "GET", url)
            if resp2.status_code == 200:
                ok, reason = check_html(resp2.content)
                if ok:
                    return resp2.content, "ok"
            return None, reason
        return resp.content, "ok"
    except Exception as exc:
        return None, f"error:{exc}"


def main() -> None:
    started = now_iso()
    mpath = SCENARIO_ROOT / "output" / "datasets" / LAYER / "_manifest.jsonl"
    (SCENARIO_ROOT / "output" / "datasets" / LAYER).mkdir(parents=True, exist_ok=True)

    if already_ok(mpath, SOURCE_ID, "all_pages"):
        print("[recent_actions] already ok — skipping")
        return

    print("[recent_actions] paginating OFAC Recent Actions back to 2015-01")

    all_actions: list[dict] = []
    stop = False
    page = 0

    with make_client(timeout=60.0) as client:
        while not stop:
            slice_key = f"page_{page:04d}"
            url = f"{BASE_URL}?items_per_page={ITEMS_PER_PAGE}&page={page}"

            if already_ok(mpath, SOURCE_ID, slice_key):
                page += 1
                continue

            print(f"  page {page}: {url}")
            try:
                resp = fetch_with_retry(client, "GET", url)
                polite_sleep(0.3)
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "slice_fail", f"page {page}: {exc}")
                record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc))
                page += 1
                if page > 200:
                    break
                continue

            if resp.status_code == 404:
                print(f"  page {page}: 404 — end of pagination")
                stop = True
                break
            if resp.status_code != 200:
                log_decision("bootstrap", SOURCE_ID, "slice_fail",
                             f"page {page}: HTTP {resp.status_code}")
                record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                     error=f"http_{resp.status_code}")
                page += 1
                continue

            ok, reason = check_html(resp.content)
            if not ok:
                log_decision("bootstrap", SOURCE_ID, "integrity_fail",
                             f"page {page}: {reason}")
                record_dataset_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                     error=f"integrity:{reason}")
                page += 1
                continue

            raw_path = RAW_DIR / f"page_{page:04d}.html"
            raw_path.write_bytes(resp.content)

            page_html = resp.content.decode("utf-8", errors="ignore")
            actions = parse_actions_page(page_html)

            if not actions:
                print(f"  page {page}: no actions found — checking if end of results")
                if "no results" in page_html.lower() or page > 0:
                    stop = True
                    break

            filtered: list[dict] = []
            for a in actions:
                if a["action_date"] >= WINDOW_START:
                    filtered.append(a)
                else:
                    stop = True

            all_actions.extend(filtered)
            record_dataset_slice(
                LAYER, SOURCE_ID, slice_key, "ok",
                byte_size=len(resp.content),
                md5=sha16(resp.content),
                integrity_check_result="pass",
                notes=f"actions_on_page={len(filtered)}",
            )
            print(f"  page {page}: {len(filtered)} actions (total={len(all_actions)})")
            page += 1

            if page > 400:
                print("  reached page cap 400 — stopping")
                stop = True

        print(f"  fetching press releases for {len(all_actions)} actions...")
        press_release_count = 0
        for i, a in enumerate(all_actions):
            if not a.get("action_url"):
                continue
            url = a["action_url"]
            if not url.startswith("http"):
                continue
            pr_key = hashlib.sha1(url.encode()).hexdigest()[:12]
            doc_mpath = SCENARIO_ROOT / "output" / "documents" / LAYER / "ofac_recent_actions_press_releases" / "_manifest.jsonl"
            if already_ok(doc_mpath, SOURCE_ID, pr_key):
                a["press_release_path"] = str(DOCS_DIR / f"{pr_key}.html")
                continue

            content, result = fetch_press_release(client, url)
            polite_sleep(0.5)
            if content:
                pr_path = DOCS_DIR / f"{pr_key}.html"
                pr_path.write_bytes(content)
                a["press_release_path"] = str(pr_path.relative_to(SCENARIO_ROOT))
                record_doc_slice(LAYER, SOURCE_ID, pr_key, "ok",
                                 url=url, byte_size=len(content), md5=sha16(content))
                press_release_count += 1
            else:
                a["press_release_path"] = ""
                log_decision("bootstrap", SOURCE_ID, "pr_fail", f"{url}: {result}")

            if i > 0 and i % 50 == 0:
                print(f"    {i}/{len(all_actions)} press releases fetched")

    fact_rows: list[dict] = []
    bridge_rows: list[dict] = []
    seen_ids: set[str] = set()

    for a in all_actions:
        aid = action_id(a["action_date"], a.get("action_url", ""), a.get("short_title", ""))
        if aid in seen_ids:
            continue
        seen_ids.add(aid)

        fact_rows.append({
            "action_id": aid,
            "action_date": a["action_date"],
            "action_category": a.get("action_category", "other"),
            "short_title": a.get("short_title", ""),
            "long_title": a.get("long_title", ""),
            "action_url": a.get("action_url", ""),
            "press_release_path": a.get("press_release_path", ""),
            "badge_raw": a.get("badge_raw", ""),
            "source_id": SOURCE_ID,
        })

        for prog in (a.get("programs_raw") or "").split(";"):
            prog = prog.strip()
            if prog:
                bridge_rows.append({"action_id": aid, "program_code": prog})

    if fact_rows:
        write_tables(TABLES_DIR, "fact_recent_action", fact_rows)
        print(f"  fact_recent_action: {len(fact_rows)} rows")
    if bridge_rows:
        write_tables(TABLES_DIR, "bridge_recent_action_program", bridge_rows)
        print(f"  bridge_recent_action_program: {len(bridge_rows)} rows")

    (RAW_DIR / "all_actions.json").write_bytes(
        json.dumps(all_actions, ensure_ascii=False).encode()
    )

    ok = bool(fact_rows)
    record_dataset_slice(
        LAYER, SOURCE_ID, "all_pages", "ok" if ok else "fail",
        integrity_check_result="pass" if ok else "no_rows",
        notes=f"actions={len(fact_rows)} press_releases={press_release_count} pages={page}",
    )
    record_bootstrap_row(
        SOURCE_ID, started, now_iso(),
        slice_count_expected=page,
        slice_count_ok=page if ok else 0,
        slice_count_failed=0 if ok else page,
        status="ok" if ok else "failed",
        notes=f"{len(fact_rows)} actions from {page} pages",
    )
    print(f"[recent_actions] done — {len(fact_rows)} actions, {press_release_count} press releases")


if __name__ == "__main__":
    main()
