
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from _common import DOCS_DIR, SCENARIO_DIR, USER_AGENT, ensure_dir, fetch_to_file, write_manifest


BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.4 Safari/605.1.15"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def get_with_headers(url: str, *, headers: dict | None = None, timeout: int = 60) -> requests.Response:
    h = dict(BROWSER_HEADERS)
    if headers:
        h.update(headers)
    return requests.get(url, headers=h, timeout=timeout, allow_redirects=True)


def retry_apple_search_ads() -> dict:
    out_dir = ensure_dir(DOCS_DIR / "platform" / "apple_search_ads")
    targets = [
        ("help.html",     "https://searchads.apple.com/help"),
        ("terms.html",    "https://searchads.apple.com/terms-of-service"),
        ("overview.html", "https://searchads.apple.com/"),
    ]
    entries = []
    for filename, url in targets:
        try:
            resp = get_with_headers(url)
            resp.raise_for_status()
            (out_dir / filename).write_text(resp.text, encoding="utf-8")
            entries.append({
                "url": url, "saved_to": str((out_dir / filename).relative_to(SCENARIO_DIR)),
                "bytes": len(resp.content), "status": resp.status_code,
            })
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    return {"source_id": "apple_search_ads_help", "entries": entries}


def retry_samr_internet_ad() -> dict:
    out_dir = ensure_dir(DOCS_DIR / "regulation" / "cn_ad_law")
    targets = [
        ("gov-cn-2023-announce.html",
         "https://www.gov.cn/zhengce/zhengceku/2023-03/25/content_5748259.htm"),
        ("samr-internet-ad-2016.html",
         "https://www.gov.cn/zhengce/2016-07/08/content_5089275.htm"),
    ]
    entries = []
    for filename, url in targets:
        try:
            resp = get_with_headers(url)
            resp.raise_for_status()
            (out_dir / filename).write_text(resp.text, encoding="utf-8")
            entries.append({
                "url": url, "saved_to": str((out_dir / filename).relative_to(SCENARIO_DIR)),
                "bytes": len(resp.content), "status": resp.status_code,
            })
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    return {"source_id": "cn_internet_ad_regulation", "entries": entries}


def retry_edpb_online_tracking() -> dict:
    out_dir = ensure_dir(DOCS_DIR / "regulation" / "gdpr_adtech")
    targets = [
        ("edpb-guidelines.html",
         "https://www.edpb.europa.eu/our-work-tools/general-guidance/guidelines-recommendations-best-practices_en"),
        ("edpb-cookie-banners.html",
         "https://www.edpb.europa.eu/system/files/2023-01/edpb_20230118_report_cookie_banner_taskforce_en.pdf"),
    ]
    entries = []
    for filename, url in targets:
        try:
            binary = url.lower().endswith(".pdf")
            resp = get_with_headers(url)
            resp.raise_for_status()
            mode = "wb" if binary else "w"
            content: bytes | str = resp.content if binary else resp.text
            with open(out_dir / filename, mode, encoding=None if binary else "utf-8") as fh:
                fh.write(content)
            entries.append({
                "url": url, "saved_to": str((out_dir / filename).relative_to(SCENARIO_DIR)),
                "bytes": len(resp.content), "status": resp.status_code,
            })
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    return {"source_id": "gdpr_adtech_guidance", "entries": entries}


def retry_iab_audience_xlsx() -> dict:
    out_dir = ensure_dir(DOCS_DIR / "industry" / "iab_audience")
    candidates = [
        ("audience-taxonomy-v1.1.xlsx",
         "https://iabtechlab.com/wp-content/uploads/2022/03/Audience-Taxonomy-1.1.xlsx"),
        ("audience-taxonomy-v1.1-final.xlsx",
         "https://iabtechlab.com/wp-content/uploads/2021/06/Audience-Taxonomy-1.1-Final.xlsx"),
    ]
    entries = []
    for filename, url in candidates:
        try:
            resp = get_with_headers(url)
            resp.raise_for_status()
            (out_dir / filename).write_bytes(resp.content)
            entries.append({
                "url": url, "saved_to": str((out_dir / filename).relative_to(SCENARIO_DIR)),
                "bytes": len(resp.content), "status": resp.status_code,
            })
            break
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    return {"source_id": "iab_audience_taxonomy", "entries": entries}


def mark_partial_spa_sources() -> dict:
    notes = {
        "huawei_datagov":      "Huaweicloud English page is JS-rendered; only the SPA shell was captured.",
        "huawei_appgallery_dev": "Huawei Developer pages are JS-rendered; only the SPA shell was captured.",
        "alibaba_onedata":     "Alibabacloud help docs are JS-rendered; only the SPA shell was captured.",
        "apple_att_framework": "Apple developer documentation index page is JS-rendered; user-privacy landing is fine.",
    }
    out_dir = ensure_dir(DOCS_DIR / "_partial_capture_notes")
    out_dir.joinpath("partial_capture.json").write_text(
        json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"source_id": "_partial_capture_notes", "entries": list(notes.items())}


def main() -> None:
    results = []
    for fn in [
        retry_apple_search_ads,
        retry_samr_internet_ad,
        retry_edpb_online_tracking,
        retry_iab_audience_xlsx,
        mark_partial_spa_sources,
    ]:
        r = fn()
        ok = sum(1 for e in r["entries"] if isinstance(e, dict) and "saved_to" in e)
        fail = sum(1 for e in r["entries"] if isinstance(e, dict) and "error" in e)
        print(f"[retry] {r['source_id']:32s} ok={ok} fail={fail}")
        results.append(r)
    out = DOCS_DIR / "_partial_capture_notes" / "retry_phase1_results.json"
    ensure_dir(out.parent)
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[retry] details written to {out}")


if __name__ == "__main__":
    main()
