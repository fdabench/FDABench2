from __future__ import annotations

import csv
import io
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "carrier_dimension"
SOURCE_ID = "bts_carrier_decode"
SLICE_KEY = "snapshot-2026-04"

LOOKUP_URLS = [
    "https://www.transtats.bts.gov/Download_Lookup.asp?Lookup=L_UNIQUE_CARRIERS",
    "https://www.transtats.bts.gov/Download_Lookup.asp?Y11x72=L_UNIQUE_CARRIERS",
    "https://www.transtats.bts.gov/Download_Lookup.asp?Y11x72=L_AIRLINE_ID",
]

HARDCODED_FALLBACK = [
    ("AA", "American Airlines Inc.", "AA", "AAL"),
    ("AS", "Alaska Airlines Inc.", "AS", "ASA"),
    ("B6", "JetBlue Airways", "B6", "JBU"),
    ("DL", "Delta Air Lines Inc.", "DL", "DAL"),
    ("F9", "Frontier Airlines Inc.", "F9", "FFT"),
    ("G4", "Allegiant Air", "G4", "AAY"),
    ("HA", "Hawaiian Airlines Inc.", "HA", "HAL"),
    ("MQ", "Envoy Air", "MQ", "ENY"),
    ("NK", "Spirit Air Lines", "NK", "NKS"),
    ("OH", "PSA Airlines Inc.", "OH", "JIA"),
    ("OO", "SkyWest Airlines Inc.", "OO", "SKW"),
    ("UA", "United Air Lines Inc.", "UA", "UAL"),
    ("WN", "Southwest Airlines Co.", "WN", "SWA"),
    ("YV", "Mesa Airlines Inc.", "YV", "ASH"),
    ("YX", "Republic Airways", "YX", "RPA"),
    ("9E", "Endeavor Air Inc.", "9E", "EDV"),
    ("VX", "Virgin America", "VX", "VRD"),
    ("EV", "ExpressJet Airlines LLC", "EV", "ASQ"),
    ("US", "US Airways Inc.", "US", "USA"),
]


def main() -> dict | None:
    raw = C.raw_dir(LAYER, SOURCE_ID)
    tables = C.tables_dir(LAYER, SOURCE_ID)

    if C.already_ok(LAYER, SOURCE_ID, SLICE_KEY):
        return {"kind": SOURCE_ID, "ok": 1, "fail": 0, "already_ok": 1}

    snapshot_iso = datetime.now(timezone.utc).date().isoformat()
    direct_csv = None

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for url in LOOKUP_URLS:
            try:
                r = C.fetch_with_retry(client, "GET", url)
            except Exception:
                continue
            if r.status_code != 200:
                continue
            body = r.content
            head = body[:8 * 1024].decode("utf-8", errors="replace")
            head_lower = head.lower()
            if any(tag in head_lower for tag in ("<html", "<!doctype", "<script", "<meta", "<head>", "<body")):
                continue
            first_line = head.split("\n", 1)[0].strip().strip('"')
            if "," in first_line and len(first_line) < 200 and ("Code" in first_line or "Description" in first_line):
                direct_csv = body
                src_url_used = url
                break

    raw_csv_path = raw / f"{SLICE_KEY}.csv"
    derived_used = False

    if direct_csv:
        raw_csv_path.write_bytes(direct_csv)
    else:
        rows = _derive_from_ontime()
        if rows:
            raw_csv_path.write_text("Code,Description\n" + "\n".join(f'"{c}","{n}"' for c, n in rows))
            derived_used = True
            src_url_used = "derived_from_bts_ontime"
        else:
            raw_csv_path.write_text("Code,Description\n" + "\n".join(f'"{c}","{n}"' for c, n, _i, _o in HARDCODED_FALLBACK))
            derived_used = True
            src_url_used = "hardcoded_fallback"

    rows = _parse_decode_csv(raw_csv_path)
    dim_path = tables / "dim_carrier.csv"
    with dim_path.open("w") as fh:
        fh.write("unique_carrier,carrier_name,iata_carrier_code,icao_carrier_code,decode_snapshot_date\n")
        iata_icao = {c: (i, o) for c, _n, i, o in HARDCODED_FALLBACK}
        for code, name in rows:
            i, o = iata_icao.get(code, ("", ""))
            esc = name.replace('"', '""')
            fh.write(f'{code},"{esc}",{i},{o},{snapshot_iso}\n')

    C.record_slice(
        LAYER, SOURCE_ID, SLICE_KEY, "ok",
        url=src_url_used, bytes=raw_csv_path.stat().st_size,
        sha16=C.sha16_file(raw_csv_path),
        snapshot_date=snapshot_iso, rows=len(rows), derived=derived_used,
    )
    C.log_bootstrap(SOURCE_ID, "done", ok=1, fail=0, rows=len(rows), derived=derived_used)
    C.set_last_extracted(SOURCE_ID)
    return {"kind": SOURCE_ID, "ok": 1, "fail": 0, "rows": len(rows)}


def _parse_decode_csv(path: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    try:
        with path.open("r", newline="", encoding="utf-8", errors="replace") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            for r in reader:
                if not r or len(r) < 2:
                    continue
                code = r[0].strip().strip('"')
                name = r[1].strip().strip('"')
                if code:
                    rows.append((code, name))
    except Exception:
        pass
    return rows


def _derive_from_ontime() -> list[tuple[str, str]]:
    ontime_dir = C.SCENARIO_ROOT / "output" / "datasets" / "flight_event" / "tables" / "bts_ontime"
    if not ontime_dir.exists():
        return []
    pairs: dict[str, str] = {}
    csv_files = sorted(ontime_dir.rglob("*.csv"))[:6]
    for cf in csv_files:
        try:
            with cf.open("r", newline="", encoding="utf-8", errors="replace") as fh:
                reader = csv.DictReader(fh)
                for i, row in enumerate(reader):
                    if i > 50000:
                        break
                    code = (row.get("OP_UNIQUE_CARRIER") or row.get("Op_Unique_Carrier") or row.get("OP_CARRIER") or "").strip()
                    name = ""
                    if code:
                        pairs.setdefault(code, name)
        except Exception:
            continue
    if not pairs:
        return []
    iata_icao_name = {c: n for c, n, _i, _o in HARDCODED_FALLBACK}
    return [(c, iata_icao_name.get(c, c)) for c in sorted(pairs.keys())]


if __name__ == "__main__":
    out = main()
    print(out)
