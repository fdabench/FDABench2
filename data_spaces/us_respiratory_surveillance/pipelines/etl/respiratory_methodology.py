from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT,
    already_ok,
    doc_manifest_path,
    fetch_with_retry,
    integrity_html,
    integrity_pdf,
    log_decision,
    record_doc_slice,
    sha16,
    write_last_extracted,
)

LAYER = "methodology"
SOURCE_ID = "respiratory_data_methodology"

DOCS: list[tuple[str, str, str]] = [
    ("ilinet_overview",                 "html",
     "https://www.cdc.gov/flu/php/surveillance/overview.html"),
    ("nrevss_labs_landing",             "html",
     "https://www.cdc.gov/surveillance/nrevss/labs/index.html"),
    ("nrevss_overview",                 "html",
     "https://www.cdc.gov/surveillance/nrevss/index.html"),
    ("respnet_methods",                 "html",
     "https://www.cdc.gov/resp-net/about/methods.html"),
    ("fluvaxview_methodology",          "html",
     "https://www.cdc.gov/fluvaxview/methodology/index.html"),
    ("nchs_pi_mortality_methodology",   "html",
     "https://www.cdc.gov/nchs/nvss/vsrr/covid19/index.htm"),
    ("acs5_subject_definitions_2023",   "pdf",
     "https://www2.census.gov/programs-surveys/acs/tech_docs/subject_definitions/2023_ACSSubjectDefinitions.pdf"),
    ("ghcnd_readme",                    "txt",
     "https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt"),
]

WAYBACK_PREFIX = "https://web.archive.org/web/2024id_/"


def _check_integrity(kind: str, content: bytes) -> tuple[bool, str]:
    if kind == "pdf":
        return integrity_pdf(content)
    if kind == "html":
        return integrity_html(content)
    if kind == "txt":
        if len(content) < 1024:
            return False, f"txt_too_small_{len(content)}"
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            try:
                content.decode("latin-1")
            except Exception as exc:
                return False, f"txt_decode_fail:{exc.__class__.__name__}"
        return True, ""
    return False, f"unknown_kind:{kind}"


def _attempt(client: httpx.Client, url: str, kind: str) -> tuple[bool, bytes | None, str]:
    try:
        resp = fetch_with_retry(client, "GET", url)
    except Exception as exc:
        return False, None, f"fetch_exc:{exc.__class__.__name__}:{exc}"
    if resp.status_code != 200:
        return False, None, f"http_{resp.status_code}"
    ok, why = _check_integrity(kind, resp.content)
    if not ok:
        return False, resp.content, why
    return True, resp.content, ""


def run() -> None:
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    raw_dir = SCENARIO_ROOT / "output" / "documents" / LAYER / SOURCE_ID / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest = doc_manifest_path(LAYER, SOURCE_ID)

    n_ok = 0
    n_fail = 0
    with httpx.Client(headers=headers, timeout=60, follow_redirects=True) as client:
        for slug, kind, url in DOCS:
            full_key = f"{slug}.{kind if kind != 'html' else 'html'}"
            full_key = f"{slug}.{kind}"
            if already_ok(manifest, SOURCE_ID, full_key):
                n_ok += 1
                continue

            ok, content, reason = _attempt(client, url, kind)
            source_url = url
            if not ok and (reason.startswith("http_4") or reason.startswith("fetch_exc")):
                wb_url = WAYBACK_PREFIX + url
                log_decision("bootstrap", SOURCE_ID, "wayback_fallback",
                             f"{slug}: primary={reason}; trying wayback")
                ok2, content2, reason2 = _attempt(client, wb_url, kind)
                if ok2:
                    ok, content, reason = True, content2, ""
                    source_url = wb_url
                else:
                    reason = f"primary={reason};wayback={reason2}"

            if not ok:
                record_doc_slice(LAYER, SOURCE_ID, full_key, "fail",
                                 reason=reason, url=url,
                                 bytes=(len(content) if content is not None else 0))
                log_decision("bootstrap", SOURCE_ID, "unfetchable",
                             f"{full_key}: {reason}")
                n_fail += 1
                time.sleep(0.5)
                continue

            assert content is not None
            (raw_dir / full_key).write_bytes(content)
            record_doc_slice(LAYER, SOURCE_ID, full_key, "ok",
                             url=source_url, kind=kind,
                             bytes=len(content), sha16=sha16(content))
            n_ok += 1
            time.sleep(0.7)

    if n_ok:
        write_last_extracted(SOURCE_ID)
    print(f"{SOURCE_ID}: ok={n_ok} fail={n_fail}")


def main() -> None:
    run()


if __name__ == "__main__":
    main()
