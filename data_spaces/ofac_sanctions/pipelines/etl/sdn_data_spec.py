from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, already_ok, check_html, check_pdf, check_xml,
    doc_manifest_path, fetch_with_retry, log_decision, make_client, now_iso,
    polite_sleep, record_bootstrap_row, record_doc_slice, record_failure,
    sha16,
)

SOURCE_ID = "ofac_sdn_data_spec"
LAYER = "methodology"

RAW_DIR = SCENARIO_ROOT / "output" / "documents" / LAYER / SOURCE_ID / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


DOCS: list[tuple[str, str, str]] = [
    ("sdn_data_formats_landing",
     "https://ofac.treasury.gov/specially-designated-nationals-list-data-formats-data-schemas",
     "html"),
    ("sanctions_list_service_landing",
     "https://sanctionslistservice.ofac.treas.gov/",
     "html"),
    ("sdn_advanced_schema_notes",
     "https://www.treasury.gov/ofac/downloads/sdn_advanced_notes.pdf",
     "pdf"),
    ("sdn_advanced_dat_spec",
     "https://www.treasury.gov/ofac/downloads/dat_spec.pdf",
     "pdf"),
    ("consolidated_list_data_format",
     "https://ofac.treasury.gov/consolidated-sanctions-list-non-sdn-lists",
     "html"),
    ("sdn_xml_format_v3",
     "https://www.treasury.gov/ofac/downloads/sdn.xsd",
     "xml"),
    ("sls_developer_overview",
     "https://sanctionslistservice.ofac.treas.gov/api-docs",
     "html"),
]


CDX_API = "https://web.archive.org/cdx/search/cdx"


def _check(kind: str, content: bytes) -> tuple[bool, str]:
    if kind == "pdf":
        return check_pdf(content)
    if kind == "xml":
        return check_xml(content)
    return check_html(content)


def _wayback_candidates(client, url: str) -> list[str]:
    try:
        resp = fetch_with_retry(
            client, "GET", CDX_API,
            params={
                "url": url,
                "output": "json",
                "limit": "10",
                "filter": "statuscode:200",
            },
        )
    except Exception:
        return [f"https://web.archive.org/web/2024id_/{url}"]
    if resp.status_code != 200:
        return [f"https://web.archive.org/web/2024id_/{url}"]
    try:
        rows = resp.json()
    except Exception:
        return [f"https://web.archive.org/web/2024id_/{url}"]
    if not rows or len(rows) < 2:
        return [f"https://web.archive.org/web/2024id_/{url}"]

    header = rows[0]
    ts_idx = header.index("timestamp")
    orig_idx = header.index("original")
    len_idx = header.index("length") if "length" in header else None

    snaps = rows[1:]
    if len_idx is not None:
        snaps.sort(key=lambda r: (int(r[len_idx] or 0), r[ts_idx]), reverse=True)
    else:
        snaps.sort(key=lambda r: r[ts_idx], reverse=True)

    return [
        f"https://web.archive.org/web/{r[ts_idx]}id_/{r[orig_idx]}"
        for r in snaps[:5]
    ]


