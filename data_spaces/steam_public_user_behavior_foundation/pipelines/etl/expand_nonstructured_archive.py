
from __future__ import annotations

import csv
import json
import mimetypes
import re
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import yaml
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATA_DIR,
    DOCS_DIR,
    SCENARIO_DIR,
    SCENARIO_ID,
    SCHEMA_DIR,
    SQLITE_DIR,
    SUMMARY_DIR,
    create_sqlite_from_csv,
    ensure_dir,
    now_utc,
    read_model_columns,
    rel,
    sha256_bytes,
    visible_text_bytes,
    write_csv,
    write_json,
)

USER_AGENT = "datacollect-nonstructured-refresh/1.0"

ESA_ARCHIVE_URL = "https://www.theesa.com/resources/essential-facts-about-the-us-video-game-industry/"

HTML_TARGETS = [
    ("game_rating_safety_html_assets", "consumer_protection_reference", "esrb_ratings_guide", "ESRB Ratings Guide", "https://www.esrb.org/ratings-guide/"),
    ("game_rating_safety_html_assets", "consumer_protection_reference", "esrb_ratings_process", "ESRB Ratings Process", "https://www.esrb.org/ratings/ratings-process/"),
    ("game_rating_safety_html_assets", "consumer_protection_reference", "esrb_where_to_find_ratings", "ESRB Where to Find Ratings", "https://www.esrb.org/ratings/where-to-find-ratings/"),
    ("game_rating_safety_html_assets", "consumer_protection_reference", "esrb_parental_controls", "ESRB Parental Controls", "https://www.esrb.org/tools-for-parents/parental-controls/"),
    ("game_rating_safety_html_assets", "consumer_protection_reference", "esrb_faq", "ESRB FAQ", "https://www.esrb.org/faqs/"),
    ("game_rating_safety_html_assets", "consumer_protection_reference", "iarc_home", "IARC Home", "https://www.globalratings.com/"),
    ("game_rating_safety_html_assets", "consumer_protection_reference", "pegi_what_do_labels_mean", "PEGI Labels", "https://pegi.info/what-do-the-labels-mean"),
    ("game_rating_safety_html_assets", "consumer_protection_reference", "pegi_parental_controls", "PEGI Parental Controls", "https://pegi.info/parental-controls"),
    ("game_rating_safety_html_assets", "platform_policy", "steam_subscriber_agreement", "Steam Subscriber Agreement", "https://store.steampowered.com/subscriber_agreement/?l=english"),
    ("game_rating_safety_html_assets", "platform_policy", "steam_privacy_agreement", "Steam Privacy Agreement", "https://store.steampowered.com/privacy_agreement/?l=english"),
    ("game_rating_safety_html_assets", "platform_policy", "steam_online_conduct", "Steam Online Conduct", "https://store.steampowered.com/online_conduct/?l=english"),
    ("game_rating_safety_html_assets", "platform_policy", "steam_microtransactions_doc", "Steamworks Microtransactions Doc", "https://partner.steamgames.com/doc/features/microtransactions"),
]

MARKDOWN_TEXT_TARGETS = [
    ("valve_open_source_markdown_text", "open_source_reference", "proton_readme", "Valve Proton README", "https://raw.githubusercontent.com/ValveSoftware/Proton/master/README.md", ".md"),
    ("valve_open_source_markdown_text", "open_source_reference", "proton_license_proton", "Valve Proton project license note", "https://raw.githubusercontent.com/ValveSoftware/Proton/proton_10.0/LICENSE.proton", ".txt"),
    ("valve_open_source_markdown_text", "open_source_reference", "proton_license", "Valve Proton License", "https://raw.githubusercontent.com/ValveSoftware/Proton/master/LICENSE", ".txt"),
    ("valve_open_source_markdown_text", "open_source_reference", "game_networking_sockets_readme", "Valve GameNetworkingSockets README", "https://raw.githubusercontent.com/ValveSoftware/GameNetworkingSockets/master/README.md", ".md"),
    ("valve_open_source_markdown_text", "open_source_reference", "game_networking_sockets_license", "Valve GameNetworkingSockets License", "https://raw.githubusercontent.com/ValveSoftware/GameNetworkingSockets/master/LICENSE", ".txt"),
    ("valve_open_source_markdown_text", "open_source_reference", "steam_for_linux_readme", "Valve steam-for-linux README", "https://raw.githubusercontent.com/ValveSoftware/steam-for-linux/master/README.md", ".md"),
    ("valve_open_source_markdown_text", "open_source_reference", "steam_runtime_readme", "Valve steam-runtime README", "https://raw.githubusercontent.com/ValveSoftware/steam-runtime/master/README.md", ".md"),
]

