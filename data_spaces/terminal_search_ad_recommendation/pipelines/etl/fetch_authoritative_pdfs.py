
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

import requests

from _common import (
    SCENARIO_DIR,
    USER_AGENT,
    docs_dir,
    ensure_dir,
)

TARGETS: list[tuple[str, str, str, str, int]] = [
    ("mind_news_rec",
     "mind_paper_arxiv_1909_00385",
     "https://arxiv.org/pdf/1909.00385.pdf",
     "pdf", 200_000),
    ("amazon_query_product",
     "esci_paper_arxiv_2206_06588",
     "https://arxiv.org/pdf/2206.06588.pdf",
     "pdf", 200_000),
    ("movielens_small",
     "movielens_harper_konstan_tiis2015",
     "https://files.grouplens.org/papers/harper-tiis2015.pdf",
     "pdf", 100_000),
    ("avazu_ctr",
     "reczoo_bars_paper_arxiv_2009_05794",
     "https://arxiv.org/pdf/2009.05794.pdf",
     "pdf", 200_000),

    ("gdpr_adtech_guidance",
     "edpb_cookie_banner_taskforce_final_2023",
     "https://www.edpb.europa.eu/system/files/2023-01/edpb_report_202301_workreportcookiebannertaskforce_en.pdf",
     "pdf", 100_000),
    ("gdpr_adtech_guidance",
     "edpb_guidelines_03_2022_consent_v2",
     "https://www.edpb.europa.eu/system/files/2023-05/edpb_guidelines_202203_darkpatterns_v2_en_0.pdf",
     "pdf", 200_000),
    ("cac_personal_info",
     "pipl_english_stanford_digichina_2021",
     "https://digichina.stanford.edu/wp-content/uploads/2021/08/Personal-Information-Protection-Law-of-the-Peoples-Republic-of-China.pdf",
     "pdf", 80_000),
    ("apple_att_framework",
     "apple_platform_security_guide",
     "https://help.apple.com/pdf/security/en_US/apple-platform-security-guide.pdf",
     "pdf", 1_000_000),

    ("iab_audience_taxonomy",
     "iab_audience_taxonomy_guidebook_v1_1",
     "https://www.iab.com/wp-content/uploads/2020/07/IAB-Tech-Lab_Audience-Taxonomy-1.1.pdf",
     "pdf", 80_000),
    ("iab_content_taxonomy",
     "iab_content_taxonomy_guidebook_v3_0",
     "https://www.iab.com/wp-content/uploads/2022/10/IAB-Tech-Lab_Content-Taxonomy-3.0.pdf",
     "pdf", 80_000),

    ("fdroid_catalog",
     "fdroid_inclusion_policy",
     "https://f-droid.org/en/docs/Inclusion_Policy/",
     "html", 8_000),
    ("fdroid_catalog",
     "fdroid_index_v1_schema_wiki",
     "https://gitlab.com/fdroid/fdroidserver/-/wikis/Documentation",
     "html", 5_000),

    ("movielens_small",
     "ml_latest_small_readme",
     "https://files.grouplens.org/datasets/movielens/ml-latest-small-README.html",
     "html", 3_000),

    ("cn_internet_ad_regulation",
     "samr_order72_govcn_direct",
     "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2023/art_d93a579afd45413e8576e4623fab348f.html",
     "html", 8_000),
]


def _sha16(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def _try_fetch(url: str, *, timeout: int = 90) -> tuple[bytes, int, str | None]:
    try:
        resp = requests.get(
            url, timeout=timeout,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "*/*",
                "Accept-Language": "en-US,en;q=0.9",
            },
            allow_redirects=True,
        )
    except Exception as exc:
        return b"", 0, f"requests_exception: {exc}"
    if resp.status_code >= 400:
        return resp.content, resp.status_code, f"http_{resp.status_code}"
    return resp.content, resp.status_code, None


