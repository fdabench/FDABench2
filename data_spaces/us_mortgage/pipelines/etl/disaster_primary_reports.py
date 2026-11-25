from __future__ import annotations
import gzip
import hashlib
import json
import re
import ssl
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC_ROOT = ROOT / "output/documents/events/primary_reports"
DATA_ROOT = ROOT / "output/datasets/events/storm_events/raw"
MANIFEST = ROOT / "output/datasets/events/storm_events/_manifest.jsonl"

DOC_TARGETS = [
    ("https://www.nhc.noaa.gov/data/tcr/AL092021_Ida.pdf",
     "nhc/AL092021_Ida.pdf", "pdf"),
    ("https://www.nhc.noaa.gov/data/tcr/index.php?season=2021&basin=atl",
     "nhc/nhc_atlantic_2021_season_index.html", "html"),
    ("https://www.weather.gov/media/publications/assessments/Hurricane_Ida_Service_Assessment.pdf",
     "nws/Hurricane_Ida_Service_Assessment.pdf", "pdf"),
    ("https://www.weather.gov/media/publications/assessments/NWS_Joint_Regional_Service_Assessment_Dec_10-11_2021.pdf",
     "nws/NWS_Joint_Regional_SA_Dec_10-11_2021.pdf", "pdf"),
    ("https://www.weather.gov/publications/assessments",
     "nws/nws_service_assessments_index.html", "html"),
    ("https://aspr.hhs.gov/legal/PHE/Pages/2019-nCoV.aspx",
     "hhs/hhs_phe_covid19_current.html", "html"),
    ("https://web.archive.org/web/2020/https://www.phe.gov/emergency/news/healthactions/phe/Pages/2019-nCoV.aspx",
     "hhs/phe_declaration_2020-01-31_wayback.html", "html"),
    ("https://web.archive.org/web/2020*/https://www.phe.gov/emergency/news/healthactions/phe/Pages/2019-nCoV.aspx",
     "hhs/phe_wayback_index_2020.html", "html"),
]

NCEI_DIR = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
NCEI_YEARS = ["2021", "2022", "2023"]

POWER_OF_TWO_MARKERS = [512 * 1024, 1024 * 1024, 2 * 1024 * 1024,
                        4 * 1024 * 1024, 8 * 1024 * 1024]


def _ssl_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def fetch(url: str, dest: Path) -> tuple[int, str]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "datacollect/us_mortgage"})
    with urllib.request.urlopen(req, context=_ssl_ctx(), timeout=60) as resp:
        body = resp.read()
        status = resp.status
    dest.write_bytes(body)
    md5 = hashlib.md5(body).hexdigest()
    return status, md5


def integrity_ok(path: Path, kind: str) -> tuple[bool, str]:
    size = path.stat().st_size
    for marker in POWER_OF_TWO_MARKERS:
        if abs(size - marker) <= 256:
            return False, f"size_power_of_two near {marker}"
    if kind == "pdf":
        tail = path.read_bytes()[-2048:]
        if b"%%EOF" not in tail:
            return False, "pdf_no_eof"
    elif kind == "html":
        text = path.read_text(errors="ignore")
        text = re.sub(r"<script.*?</script>", "", text, flags=re.S | re.I)
        text = re.sub(r"<style.*?</style>", "", text, flags=re.S | re.I)
        visible = re.sub(r"<[^>]+>", " ", text).strip()
        if len(visible) < 4000:
            return False, f"html_low_density visible={len(visible)}"
    elif kind == "csv.gz":
        try:
            with gzip.open(path, "rt") as fh:
                first_lines = [next(fh) for _ in range(2)]
            if len(first_lines) < 2 or "," not in first_lines[0]:
                return False, "gzip_unexpected_format"
        except OSError as e:
            return False, f"gzip_unreadable {e}"
    return True, ""


def resolve_ncei_filenames() -> dict[str, str]:
    req = urllib.request.Request(NCEI_DIR,
                                 headers={"User-Agent": "datacollect/us_mortgage"})
    with urllib.request.urlopen(req, context=_ssl_ctx(), timeout=60) as resp:
        body = resp.read().decode("utf-8", errors="ignore")
    out = {}
    for year in NCEI_YEARS:
        pat = re.compile(rf'StormEvents_details-ftp_v1\.0_d{year}_c\d+\.csv\.gz')
        matches = sorted(set(pat.findall(body)))
        if matches:
            out[year] = matches[-1]
    return out


def main() -> None:
    DOC_ROOT.mkdir(parents=True, exist_ok=True)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).isoformat()
    manifest_lines: list[dict] = []

    for url, rel, kind in DOC_TARGETS:
        dest = DOC_ROOT / rel
        if dest.exists():
            ok, why = integrity_ok(dest, kind)
            if ok:
                print(f"  OK (cached) {rel}")
                continue
            print(f"  re-fetch (integrity={why}) {rel}")
        try:
            status, md5 = fetch(url, dest)
            ok, why = integrity_ok(dest, kind)
            print(f"  {'OK' if ok else 'FAIL'} {rel}  status={status} md5={md5[:8]} {why}")
        except Exception as e:
            print(f"  FAIL {rel}  exception={e}")

    print("\n[NCEI Storm Events]")
    name_by_year = resolve_ncei_filenames()
    for year, fname in name_by_year.items():
        url = NCEI_DIR + fname
        dest = DATA_ROOT / f"StormEvents_details_{year}.csv.gz"
        if dest.exists():
            ok, why = integrity_ok(dest, "csv.gz")
            if ok:
                print(f"  OK (cached) {dest.name}")
                manifest_lines.append({
                    "year": year, "file": dest.name, "source_filename": fname,
                    "url": url, "status": "ok", "fetched_at": fetched_at,
                    "size_bytes": dest.stat().st_size,
                })
                continue
        try:
            status, md5 = fetch(url, dest)
            ok, why = integrity_ok(dest, "csv.gz")
            entry = {
                "year": year, "file": dest.name, "source_filename": fname,
                "url": url, "status": "ok" if ok else "fail",
                "fetched_at": fetched_at, "md5": md5,
                "size_bytes": dest.stat().st_size,
            }
            if not ok:
                entry["fail_reason"] = why
            manifest_lines.append(entry)
            print(f"  {'OK' if ok else 'FAIL'} {dest.name}  status={status} md5={md5[:8]} {why}")
        except Exception as e:
            print(f"  FAIL {dest.name}  exception={e}")
        time.sleep(0.5)

    if manifest_lines:
        with MANIFEST.open("a") as fh:
            for line in manifest_lines:
                fh.write(json.dumps(line) + "\n")
        print(f"\nappended {len(manifest_lines)} entries to {MANIFEST.name}")


if __name__ == "__main__":
    main()
