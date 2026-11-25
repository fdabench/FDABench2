from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "segment_traffic"
SOURCE_ID = "bts_t100_segment"
YEARS = [2023, 2024, 2025]
ARCGIS_URL = "https://services2.arcgis.com/ZOyb2t4B0UYuYNYH/ArcGIS/rest/services/T_100_Segment_All_Carriers/FeatureServer/0/query"
ARCGIS_FALLBACK_URLS = [
    "https://services2.arcgis.com/ZOyb2t4B0UYuYNYH/ArcGIS/rest/services/T_100_Domestic_Segment_Data/FeatureServer/0/query",
    "https://services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/T_100_Segment/FeatureServer/0/query",
]
PAGE_SIZE = 2000


def main() -> dict | None:
    raw = C.raw_dir(LAYER, SOURCE_ID)
    tables = C.tables_dir(LAYER, SOURCE_ID)

    ok = 0
    fail = 0
    skipped_already = 0

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        working_url = None
        for cand in [ARCGIS_URL] + ARCGIS_FALLBACK_URLS:
            try:
                r = client.get(cand, params={"where": "YEAR=2024", "outFields": "*",
                                             "f": "json", "resultRecordCount": "1"}, timeout=60)
                if r.status_code == 200 and "features" in r.text[:2000]:
                    working_url = cand
                    break
            except Exception:
                continue

        if not working_url:
            C.log_decision("bootstrap", SOURCE_ID, "skip", "no_arcgis_endpoint_responded")
            for y in YEARS:
                C.record_slice(LAYER, SOURCE_ID, str(y), "fail", error="no_arcgis_endpoint")
            marker = tables / "fact_t100_segment_stub.csv"
            marker.write_text(
                "unique_carrier,origin,dest,aircraft_type,year,month,note\n"
                "_STUB_,_,_,_,_,_,t100_segment_arcgis_blocked_at_bootstrap_2026-04\n"
            )
            C.log_bootstrap(SOURCE_ID, "fail", error="arcgis_unreachable")
            return {"kind": SOURCE_ID, "ok": 0, "fail": len(YEARS)}

        for year in YEARS:
            slice_key = str(year)
            if C.already_ok(LAYER, SOURCE_ID, slice_key):
                skipped_already += 1
                continue

            year_dir = raw / f"year={year}"
            year_dir.mkdir(parents=True, exist_ok=True)
            all_features: list[dict] = []
            offset = 0
            try:
                while True:
                    r = client.get(working_url, params={
                        "where": f"YEAR={year}",
                        "outFields": "*",
                        "f": "json",
                        "resultOffset": str(offset),
                        "resultRecordCount": str(PAGE_SIZE),
                        "orderByFields": "OBJECTID",
                    }, timeout=120)
                    r.raise_for_status()
                    data = r.json()
                    feats = data.get("features", []) or []
                    if not feats:
                        break
                    all_features.extend(feats)
                    if len(feats) < PAGE_SIZE:
                        break
                    offset += PAGE_SIZE
                    if offset > 200_000:
                        break
            except Exception as exc:
                C.record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                               url=working_url, error=str(exc), year=year)
                C.log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{year}: {exc}")
                fail += 1
                continue

            json_dest = year_dir / f"{year}.json"
            json_dest.write_text(json.dumps({"features": all_features}, separators=(",", ":")))
            ok_int, reason = C.integrity_check(json_dest, "json")
            if not ok_int:
                C.record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                               url=working_url, error=reason, year=year, features=len(all_features))
                fail += 1
                continue

            attr_keys = sorted({k for f in all_features for k in (f.get("attributes") or {})})
            csv_dest = tables / f"year={year}" / f"{year}.csv"
            csv_dest.parent.mkdir(parents=True, exist_ok=True)
            with csv_dest.open("w") as fh:
                fh.write(",".join(attr_keys) + "\n")
                for f in all_features:
                    attrs = f.get("attributes") or {}
                    fh.write(",".join(_csv_safe(attrs.get(k, "")) for k in attr_keys) + "\n")

            C.record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                           url=working_url, bytes=json_dest.stat().st_size,
                           sha16=C.sha16_file(json_dest), year=year, features=len(all_features))
            ok += 1

    summary = {"kind": SOURCE_ID, "ok": ok, "fail": fail, "already_ok": skipped_already}
    C.log_bootstrap(SOURCE_ID, "done", **summary)
    if ok > 0:
        C.set_last_extracted(SOURCE_ID)
    elif fail >= len(YEARS):
        C.mark_source_status(SOURCE_ID, "skipped",
            "BTS TranStats T-100 has no curl-friendly bulk endpoint; ArcGIS REST mirrors all returned 4xx/5xx")
    return summary


def _csv_safe(v) -> str:
    if v is None:
        return ""
    s = str(v)
    if any(c in s for c in (",", '"', "\n")):
        return '"' + s.replace('"', '""') + '"'
    return s


if __name__ == "__main__":
    out = main()
    print(out)
