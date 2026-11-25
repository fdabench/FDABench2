from __future__ import annotations

import hashlib
import json
import re
import ssl
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_ROOT = ROOT / "output/documents/methodology/mortgage_data_methodology"
RAW_DIR = OUT_ROOT / "raw"
MANIFEST = OUT_ROOT / "_manifest.jsonl"

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64; rv:122.0) "
              "Gecko/20100101 Firefox/122.0")

TARGETS: list[tuple[str, str, str]] = [
    ("hmda_lar_data_fields",
     "https://ffiec.cfpb.gov/documentation/publications/loan-level-datasets/lar-data-fields",
     "html"),
    ("hmda_filing_instructions_guide_2018",
     "https://files.consumerfinance.gov/f/documents/cfpb_hmda_fig-2018.pdf",
     "pdf"),
    ("hmda_filing_instructions_guide_2020",
     "https://files.consumerfinance.gov/f/documents/cfpb_hmda_filing-instructions-guide_2020.pdf",
     "pdf"),
    ("hmda_filing_instructions_guide_2022",
     "https://ffiec.cfpb.gov/documentation/publications/loan-level-datasets/lar-data-fields",
     "html"),
    ("hmda_filing_instructions_guide_2024",
     "https://ffiec.cfpb.gov/documentation/publications/loan-level-datasets/lar-data-fields",
     "html"),
    ("cfpb_complaints_data_use_landing",
     "https://www.consumerfinance.gov/data-research/consumer-complaints/",
     "html"),
    ("cfpb_complaints_field_reference",
     "https://files.consumerfinance.gov/ccdb/help/data-dictionary.pdf",
     "pdf"),
    ("openfema_disasters_v2_landing",
     "https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2",
     "html"),
    ("fdic_bankfind_data_dictionary",
     "https://banks.data.fdic.gov/docs/",
     "html"),
]

HMDA_HISTORIC_FALLBACK = (
    "https://www.consumerfinance.gov/data-research/hmda/historic-data/?geo=ny"
)

POWER_OF_TWO_MARKERS = [512 * 1024, 1024 * 1024, 2 * 1024 * 1024,
                        4 * 1024 * 1024, 8 * 1024 * 1024]


def _ssl_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _request(url: str) -> urllib.request.Request:
    return urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
    })


def fetch(url: str, dest: Path, timeout: int = 60) -> tuple[int, bytes]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = _request(url)
    with urllib.request.urlopen(req, context=_ssl_ctx(), timeout=timeout) as resp:
        body = resp.read()
        status = resp.status
    return status, body


def integrity_ok(path: Path, kind: str) -> tuple[bool, str]:
    if not path.exists():
        return False, "missing"
    size = path.stat().st_size
    if size < 1024:
        return False, f"too_small_{size}"
    for marker in POWER_OF_TWO_MARKERS:
        if abs(size - marker) <= 256:
            return False, f"size_power_of_two near {marker}"
    if kind == "pdf":
        head = path.read_bytes()[:8]
        if not head.startswith(b"%PDF"):
            return False, "pdf_no_header"
        tail = path.read_bytes()[-2048:]
        if b"%%EOF" not in tail:
            return False, "pdf_no_eof"
    elif kind == "html":
        text = path.read_text(errors="ignore")
        text = re.sub(r"<script.*?</script>", "", text, flags=re.S | re.I)
        text = re.sub(r"<style.*?</style>", "", text, flags=re.S | re.I)
        visible = re.sub(r"<[^>]+>", " ", text).strip()
        if len(visible) < 1500:
            return False, f"html_low_density visible={len(visible)}"
    return True, ""


