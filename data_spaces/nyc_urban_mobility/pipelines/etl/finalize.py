from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

SCENARIO_ROOT = Path(__file__).resolve().parent.parent
SOURCES_YAML = SCENARIO_ROOT / "sources.yaml"
SCENARIO_YAML = SCENARIO_ROOT / "scenario.yaml"
DATASETS_ROOT = SCENARIO_ROOT / "output" / "datasets"

SOURCE_LAYERS = {
    "tlc_yellow_trips": "trip_event",
    "tlc_green_trips": "trip_event",
    "tlc_fhv_trips": "trip_event",
    "tlc_fhvhv_trips": "trip_event",
    "tlc_zones": "geography_zone",
    "tlc_base_licenses": "vehicle_license",
    "noaa_lcd_weather": "weather",
    "mta_subway_ridership": "transit_baseline",
    "nyc_311_requests": "civic_event",
    "tlc_trip_records_docs": "regulation",
    "tlc_commission_actions": "regulation",
}


def _load_manifest(layer: str) -> list[dict]:
    p = DATASETS_ROOT / layer / "_manifest.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def stamp_last_extracted() -> None:
    text = SOURCES_YAML.read_text()
    data = yaml.safe_load(text)
    now = datetime.now(timezone.utc).isoformat()
    changed = 0
    for s in data.get("sources", []):
        sid = s.get("id")
        layer = SOURCE_LAYERS.get(sid)
        if not layer:
            continue
        rows = _load_manifest(layer)
        ok_count = sum(1 for r in rows if r.get("source_id") == sid and r.get("status") == "ok")
        fail_count = sum(1 for r in rows if r.get("source_id") == sid and r.get("status") == "fail")
        if ok_count > 0:
            s.setdefault("time_scope", {})
            s["time_scope"]["last_extracted"] = now
            if fail_count == 0:
                s["implementation_status"] = "implemented"
            else:
                s["implementation_status"] = "partial"
            changed += 1
    SOURCES_YAML.write_text(yaml.dump(data, sort_keys=False, default_flow_style=False, width=100))
    print(f"  [finalize] stamped {changed} sources with last_extracted={now}")

    sdata = yaml.safe_load(SCENARIO_YAML.read_text())
    if sdata.get("time_scope"):
        sdata["time_scope"]["last_extracted"] = now
        SCENARIO_YAML.write_text(yaml.dump(sdata, sort_keys=False, default_flow_style=False, width=100))
        print(f"  [finalize] scenario.yaml time_scope.last_extracted = {now}")


def main() -> int:
    stamp_last_extracted()
    return 0


if __name__ == "__main__":
    sys.exit(main())
