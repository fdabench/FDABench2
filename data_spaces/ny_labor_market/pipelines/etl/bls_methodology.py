from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_dir, stream_to_file, record_slice, log_bootstrap, log_decision,
    already_ok, sha16_file, integrity_pdf, http_client,
)

LAYER = "methodology"
SOURCE_ID = "bls_handbook_methods"

DOCS = [
    ("hom_laus", "https://www.bls.gov/opub/hom/lau/pdf/lau.pdf"),
    ("hom_ces", "https://www.bls.gov/opub/hom/ces/pdf/ces.pdf"),
    ("hom_cew", "https://www.bls.gov/opub/hom/cew/pdf/cew.pdf"),
    ("hom_jlt", "https://www.bls.gov/opub/hom/jlt/pdf/jlt.pdf"),
    ("hom_calc", "https://www.bls.gov/opub/hom/calc/pdf/calc.pdf"),
]


def bootstrap() -> dict:
    out = doc_dir(LAYER, "bls_handbook")
    n_ok = n_fail = 0
    with http_client() as client:
        for slug, url in DOCS:
            dest = out / f"{slug}.pdf"
            if already_ok(LAYER, SOURCE_ID, slug, doc=True):
                n_ok += 1
                continue
            try:
                stream_to_file(client, url, dest)
                ok, why = integrity_pdf(dest)
                if not ok:
                    record_slice(LAYER, SOURCE_ID, slug, "fail",
                                 doc=True, reason=why, url=url)
                    n_fail += 1
                    continue
                record_slice(LAYER, SOURCE_ID, slug, "ok",
                             doc=True, sha=sha16_file(dest), url=url,
                             bytes=dest.stat().st_size)
                n_ok += 1
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slug, "fail",
                             doc=True, reason=str(exc), url=url)
                log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                             f"{slug}: {exc}")
                n_fail += 1
    log_bootstrap(SOURCE_ID, "ok", docs_ok=n_ok, docs_fail=n_fail)
    return {"kind": "module", "docs_ok": n_ok, "docs_fail": n_fail}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
