from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_dir, fetch_with_retry, record_slice, log_bootstrap, log_decision,
    already_ok, sha16_file, integrity_pdf, http_client,
)

LAYER = "methodology"
SOURCE_ID = "dol_eta_handbook_401"

DOCS = [
    ("handbook_401_5th_2017",
     "https://www.dol.gov/sites/dolgov/files/ETA/handbooks/2017/ETHand401_5th.pdf"),
    ("eta_539_handbook_chapter",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6e539.pdf"),
    ("eta_5159_handbook_chapter_a",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6e5159a.pdf"),
    ("eta_5159_handbook_chapter_b",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6e5159b.pdf"),
    ("eta_5159_handbook_peuc",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6p5159.pdf"),
    ("eta_5159_handbook_workshare",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6e5159c.pdf"),
    ("eta_9050_handbook_a",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6e9050a.pdf"),
    ("eta_9050_handbook_b",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6e9050b.pdf"),
    ("eta_9050_handbook_workshare",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6e9050c.pdf"),
    ("handbook_402_4024c6_master",
     "https://oui.doleta.gov/dmstree/handbooks/402/402_4/4024c6/4024c6.pdf"),
]


def bootstrap() -> dict:
    out = doc_dir(LAYER, "dol_eta")
    n_ok = n_fail = 0
    with http_client() as client:
        for slug, url in DOCS:
            dest = out / f"{slug}.pdf"
            slice_key = slug
            if already_ok(LAYER, SOURCE_ID, slice_key, doc=True) and dest.exists():
                n_ok += 1
                continue
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200 or len(resp.content) < 50_000:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True, reason=f"http_{resp.status_code}_size_{len(resp.content)}",
                                 url=url)
                    n_fail += 1
                    continue
                dest.write_bytes(resp.content)
                ok, why = integrity_pdf(dest)
                if not ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True, reason=why, url=url)
                    dest.unlink(missing_ok=True)
                    n_fail += 1
                    log_decision("bootstrap", SOURCE_ID, "integrity_fail",
                                 f"{slug}: {why}")
                    continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             doc=True, sha=sha16_file(dest), url=url,
                             bytes=dest.stat().st_size)
                n_ok += 1
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             doc=True, reason=str(exc), url=url)
                log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                             f"{slug}: {exc}")
                n_fail += 1

    log_bootstrap(SOURCE_ID, "ok", docs_ok=n_ok, docs_fail=n_fail)
    return {"kind": "module", "docs_ok": n_ok, "docs_fail": n_fail}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
