
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from _common import DOCS_DIR, SCENARIO_DIR, ensure_dir

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.4 Safari/605.1.15"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml,application/octet-stream;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch(url: str, dst: Path, *, binary: bool = False) -> dict:
    ensure_dir(dst.parent)
    resp = requests.get(url, headers=BROWSER_HEADERS, timeout=60, allow_redirects=True)
    resp.raise_for_status()
    if binary:
        dst.write_bytes(resp.content)
    else:
        dst.write_text(resp.text, encoding="utf-8")
    return {
        "url": url,
        "saved_to": str(dst.relative_to(SCENARIO_DIR)),
        "bytes": len(resp.content),
        "status": resp.status_code,
    }


def retry_samr_v2() -> dict:
    out_dir = ensure_dir(DOCS_DIR / "regulation" / "cn_ad_law")
    targets = [
        ("samr-internet-ad-2023.html",
         "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2023/art_d93a579afd45413e8576e4623fab348f.html"),
        ("samr-press-release-2023.html",
         "https://www.samr.gov.cn/ggjgs/sjdt/gzdt/art/2023/art_2339593b2111448fbb8bdee5144eda61.html"),
        ("gov-cn-gazette-2023.html",
         "https://www.gov.cn/gongbao/2023/issue_10506/202306/content_6885261.html"),
        ("samr-order-72-2023-jetro.pdf",
         "https://www.jetro.go.jp/ext_images/world/asia/cn/ip/law/pdf/section/20230225a_02.pdf"),
    ]
    entries = []
    for filename, url in targets:
        try:
            binary = url.lower().endswith((".pdf", ".docx", ".xlsx"))
            meta = fetch(url, out_dir / filename, binary=binary)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    return {"source_id": "cn_internet_ad_regulation", "entries": entries}


def retry_iab_audience_xlsx_v2() -> dict:
    out_dir = ensure_dir(DOCS_DIR / "industry" / "iab_audience")
    targets = [
        ("audience-taxonomy-1.1-final.xlsx",
         "https://iabtechlab.com/wp-content/uploads/2020/07/IABTL-Audience-Taxonomy-1.1-Final.xlsx"),
        ("audience-taxonomy-1.1-final-2023.xlsx",
         "https://iabtechlab.com/wp-content/uploads/2023/03/IABTL-Audience-Taxonomy-1.1-Final-3.xlsx"),
        ("audience-taxonomy-1.1.tsv",
         "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/Audience%20Taxonomies/Audience%20Taxonomy%201.1.tsv"),
        ("content-taxonomy-3.0.tsv",
         "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/Content%20Taxonomies/Content%20Taxonomy%203.0.tsv"),
        ("content-taxonomy-2.2.tsv",
         "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/Content%20Taxonomies/Content%20Taxonomy%202.2.tsv"),
    ]
    entries = []
    for filename, url in targets:
        try:
            binary = url.lower().endswith((".xlsx", ".pdf"))
            meta = fetch(url, out_dir / filename, binary=binary)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    return {"source_id": "iab_audience_taxonomy", "entries": entries}


def retry_apple_search_ads_v2() -> dict:
    out_dir = ensure_dir(DOCS_DIR / "platform" / "apple_search_ads")
    targets = [
        ("dev-marketing.html",
         "https://developer.apple.com/app-store/search-ads/"),
        ("dev-search-ads-overview.html",
         "https://searchads.apple.com/"),
        ("wayback-help-2024.html",
         "https://web.archive.org/web/2024/https://searchads.apple.com/help"),
        ("wayback-terms-2024.html",
         "https://web.archive.org/web/2024/https://searchads.apple.com/terms-of-service"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(2.0)
    return {"source_id": "apple_search_ads_help", "entries": entries}


def main() -> None:
    results = []
    for fn in [retry_samr_v2, retry_iab_audience_xlsx_v2, retry_apple_search_ads_v2]:
        r = fn()
        ok = sum(1 for e in r["entries"] if "saved_to" in e)
        fail = sum(1 for e in r["entries"] if "error" in e)
        print(f"[retry-v2] {r['source_id']:32s} ok={ok} fail={fail}")
        results.append(r)
    out = DOCS_DIR / "_partial_capture_notes" / "retry_phase1_v2_results.json"
    ensure_dir(out.parent)
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[retry-v2] details written to {out}")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