def fetch_one(client, slug: str, url: str, kind: str) -> tuple[str, str, int, str]:
    last_reason = ""

    try:
        resp = fetch_with_retry(client, "GET", url)
        polite_sleep(0.6)
        if resp.status_code == 200 and resp.content:
            ok, reason = _check(kind, resp.content)
            if ok:
                content = resp.content
                ext = {"html": "html", "pdf": "pdf",
                       "xml": "xsd" if "xsd" in url else "xml"}[kind]
                dest = RAW_DIR / f"{slug}.{ext}"
                dest.write_bytes(content)
                record_doc_slice(
                    LAYER, SOURCE_ID, slug, "ok",
                    url=url, primary_url=url, kind=kind,
                    byte_size=len(content), md5=sha16(content),
                    via="primary",
                    path=str(dest.relative_to(SCENARIO_ROOT)),
                )
                return ("ok", url, len(content), "")
            last_reason = f"primary_integrity:{reason}"
        else:
            last_reason = f"primary_http_{resp.status_code}"
    except Exception as exc:
        last_reason = f"primary_error:{exc}"

    candidates = _wayback_candidates(client, url)
    for wb_url in candidates:
        try:
            resp = fetch_with_retry(client, "GET", wb_url)
            polite_sleep(0.6)
        except Exception as exc:
            last_reason = f"wayback_error:{exc}"
            continue
        if resp.status_code != 200 or not resp.content:
            last_reason = f"wayback_http_{resp.status_code}"
            continue
        ok, reason = _check(kind, resp.content)
        if not ok:
            last_reason = f"wayback_integrity:{reason}"
            continue
        content = resp.content
        ext = {"html": "html", "pdf": "pdf",
               "xml": "xsd" if "xsd" in url else "xml"}[kind]
        dest = RAW_DIR / f"{slug}.{ext}"
        dest.write_bytes(content)
        record_doc_slice(
            LAYER, SOURCE_ID, slug, "wayback",
            url=wb_url, primary_url=url, kind=kind,
            byte_size=len(content), md5=sha16(content),
            via="wayback",
            path=str(dest.relative_to(SCENARIO_ROOT)),
        )
        return ("wayback", wb_url, len(content), "")

    record_failure(LAYER, SOURCE_ID, url, last_reason or "unknown", slug=slug, kind=kind)
    record_doc_slice(
        LAYER, SOURCE_ID, slug, "unfetchable",
        url=url, kind=kind, reason=last_reason or "unknown",
    )
    log_decision("bootstrap", SOURCE_ID, "unfetchable", f"{slug}: {last_reason}")
    return ("unfetchable", url, 0, last_reason or "unknown")


def main() -> dict:
    started = now_iso()
    mpath = doc_manifest_path(LAYER, SOURCE_ID)

    print(f"[sdn_data_spec] fetching {len(DOCS)} schema/spec docs into {RAW_DIR}")

    n_ok = 0
    n_wayback = 0
    n_unfetchable = 0
    total_bytes = 0
    per_url: list[dict] = []

    with make_client(timeout=60.0) as client:
        for slug, url, kind in DOCS:
            if already_ok(mpath, SOURCE_ID, slug):
                for ext in ("html", "pdf", "xml", "xsd"):
                    p = RAW_DIR / f"{slug}.{ext}"
                    if p.exists():
                        total_bytes += p.stat().st_size
                        per_url.append({"slug": slug, "status": "cached",
                                        "bytes": p.stat().st_size, "url": url})
                        n_ok += 1
                        break
                else:
                    per_url.append({"slug": slug, "status": "cached_no_file", "bytes": 0, "url": url})
                continue

            status, used_url, nbytes, reason = fetch_one(client, slug, url, kind)
            total_bytes += nbytes
            per_url.append({
                "slug": slug, "status": status, "bytes": nbytes,
                "url": used_url, "reason": reason,
            })
            if status == "ok":
                n_ok += 1
            elif status == "wayback":
                n_wayback += 1
            else:
                n_unfetchable += 1

    record_bootstrap_row(
        SOURCE_ID, started, now_iso(),
        slice_count_expected=len(DOCS),
        slice_count_ok=n_ok + n_wayback,
        slice_count_failed=n_unfetchable,
        status="ok" if (n_ok + n_wayback) > 0 else "failed",
        notes=(f"primary={n_ok} wayback={n_wayback} unfetchable={n_unfetchable} "
               f"total_bytes={total_bytes}"),
    )

    print(f"[sdn_data_spec] done — primary_ok={n_ok} wayback={n_wayback} "
          f"unfetchable={n_unfetchable} total_bytes={total_bytes}")
    for row in per_url:
        print(f"  {row['slug']:32s} {row['status']:12s} {row['bytes']:>10d} B  {row.get('reason', '')}")

    return {
        "kind": "module",
        "source_id": SOURCE_ID,
        "ok": n_ok,
        "wayback": n_wayback,
        "unfetchable": n_unfetchable,
        "total_bytes": total_bytes,
        "per_url": per_url,
    }


run_sync = main


if __name__ == "__main__":
    main()