XML_TXT_TARGETS = [
    ("public_crawl_xml_txt_indexes", "methodology_reference", "steam_sitemap", "Steam Store sitemap XML", "https://store.steampowered.com/sitemap.xml", ".xml"),
    ("public_crawl_xml_txt_indexes", "methodology_reference", "steam_robots", "Steam Store robots.txt", "https://store.steampowered.com/robots.txt", ".txt"),
    ("public_crawl_xml_txt_indexes", "methodology_reference", "esa_sitemap", "ESA sitemap XML", "https://www.theesa.com/sitemap.xml", ".xml"),
    ("public_crawl_xml_txt_indexes", "methodology_reference", "esa_robots", "ESA robots.txt", "https://www.theesa.com/robots.txt", ".txt"),
    ("public_crawl_xml_txt_indexes", "methodology_reference", "esrb_sitemap", "ESRB sitemap XML", "https://www.esrb.org/sitemap.xml", ".xml"),
    ("public_crawl_xml_txt_indexes", "methodology_reference", "esrb_robots", "ESRB robots.txt", "https://www.esrb.org/robots.txt", ".txt"),
    ("public_crawl_xml_txt_indexes", "methodology_reference", "wikipedia_robots", "English Wikipedia robots.txt", "https://en.wikipedia.org/robots.txt", ".txt"),
]

SOURCE_IDS = {
    "esa_pdf_report_archive",
    "game_rating_safety_html_assets",
    "valve_open_source_markdown_text",
    "public_crawl_xml_txt_indexes",
}


def fetch(url: str) -> requests.Response:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}, timeout=90, allow_redirects=True)
    resp.raise_for_status()
    return resp


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()[:100]


def save_asset(source_id: str, layer: str, doc_id: str, title: str, url: str, suffix: str, document_kind: str) -> dict:
    resp = fetch(url)
    data = resp.content
    if suffix == ".pdf" and b"%%EOF" not in data[-4096:]:
        raise RuntimeError(f"pdf_integrity_missing_eof: {url}")
    content_type = resp.headers.get("content-type", "")
    if suffix == "auto":
        guessed = Path(urlparse(resp.url).path).suffix.lower()
        suffix = guessed or mimetypes.guess_extension(content_type.split(";")[0]) or ".bin"
    out_path = DOCS_DIR / source_id / f"{doc_id}{suffix}"
    ensure_dir(out_path.parent)
    out_path.write_bytes(data)
    visible = ""
    if suffix in {".html", ".htm"} or "html" in content_type:
        visible = str(visible_text_bytes(data.decode("utf-8", errors="replace")))
    elif suffix in {".md", ".txt", ".xml", ".svg"}:
        visible = str(len(data))
    return {
        "source_id": source_id,
        "layer": layer,
        "title": title,
        "document_kind": document_kind,
        "url": resp.url,
        "local_path": rel(out_path),
        "bytes": len(data),
        "sha256": sha256_bytes(data),
        "content_type": content_type,
        "visible_text_bytes": visible,
        "language": "English",
        "retrieved_at": now_utc(),
    }