def _wayback_url(url: str) -> str | None:
    api = f"https://archive.org/wayback/available?url={url}"
    try:
        r = requests.get(api, timeout=30,
                         headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        snap = r.json().get("archived_snapshots", {}).get("closest", {})
        if not snap.get("available"):
            return None
        wb_url = snap.get("url", "")
        if "id_/" not in wb_url:
            wb_url = wb_url.replace("/http", "id_/http", 1).replace(
                "/https", "id_/https", 1)
        return wb_url
    except Exception:
        return None


def _ext_for_kind(kind: str) -> str:
    return {
        "pdf": "pdf", "html": "html", "md": "md", "json": "json",
        "yaml": "yml", "yml": "yml", "py": "py", "txt": "txt",
        "xml": "xml", "tsv": "tsv", "csv": "csv",
    }.get(kind, kind)


def _looks_like_html_error(blob: bytes, expected_kind: str) -> bool:
    if expected_kind != "pdf":
        return False
    return not blob.startswith(b"%PDF")


def _append_manifest(source_id: str, record: dict) -> None:
    out_dir = docs_dir(source_id)
    ensure_dir(out_dir)
    manifest_path = out_dir / "_manifest.jsonl"
    rows: dict[str, dict] = {}
    if manifest_path.exists():
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                rows[r.get("slice_key", "")] = r
            except json.JSONDecodeError:
                continue
    rows[record["slice_key"]] = record
    with open(manifest_path, "w", encoding="utf-8") as fh:
        for k in sorted(rows.keys()):
            fh.write(json.dumps(rows[k], ensure_ascii=False) + "\n")


def fetch_one(source_id: str, slice_key: str, url: str, kind: str,
              min_bytes: int) -> dict:
    out_dir = ensure_dir(docs_dir(source_id))
    fname = f"{slice_key}.{_ext_for_kind(kind)}"
    out_path = out_dir / fname
    now = lambda: dt.datetime.now(dt.timezone.utc).isoformat()

    if out_path.exists() and out_path.stat().st_size >= min_bytes:
        blob = out_path.read_bytes()
        if not _looks_like_html_error(blob, kind):
            return {
                "source_id": source_id,
                "slice_key": slice_key,
                "status": "already_present",
                "url": url,
                "path": str(out_path.relative_to(SCENARIO_DIR)),
                "kind": kind,
                "bytes": len(blob),
                "sha16": _sha16(blob),
                "retrieved_at": dt.datetime.fromtimestamp(
                    out_path.stat().st_mtime, tz=dt.timezone.utc).isoformat(),
            }

    print(f"  [direct] {source_id}/{slice_key} <- {url}", flush=True)
    blob, status, reason = _try_fetch(url)

    if not reason and len(blob) >= min_bytes and not _looks_like_html_error(blob, kind):
        out_path.write_bytes(blob)
        return {
            "source_id": source_id,
            "slice_key": slice_key,
            "status": "ok",
            "url": url,
            "path": str(out_path.relative_to(SCENARIO_DIR)),
            "kind": kind,
            "bytes": len(blob),
            "sha16": _sha16(blob),
            "retrieved_at": now(),
        }
    if not reason and len(blob) < min_bytes:
        reason = f"too_small_{len(blob)}_bytes"
    elif not reason and _looks_like_html_error(blob, kind):
        reason = "got_html_not_pdf_soft_404"

    wb = _wayback_url(url)
    if wb:
        print(f"  [wayback] {source_id}/{slice_key} <- {wb}", flush=True)
        wb_blob, wb_status, wb_reason = _try_fetch(wb)
        if (not wb_reason and len(wb_blob) >= min_bytes
                and not _looks_like_html_error(wb_blob, kind)):
            out_path.write_bytes(wb_blob)
            return {
                "source_id": source_id,
                "slice_key": slice_key,
                "status": "wayback",
                "url": wb,
                "primary_url": url,
                "path": str(out_path.relative_to(SCENARIO_DIR)),
                "kind": kind,
                "bytes": len(wb_blob),
                "sha16": _sha16(wb_blob),
                "retrieved_at": now(),
            }
        if not wb_reason:
            wb_reason = f"wayback_too_small_or_html_{len(wb_blob)}_bytes"
        reason = f"{reason}; wayback_{wb_reason}"
    else:
        reason = f"{reason}; no_wayback_snapshot"

    return {
        "source_id": source_id,
        "slice_key": slice_key,
        "status": "unfetchable",
        "url": url,
        "kind": kind,
        "reason": reason,
        "retrieved_at": now(),
    }


def main() -> int:
    results = []
    for source_id, slice_key, url, kind, min_bytes in TARGETS:
        rec = fetch_one(source_id, slice_key, url, kind, min_bytes)
        results.append(rec)
        _append_manifest(source_id, rec)
        time.sleep(0.8)

    ok = [r for r in results if r["status"] in ("ok", "wayback", "already_present")]
    bad = [r for r in results if r["status"] == "unfetchable"]
    total_bytes = sum(r.get("bytes", 0) for r in ok)
    print(f"\n[summary] captured {len(ok)}/{len(results)} "
          f"({total_bytes/1_000_000:.1f} MB); unfetchable {len(bad)}", flush=True)
    for r in bad:
        print(f"  unfetchable: {r['source_id']}/{r['slice_key']} — {r['reason']}",
              flush=True)

    report_path = SCENARIO_DIR / "output" / "summary" / "fetch_authoritative_pdfs_report.json"
    ensure_dir(report_path.parent)
    report_path.write_text(json.dumps({
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "ok_count": len(ok),
        "unfetchable_count": len(bad),
        "total_bytes_captured": total_bytes,
        "results": results,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