def md5_of(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


def wayback_url(url: str) -> str:
    return f"https://web.archive.org/web/2024id_/{url}"


def try_fetch(url: str, dest: Path, kind: str) -> dict:
    try:
        status, body = fetch(url, dest)
    except urllib.error.HTTPError as e:
        return {"status_code": e.code, "ok": False,
                "reason": f"http_{e.code}", "url": url}
    except Exception as e:
        return {"status_code": None, "ok": False,
                "reason": f"exc:{type(e).__name__}:{e}", "url": url}
    if status != 200 or len(body) < 1024:
        return {"status_code": status, "ok": False,
                "reason": f"http_{status}_size_{len(body)}", "url": url}
    if kind == "pdf" and not body[:8].startswith(b"%PDF"):
        return {"status_code": status, "ok": False,
                "reason": "kind_mismatch:got_non_pdf_body",
                "url": url, "size_bytes": len(body)}
    if kind == "html":
        head = body[:512].lstrip().lower()
        if not (head.startswith(b"<") or b"<html" in head or b"<!doctype" in head):
            return {"status_code": status, "ok": False,
                    "reason": "kind_mismatch:got_non_html_body",
                    "url": url, "size_bytes": len(body)}
    dest.write_bytes(body)
    ok, why = integrity_ok(dest, kind)
    if not ok:
        return {"status_code": status, "ok": False,
                "reason": f"integrity:{why}", "url": url,
                "size_bytes": len(body), "md5": md5_of(body)}
    return {"status_code": status, "ok": True, "url": url,
            "size_bytes": len(body), "md5": md5_of(body)}


def fetch_target(slug: str, url: str, kind: str) -> dict:
    ext = "pdf" if kind == "pdf" else "html"
    dest = RAW_DIR / f"{slug}.{ext}"
    if dest.exists():
        ok, why = integrity_ok(dest, kind)
        if ok:
            return {"slug": slug, "status": "ok",
                    "via": "cached", "url": url,
                    "size_bytes": dest.stat().st_size,
                    "path": str(dest.relative_to(ROOT))}

    attempts: list[dict] = []

    r1 = try_fetch(url, dest, kind)
    attempts.append({"via": "primary", **r1})
    if r1["ok"]:
        return {"slug": slug, "status": "ok", "via": "primary",
                "url": r1["url"], "size_bytes": r1["size_bytes"],
                "md5": r1["md5"], "path": str(dest.relative_to(ROOT)),
                "attempts": attempts}

    w_url = wayback_url(url)
    r2 = try_fetch(w_url, dest, kind)
    attempts.append({"via": "wayback", **r2})
    if r2["ok"]:
        return {"slug": slug, "status": "ok", "via": "wayback",
                "url": r2["url"], "size_bytes": r2["size_bytes"],
                "md5": r2["md5"], "path": str(dest.relative_to(ROOT)),
                "attempts": attempts}

    if slug.startswith("hmda_filing_instructions_guide_"):
        idx_dest = RAW_DIR / f"{slug}__historic_archive_index.html"
        r3 = try_fetch(HMDA_HISTORIC_FALLBACK, idx_dest, "html")
        attempts.append({"via": "hmda_historic_archive", **r3})

    return {"slug": slug, "status": "fail", "via": "none",
            "url": url, "attempts": attempts}


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).isoformat()
    rows: list[dict] = []

    for slug, url, kind in TARGETS:
        print(f"[{slug}] {url}")
        result = fetch_target(slug, url, kind)
        result["source_id"] = "mortgage_data_methodology"
        result["slug"] = slug
        result["kind"] = kind
        result["retrieved_at"] = fetched_at
        rows.append(result)
        if result["status"] == "ok":
            print(f"  OK via={result['via']} bytes={result.get('size_bytes')}")
        else:
            for a in result.get("attempts", []):
                print(f"  -- attempt via={a.get('via')} ok={a.get('ok')} "
                      f"reason={a.get('reason')}")
            print(f"  FAIL {slug}")
        time.sleep(0.4)

    with MANIFEST.open("a") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")

    n_ok = sum(1 for r in rows if r["status"] == "ok")
    n_fail = sum(1 for r in rows if r["status"] != "ok")
    print(f"\n[mortgage_data_methodology] ok={n_ok} fail={n_fail} "
          f"manifest={MANIFEST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
