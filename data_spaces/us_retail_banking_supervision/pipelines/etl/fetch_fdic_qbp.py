from __future__ import annotations

import re

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, already_done,
)

SOURCE_ID = "fdic_qbp"
LAYER = "industry_context"
HUB_URL = "https://www.fdic.gov/analysis/quarterly-banking-profile/"


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "fdic_qbp"
    doc_dir.mkdir(parents=True, exist_ok=True)

    r = http_get(HUB_URL, timeout=60.0)
    if r.error or r.status != 200:
        append_bootstrap_log(SOURCE_ID, "fail", reason=r.error or f"http_{r.status}")
        return 1
    html = r.content.decode("utf-8", errors="replace")
    pdf_urls = sorted(set(re.findall(r'href="([^\"]+\.pdf)"', html, re.IGNORECASE)))
    pdf_urls = [
        u if u.startswith("http") else f"https://www.fdic.gov{u}"
        for u in pdf_urls
    ]
    pdf_urls = [u for u in pdf_urls if "qbp" in u.lower() or "quarterly" in u.lower()]

    n_ok = 0
    n_fail = 0
    for pdf_url in pdf_urls:
        fname = pdf_url.rsplit("/", 1)[-1]
        slice_key = f"pdf={fname}"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        pr = http_get(pdf_url, timeout=120.0)
        if pr.error or pr.status != 200:
            append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                            retrieved_at=now_iso(), url=pdf_url,
                            integrity_reason=pr.error or f"http_{pr.status}"), LAYER)
            n_fail += 1
            continue
        ok, reason = pdf_integrity_ok(pr.content)
        if not ok:
            append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                            retrieved_at=now_iso(), url=pdf_url, bytes=len(pr.content),
                            integrity_reason=reason), LAYER)
            n_fail += 1
            continue
        out = doc_dir / fname
        write_bytes(out, pr.content)
        append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                        retrieved_at=now_iso(), url=pdf_url, bytes=len(pr.content),
                        sha16=sha16(pr.content), md5=md5(pr.content)), LAYER)
        n_ok += 1

    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial",
                        pdf_ok=n_ok, pdf_fail=n_fail)
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
