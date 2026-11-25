from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

from _collect import SCENARIO_ROOT, log_bootstrap, log_decision

ZONES_TABLE = SCENARIO_ROOT / "output" / "datasets" / "geography_zone" / "tables" / "zones" / "dim_taxi_zone.csv"
WEATHER_TABLE = SCENARIO_ROOT / "output" / "datasets" / "weather" / "tables" / "lcd" / "dim_weather_station.csv"
MTA_RAW_DIR = SCENARIO_ROOT / "output" / "datasets" / "transit_baseline" / "raw" / "mta_subway"
DERIVED_DIR = SCENARIO_ROOT / "output" / "datasets" / "_derived"


def write_dim_service_class() -> Path:
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    dest = DERIVED_DIR / "dim_service_class.csv"
    rows = [
        ("yellow", "Yellow Medallion Taxi", "false"),
        ("green", "Green Boro Taxi", "false"),
        ("fhv", "For-Hire Vehicle", "false"),
        ("fhvhv", "High-Volume For-Hire Vehicle", "true"),
    ]
    with dest.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["service_class_code", "service_class_name", "is_high_volume"])
        w.writerows(rows)
    return dest


def write_dim_hvfhs_operator() -> Path:
    dest = DERIVED_DIR / "dim_hvfhs_operator.csv"
    rows = [
        ("HV0002", "Juno", "discontinued"),
        ("HV0003", "Uber", "active"),
        ("HV0004", "Via", "active"),
        ("HV0005", "Lyft", "active"),
    ]
    with dest.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["hvfhs_license_num", "operator_name", "operator_status"])
        w.writerows(rows)
    return dest


def haversine_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 3958.8
    p1 = math.radians(lat1); p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1); dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def write_bridge_zone_station() -> Path | None:
    if not ZONES_TABLE.exists() or not WEATHER_TABLE.exists():
        log_decision("bootstrap", None, "bridge_skip",
                     "bridge_zone_station: zones or weather dim not yet materialized")
        return None
    stations: list[tuple[str, float, float]] = []
    with WEATHER_TABLE.open() as fh:
        for r in csv.DictReader(fh):
            try:
                stations.append((r["station_id"], float(r["latitude"]), float(r["longitude"])))
            except (ValueError, KeyError):
                continue
    if not stations:
        return None

    dest = DERIVED_DIR / "bridge_zone_station.csv"
    matched = 0
    skipped = 0
    with ZONES_TABLE.open() as fh, dest.open("w", newline="") as out:
        reader = csv.DictReader(fh)
        w = csv.writer(out)
        w.writerow(["locationid", "station_id", "distance_mi"])
        for r in reader:
            try:
                lat = float(r["centroid_lat"]); lon = float(r["centroid_lon"])
            except (ValueError, KeyError):
                skipped += 1
                continue
            best = min(stations, key=lambda s: haversine_mi(lat, lon, s[1], s[2]))
            d = haversine_mi(lat, lon, best[1], best[2])
            w.writerow([r["locationid"], best[0], f"{d:.3f}"])
            matched += 1
    print(f"  [bridge_zone_station] matched={matched} skipped_no_centroid={skipped}", flush=True)
    return dest


def write_bridge_mta_station_taxi_zone() -> Path | None:
    if not ZONES_TABLE.exists():
        return None
    raw_files = sorted(MTA_RAW_DIR.glob("*.csv"))
    if not raw_files:
        log_decision("bootstrap", None, "bridge_skip",
                     "bridge_mta_station_taxi_zone: no MTA raw files yet")
        return None

    stations: dict[str, tuple[str, float, float]] = {}
    with raw_files[0].open() as fh:
        reader = csv.DictReader(fh)
        for r in reader:
            sid = r.get("station_complex_id", "").strip()
            if not sid or sid in stations:
                continue
            lat_s = r.get("latitude", "").strip()
            lon_s = r.get("longitude", "").strip()
            if not lat_s or not lon_s:
                continue
            try:
                stations[sid] = (r.get("station_complex", "") or r.get("station_name", ""),
                                 float(lat_s), float(lon_s))
            except ValueError:
                continue

    zones: list[tuple[str, float, float]] = []
    with ZONES_TABLE.open() as fh:
        for r in csv.DictReader(fh):
            try:
                zones.append((r["locationid"], float(r["centroid_lat"]), float(r["centroid_lon"])))
            except (ValueError, KeyError):
                continue
    if not zones:
        return None

    dest_dim = DERIVED_DIR / "dim_mta_station.csv"
    with dest_dim.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["station_complex_id", "station_complex_name", "latitude", "longitude"])
        for sid, (name, lat, lon) in sorted(stations.items()):
            w.writerow([sid, name, lat, lon])

    dest = DERIVED_DIR / "bridge_mta_station_taxi_zone.csv"
    matched = 0
    with dest.open("w", newline="") as out:
        w = csv.writer(out)
        w.writerow(["station_complex_id", "locationid", "distance_mi"])
        for sid, (_name, lat, lon) in stations.items():
            best = min(zones, key=lambda z: haversine_mi(lat, lon, z[1], z[2]))
            d = haversine_mi(lat, lon, best[1], best[2])
            w.writerow([sid, best[0], f"{d:.3f}"])
            matched += 1
    print(f"  [bridge_mta_station_taxi_zone] stations={len(stations)} matched={matched}", flush=True)
    return dest


def main(argv: list[str] | None = None) -> int:
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    write_dim_service_class()
    write_dim_hvfhs_operator()
    write_bridge_zone_station()
    write_bridge_mta_station_taxi_zone()
    log_bootstrap("derive_dims", "completed_run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
