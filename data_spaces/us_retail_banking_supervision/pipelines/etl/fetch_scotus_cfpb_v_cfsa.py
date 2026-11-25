from __future__ import annotations

from ._common import (
    DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes,
)

SOURCE_ID = "scotus_cfpb_v_cfsa"
LAYER = "judicial_opinion"

URLS = {
    "scotus_22-448_opinion.pdf": "https://www.supremecourt.gov/opinions/23pdf/22-448_o7jp.pdf",
    "5th_cir_21-50826_opinion.pdf": "https://www.ca5.uscourts.gov/opinions/pub/21/21-50826-CV0.pdf",
}


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "scotus_cfpb_v_cfsa"
    doc_dir.mkdir(parents=True, exist_ok=True)

    n_ok = 0
    n_fail = 0
    for fname, url in URLS.items():
        slice_key = f"file={fname}"
        r = http_get(url, timeout=120.0)
        if r.error or r.status != 200:
            append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                            retrieved_at=now_iso(), url=url,
                            integrity_reason=r.error or f"http_{r.status}"), LAYER)
            n_fail += 1
            continue
        ok, reason = pdf_integrity_ok(r.content)
        if not ok:
            append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                            retrieved_at=now_iso(), url=url, bytes=len(r.content),
                            integrity_reason=reason), LAYER)
            n_fail += 1
            continue
        out = doc_dir / fname
        write_bytes(out, r.content)
        append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                        retrieved_at=now_iso(), url=url, bytes=len(r.content),
                        sha16=sha16(r.content), md5=md5(r.content)), LAYER)
        n_ok += 1

    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial", ok=n_ok, fail=n_fail)
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
