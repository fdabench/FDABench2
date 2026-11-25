from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_raw_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file, stream_to_file,
    integrity_check_pdf, integrity_check_html,
)

LAYER = "methodology"
SOURCE_ID = "ag_data_methodology"

DOCS = [
    {
        "slug": "wasde_landing_methodology",
        "url": "https://www.usda.gov/about-usda/general-information/staff-offices/office-chief-economist/commodity-markets/wasde-report",
        "kind": "html",
    },
    {
        "slug": "wasde_secretarial_lockup_procedures",
        "url": "https://www.usda.gov/sites/default/files/documents/wasde-procedures.pdf",
        "kind": "pdf",
    },
    {
        "slug": "cftc_cot_explanatory_landing",
        "url": "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm",
        "kind": "html",
    },
    {
        "slug": "cftc_disaggregated_cot_explanatory_notes",
        "url": "https://www.cftc.gov/sites/default/files/idc/groups/public/@commitmentsoftraders/documents/file/disaggregatedcotexplanatorynot.pdf",
        "kind": "pdf",
    },
    {
        "slug": "cftc_traders_in_financial_futures_explanatory_notes",
        "url": "https://www.cftc.gov/sites/default/files/idc/groups/public/@commitmentsoftraders/documents/file/tfmexplanatorynotes.pdf",
        "kind": "pdf",
    },
    {
        "slug": "fas_psd_about",
        "url": "https://apps.fas.usda.gov/psdonline/about.aspx",
        "kind": "html",
    },
    {
        "slug": "fas_psd_online_user_guide",
        "url": "https://apps.fas.usda.gov/psdonline/Files/PSD_Online_User_Guide.pdf",
        "kind": "pdf",
    },
]


def wayback(url: str) -> str:
    return f"https://web.archive.org/web/2024id_/{url}"


def append_local_manifest(manifest_path: Path, row: dict) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("a") as fh:
        fh.write(json.dumps(row) + "\n")


def integrity_check(kind: str, dest: Path) -> tuple[bool, str]:
    if kind == "pdf":
        return integrity_check_pdf(dest)
    return integrity_check_html(dest)


def try_fetch(client: httpx.Client, url: str, dest: Path, kind: str) -> tuple[bool, str, int]:
    try:
        resp = fetch_with_retry(client, "GET", url)
    except Exception as exc:
        return False, f"fetch_exc:{type(exc).__name__}:{str(exc)[:200]}", 0
    if resp.status_code != 200:
        return False, f"http_{resp.status_code}", 0
    if len(resp.content) < 1024:
        return False, f"too_small_{len(resp.content)}", 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(resp.content)
    ok, reason = integrity_check(kind, dest)
    if not ok:
        return False, reason, dest.stat().st_size
    return True, "ok", dest.stat().st_size


def main() -> None:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; datacollect/us_agriculture_commodities; +ag_data_methodology)",
        "Accept": "text/html,application/xhtml+xml,application/xml,application/pdf;q=0.9,*/*;q=0.8",
    }
    out_dir = doc_raw_dir(LAYER, SOURCE_ID)
    local_manifest = out_dir / "_manifest.jsonl"

    n_ok = n_fail = 0
    results: list[dict] = []

    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        for doc in DOCS:
            slug = doc["slug"]
            kind = doc["kind"]
            url = doc["url"]
            ext = "pdf" if kind == "pdf" else "html"
            slice_key = slug
            dest = out_dir / f"{slug}.{ext}"

            if already_ok(LAYER, SOURCE_ID, slice_key) and dest.exists():
                print(f"  {slug}: cached")
                results.append({"slug": slug, "status": "cached", "url": url})
                n_ok += 1
                continue

            ok, reason, n_bytes = try_fetch(client, url, dest, kind)
            used_url = url
            via_wayback = False

            if not ok:
                if reason.startswith("http_4") or reason.startswith("http_5") or reason.startswith("fetch_exc") or reason.startswith("html_visible_only") or reason.startswith("pdf_"):
                    wb = wayback(url)
                    log_decision("bootstrap", SOURCE_ID, "wayback_retry",
                                 f"{slug}: primary failed ({reason}); trying {wb}")
                    ok2, reason2, n_bytes2 = try_fetch(client, wb, dest, kind)
                    if ok2:
                        ok, reason, n_bytes = ok2, reason2, n_bytes2
                        used_url = wb
                        via_wayback = True

            row = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "slug": slug,
                "kind": kind,
                "primary_url": url,
                "fetched_url": used_url,
                "via_wayback": via_wayback,
                "status": "ok" if ok else "fail",
                "reason": reason,
                "bytes": n_bytes,
                "path": str(dest.relative_to(Path(__file__).resolve().parent.parent)) if ok else None,
                "sha16": sha16_file(dest) if ok and dest.exists() else None,
            }
            append_local_manifest(local_manifest, row)
            results.append({"slug": slug, "status": "ok" if ok else "fail",
                            "via_wayback": via_wayback, "reason": reason, "url": used_url})

            if ok:
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=used_url, primary_url=url, via_wayback=via_wayback,
                             bytes=n_bytes, sha16=row["sha16"], kind=kind)
                print(f"  {slug}: OK ({n_bytes} bytes{' via wayback' if via_wayback else ''})")
                n_ok += 1
            else:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=used_url, primary_url=url, via_wayback=via_wayback,
                             error=reason, kind=kind)
                log_decision("bootstrap", SOURCE_ID, "unfetchable",
                             f"{slug}: {reason} (last_url={used_url})")
                if dest.exists():
                    try:
                        dest.unlink()
                    except OSError:
                        pass
                print(f"  {slug}: FAIL {reason}")
                n_fail += 1

    log_bootstrap(SOURCE_ID, "ok" if n_ok else "fail",
                  docs_ok=n_ok, docs_fail=n_fail, total=len(DOCS))

    print(f"\nag_data_methodology: {n_ok} ok / {n_fail} fail of {len(DOCS)}")
    for r in results:
        marker = "OK " if r["status"] in ("ok", "cached") else "FAIL"
        wb = " (wayback)" if r.get("via_wayback") else ""
        extra = f" — {r.get('reason')}" if r["status"] == "fail" else ""
        print(f"  [{marker}] {r['slug']}{wb}{extra}")


if __name__ == "__main__":
    main()