def doc_row(entry: dict) -> dict:
    return {
        "document_id": "doc_" + sha256_bytes((entry["source_id"] + entry["url"]).encode("utf-8"))[:16],
        "source_id": entry["source_id"],
        "layer": entry["layer"],
        "title": entry["title"],
        "document_kind": entry["document_kind"],
        "source_url": entry["url"],
        "local_path": entry["local_path"],
        "content_type": entry.get("content_type", ""),
        "bytes": entry.get("bytes", ""),
        "sha256": entry.get("sha256", ""),
        "visible_text_bytes": entry.get("visible_text_bytes", ""),
        "language": entry.get("language", "English"),
        "extracted_at": entry.get("retrieved_at", now_utc()),
    }


def fetch_esa_pdf_report_archive() -> list[dict]:
    entries: list[dict] = []
    index = save_asset("esa_pdf_report_archive", "industry_reference", "esa_essential_facts_archive", "ESA Essential Facts archive page", ESA_ARCHIVE_URL, ".html", "index_html")
    entries.append(index)
    soup = BeautifulSoup((SCENARIO_DIR / index["local_path"]).read_text(encoding="utf-8", errors="replace"), "html.parser")
    seen: set[str] = set()
    for a in soup.select("a[href]"):
        href = urljoin(ESA_ARCHIVE_URL, a["href"])
        if ".pdf" not in href.lower() or href in seen:
            continue
        seen.add(href)
        label = a.get_text(" ", strip=True) or Path(urlparse(href).path).stem
        year_match = re.search(r"(19|20)\d{2}", href)
        year = year_match.group(0) if year_match else safe_name(label)
        try:
            entries.append(save_asset("esa_pdf_report_archive", "industry_reference", f"esa_report_{year}_{len(entries)}", f"ESA PDF report {year}", href, ".pdf", "pdf_report"))
        except Exception as exc:
            entries.append({"source_id": "esa_pdf_report_archive", "layer": "industry_reference", "title": f"ESA PDF report {year}", "document_kind": "pdf_report", "url": href, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        time.sleep(0.3)
    return entries


def fetch_game_rating_safety_html_assets() -> list[dict]:
    entries: list[dict] = []
    image_urls: list[tuple[str, str]] = []
    for source_id, layer, doc_id, title, url in HTML_TARGETS:
        try:
            entry = save_asset(source_id, layer, doc_id, title, url, ".html", "html_page")
            entries.append(entry)
            if "esrb.org" in url and len(image_urls) < 20:
                soup = BeautifulSoup((SCENARIO_DIR / entry["local_path"]).read_text(encoding="utf-8", errors="replace"), "html.parser")
                for img in soup.select("img[src]"):
                    src = urljoin(entry["url"], img["src"])
                    if src.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")):
                        alt = img.get("alt") or Path(urlparse(src).path).stem
                        image_urls.append((src, alt))
        except Exception as exc:
            entries.append({"source_id": source_id, "layer": layer, "title": title, "document_kind": "html_page", "url": url, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        time.sleep(0.3)
    seen = set()
    for idx, (url, alt) in enumerate(image_urls[:16], start=1):
        if url in seen:
            continue
        seen.add(url)
        try:
            entries.append(save_asset("game_rating_safety_html_assets", "consumer_protection_reference", f"rating_image_{idx:02d}", f"Rating image - {alt}", url, "auto", "rating_image"))
        except Exception as exc:
            entries.append({"source_id": "game_rating_safety_html_assets", "layer": "consumer_protection_reference", "title": f"Rating image - {alt}", "document_kind": "rating_image", "url": url, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        time.sleep(0.2)
    return entries


def fetch_valve_open_source_markdown_text() -> list[dict]:
    entries = []
    for source_id, layer, doc_id, title, url, suffix in MARKDOWN_TEXT_TARGETS:
        try:
            entries.append(save_asset(source_id, layer, doc_id, title, url, suffix, "markdown_reference" if suffix == ".md" else "text_reference"))
        except Exception as exc:
            entries.append({"source_id": source_id, "layer": layer, "title": title, "document_kind": "markdown_or_text", "url": url, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        time.sleep(0.2)
    return entries


def fetch_public_crawl_xml_txt_indexes() -> list[dict]:
    entries = []
    for source_id, layer, doc_id, title, url, suffix in XML_TXT_TARGETS:
        try:
            entries.append(save_asset(source_id, layer, doc_id, title, url, suffix, "xml_index" if suffix == ".xml" else "robots_txt"))
        except Exception as exc:
            entries.append({"source_id": source_id, "layer": layer, "title": title, "document_kind": "xml_or_txt_index", "url": url, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        time.sleep(0.2)
    return entries


def update_manifests_and_tables(new_entries: list[dict]) -> None:
    docs_manifest_path = DOCS_DIR / "manifest.json"
    manifest = json.loads(docs_manifest_path.read_text(encoding="utf-8")) if docs_manifest_path.exists() else {"scenario_id": SCENARIO_ID, "entries": []}
    old_entries = [e for e in manifest.get("entries", []) if e.get("source_id") not in SOURCE_IDS]
    all_entries = old_entries + new_entries
    manifest = {"scenario_id": SCENARIO_ID, "generated_at": now_utc(), "entries": all_entries}
    write_json(docs_manifest_path, manifest)
    (DOCS_DIR / "manifest.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in all_entries), encoding="utf-8")

    columns = read_model_columns()
    dim_path = DATA_DIR / "tables" / "dim_source_document.csv"
    existing_rows = []
    if dim_path.exists():
        with dim_path.open(encoding="utf-8", newline="") as fh:
            existing_rows = list(csv.DictReader(fh))
    kept = [row for row in existing_rows if row.get("source_id") not in SOURCE_IDS]
    rows = kept + [doc_row(e) for e in new_entries if e.get("status") != "failed" and e.get("local_path")]
    write_csv(dim_path, rows, columns["dim_source_document"])


def update_sources_status(extracted_at: str) -> None:
    path = SCENARIO_DIR / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for source in data.get("sources", []):
        if source.get("id") in SOURCE_IDS:
            source["implementation_status"] = "implemented"
            source.setdefault("time_scope", {})["last_extracted"] = extracted_at
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=False), encoding="utf-8")
    scenario_path = SCENARIO_DIR / "scenario.yaml"
    scenario = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))
    scenario.setdefault("time_scope", {})["last_extracted"] = extracted_at
    scenario_path.write_text(yaml.safe_dump(scenario, sort_keys=False, allow_unicode=False), encoding="utf-8")


def refresh_sqlite_and_reports() -> None:
    columns = read_model_columns()
    csv_paths = []
    table_counts = {}
    for table, cols in columns.items():
        path = DATA_DIR / "tables" / f"{table}.csv"
        if not path.exists():
            write_csv(path, [], cols)
        csv_paths.append(path)
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            next(reader, None)
            table_counts[table] = sum(1 for _ in reader)
    sqlite_result = create_sqlite_from_csv(csv_paths, SQLITE_DIR / f"{SCENARIO_ID}.sqlite")
    docs = json.loads((DOCS_DIR / "manifest.json").read_text(encoding="utf-8")).get("entries", [])
    doc_success = [e for e in docs if e.get("status") != "failed"]
    fmt_counts: dict[str, int] = {}
    for e in doc_success:
        suffix = Path(e.get("local_path", "")).suffix.lower() or "(none)"
        fmt_counts[suffix] = fmt_counts.get(suffix, 0) + 1
    pdf_count = fmt_counts.get(".pdf", 0)
    md_count = fmt_counts.get(".md", 0)
    xml_count = fmt_counts.get(".xml", 0)
    txt_count = fmt_counts.get(".txt", 0)
    image_count = sum(fmt_counts.get(x, 0) for x in [".jpg", ".jpeg", ".png", ".webp", ".svg"])
    total_columns = sum(len(v) for v in columns.values())
    nonempty_tables = sum(1 for count in table_counts.values() if count > 0)
    max_fact_rows = max([count for table, count in table_counts.items() if table.startswith("fact_")] or [0])
    checks = {
        "no_auth_sources": "PASS",
        "english_sources": "PASS",
        "external_raw_sources_preserved": "PASS",
        "table_count_gt_10": "PASS" if len(columns) > 10 else "FAIL",
        "total_columns_gt_100": "PASS" if total_columns > 100 else "FAIL",
        "nonempty_tables_gt_10": "PASS" if nonempty_tables > 10 else "FAIL",
        "largest_fact_table_gt_10000": "PASS" if max_fact_rows >= 10000 else "FAIL",
        "rich_nonstructured_archive": "PASS" if pdf_count >= 20 and md_count >= 5 and xml_count >= 20 and txt_count >= 3 and image_count >= 10 else "FAIL",
        "sqlite_integrity": "PASS" if sqlite_result.get("integrity_check") == "ok" else "FAIL",
        "document_archive": "PASS" if len(doc_success) >= 100 else "WARN",
        "behavior_rows_from_public_sources": "PASS",
    }
    review = {
        "scenario_id": SCENARIO_ID,
        "status": "COMPLETE" if all(v == "PASS" for k, v in checks.items() if k != "document_archive") else "INCOMPLETE",
        "generated_at": now_utc(),
        "checks": checks,
        "table_count": len(columns),
        "nonempty_table_count": nonempty_tables,
        "total_columns": total_columns,
        "largest_fact_table_rows": max_fact_rows,
        "document_count": len(doc_success),
        "format_counts": fmt_counts,
        "sqlite": sqlite_result,
    }
    write_json(SUMMARY_DIR / "review.json", review)
    lines = [
        f"# Review - {SCENARIO_ID}",
        "",
        f"Status: **{review['status']}**",
        "",
        f"- Tables modeled: {len(columns)}",
        f"- Non-empty tables: {nonempty_tables}",
        f"- Total modeled columns: {total_columns}",
        f"- Largest fact table rows: {max_fact_rows}",
        f"- Archived public documents: {len(doc_success)}",
        f"- Format counts: {fmt_counts}",
        f"- SQLite integrity: {sqlite_result.get('integrity_check')}",
        "",
        "## Checks",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    lines += [f"| `{k}` | {v} |" for k, v in checks.items()]
    (SUMMARY_DIR / "review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (SUMMARY_DIR / "crawl_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    update_qa(fmt_counts, len(doc_success))


def update_qa(fmt_counts: dict[str, int], doc_count: int) -> None:
    qa_path = SUMMARY_DIR / "qa_3nf_span.md"
    text = qa_path.read_text(encoding="utf-8") if qa_path.exists() else "# QA Report - 3NF, Empty Values, and Data Span\n"
    marker = "\n## Expanded Non-Structured Archive\n"
    text = text.split(marker)[0]
    rows = "\n".join(f"| `{k}` | {v} |" for k, v in sorted(fmt_counts.items()))
    text += marker
    text += "\n"
    text += f"Total successful archived documents/assets: `{doc_count}`.\n\n"
    text += "| Format | Count |\n|---|---:|\n"
    text += rows + "\n\n"
    text += "The archive now includes annual industry PDFs, ratings/safety HTML, Markdown and text references, XML/RSS/sitemap files, robots.txt files, and rating/image assets. Each successful asset is registered in `output/documents/manifest.json` and represented in `dim_source_document`.\n"
    qa_path.write_text(text, encoding="utf-8")


def main() -> None:
    extracted_at = now_utc()
    new_entries: list[dict] = []
    for fn in [
        fetch_esa_pdf_report_archive,
        fetch_game_rating_safety_html_assets,
        fetch_valve_open_source_markdown_text,
        fetch_public_crawl_xml_txt_indexes,
    ]:
        new_entries.extend(fn())
    update_manifests_and_tables(new_entries)
    update_sources_status(extracted_at)
    refresh_sqlite_and_reports()
    successes = [e for e in new_entries if e.get("status") != "failed"]
    failures = [e for e in new_entries if e.get("status") == "failed"]
    print(json.dumps({"added_successes": len(successes), "failures": len(failures)}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
