from __future__ import annotations

import csv
import sys
import zipfile
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    fetch_with_retry,
    log_bootstrap,
    log_decision,
    record_slice,
    stream_download,
)

LAYER = "geography_zone"
SOURCE_ID = "tlc_zones"
TLC_MISC = "https://d37ci6vzurychx.cloudfront.net/misc"


def fetch_raw() -> tuple[Path, Path]:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / "zones"
    raw_dir.mkdir(parents=True, exist_ok=True)
    csv_dest = raw_dir / "taxi_zone_lookup.csv"
    zip_dest = raw_dir / "taxi_zones.zip"
    with httpx.Client(headers={"User-Agent": "datacollect/nyc_urban_mobility"}) as client:
        for url, dest in [
            (f"{TLC_MISC}/taxi_zone_lookup.csv", csv_dest),
            (f"{TLC_MISC}/taxi_zones.zip", zip_dest),
        ]:
            try:
                bytes_, sha16 = stream_download(client, url, dest)
                record_slice(LAYER, SOURCE_ID, dest.name, "ok",
                             url=url, bytes=bytes_, sha16=sha16)
                print(f"  [{SOURCE_ID}] ok {dest.name} bytes={bytes_/1e6:.2f}MB", flush=True)
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, dest.name, "fail", url=url, error=str(exc))
                log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{dest.name}: {exc}")
                raise
    return csv_dest, zip_dest


def derive_dim_taxi_zone(csv_path: Path, zip_path: Path) -> None:
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "zones"
    tables_dir.mkdir(parents=True, exist_ok=True)
    out_zone = tables_dir / "dim_taxi_zone.csv"
    out_boro = tables_dir / "dim_borough.csv"

    with csv_path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        lookup_rows = list(reader)

    centroids: dict[str, tuple[float, float, str]] = {}
    try:
        import shapefile
        from pyproj import Transformer

        with zipfile.ZipFile(zip_path) as zf:
            extract_dir = zip_path.parent / "shp_extract"
            extract_dir.mkdir(exist_ok=True)
            zf.extractall(extract_dir)
        shp_files = list(extract_dir.rglob("*.shp"))
        if not shp_files:
            raise FileNotFoundError(f"no .shp in {extract_dir}")
        shp = shp_files[0]
        sf = shapefile.Reader(str(shp))
        fields = [f[0] for f in sf.fields[1:]]
        loc_idx = fields.index("LocationID") if "LocationID" in fields else None
        transformer = Transformer.from_crs("EPSG:2263", "EPSG:4326", always_xy=True)

        for shape_rec in sf.shapeRecords():
            rec = shape_rec.record
            shp_geom = shape_rec.shape
            loc_id = str(rec[loc_idx]) if loc_idx is not None else None
            if not loc_id or not shp_geom.points:
                continue
            xs = [p[0] for p in shp_geom.points]
            ys = [p[1] for p in shp_geom.points]
            cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
            lon, lat = transformer.transform(cx, cy)
            parts = list(shp_geom.parts) + [len(shp_geom.points)]
            ring_strs = []
            for i in range(len(parts) - 1):
                ring = shp_geom.points[parts[i]:parts[i + 1]]
                if len(ring) < 4:
                    continue
                pts = []
                for x, y in ring:
                    plon, plat = transformer.transform(x, y)
                    pts.append(f"{plon:.6f} {plat:.6f}")
                ring_strs.append("(" + ", ".join(pts) + ")")
            wkt = "MULTIPOLYGON((" + ", ".join(ring_strs) + "))" if ring_strs else ""
            centroids[loc_id] = (lat, lon, wkt)
    except Exception as exc:
        log_decision("bootstrap", SOURCE_ID, "centroid_skip",
                     f"shapefile reproject failed ({type(exc).__name__}: {exc}); centroids left null")
        centroids = {}

    with out_zone.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["locationid", "zone", "borough", "service_zone",
                    "centroid_lat", "centroid_lon", "zone_geom_wkt"])
        for r in lookup_rows:
            loc = (r.get("LocationID") or "").strip()
            cent = centroids.get(loc, ("", "", ""))
            w.writerow([
                loc,
                r.get("Zone", ""),
                r.get("Borough", ""),
                r.get("service_zone", ""),
                cent[0],
                cent[1],
                cent[2],
            ])

    boro_codes = {
        "Manhattan": "1",
        "Bronx": "2",
        "Brooklyn": "3",
        "Queens": "4",
        "Staten Island": "5",
        "EWR": "EWR",
        "Unknown": "U",
        "N/A": "U",
    }
    seen = set()
    with out_boro.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["borough_name", "boro_code"])
        for r in lookup_rows:
            b = (r.get("Borough") or "").strip()
            if b and b not in seen:
                seen.add(b)
                w.writerow([b, boro_codes.get(b, "")])

    print(f"  [{SOURCE_ID}] derived dim_taxi_zone.csv ({len(lookup_rows)} zones, "
          f"centroids={len(centroids)})", flush=True)


def main(argv: list[str] | None = None) -> int:
    csv_path, zip_path = fetch_raw()
    derive_dim_taxi_zone(csv_path, zip_path)
    log_bootstrap(SOURCE_ID, "completed_run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
