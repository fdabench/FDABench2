from __future__ import annotations

import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "aircraft_dimension"
SOURCE_ID = "faa_aircraft_registry"
URL = "https://registry.faa.gov/database/ReleasableAircraft.zip"
SLICE_KEY = "snapshot-2026-04"


def main() -> dict | None:
    raw = C.raw_dir(LAYER, SOURCE_ID)
    tables = C.tables_dir(LAYER, SOURCE_ID)

    if C.already_ok(LAYER, SOURCE_ID, SLICE_KEY):
        return {"kind": SOURCE_ID, "ok": 1, "fail": 0, "already_ok": 1}

    zip_dest = raw / f"{SLICE_KEY}.zip"

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        try:
            bytes_written = C.stream_to_file(client, URL, zip_dest)
        except Exception as exc:
            C.record_slice(LAYER, SOURCE_ID, SLICE_KEY, "fail", url=URL, error=str(exc))
            C.log_bootstrap(SOURCE_ID, "fail", error=str(exc))
            return {"kind": SOURCE_ID, "ok": 0, "fail": 1}

    ok_int, reason = C.integrity_check(zip_dest, "zip")
    if not ok_int:
        C.record_slice(LAYER, SOURCE_ID, SLICE_KEY, "fail", url=URL, error=reason, bytes=bytes_written)
        C.log_bootstrap(SOURCE_ID, "fail", error=reason)
        return {"kind": SOURCE_ID, "ok": 0, "fail": 1}

    extracted = {}
    snapshot_iso = datetime.now(timezone.utc).date().isoformat()
    try:
        with zipfile.ZipFile(zip_dest) as z:
            wanted = {"MASTER.txt", "ACFTREF.txt", "ENGINE.txt"}
            for name in z.namelist():
                base = Path(name).name
                if base in wanted:
                    out = tables / base.replace(".txt", ".csv")
                    out.write_bytes(z.read(name))
                    extracted[base] = {"path": str(out.relative_to(C.SCENARIO_ROOT)), "bytes": out.stat().st_size}
    except Exception as exc:
        C.record_slice(LAYER, SOURCE_ID, SLICE_KEY, "fail", url=URL, error=f"unzip: {exc}", bytes=bytes_written)
        C.log_bootstrap(SOURCE_ID, "fail", error=f"unzip: {exc}")
        return {"kind": SOURCE_ID, "ok": 0, "fail": 1}

    (tables / "snapshot.json").write_text(
        f'{{"snapshot_date": "{snapshot_iso}", "source_url": "{URL}", "files": {sorted(extracted.keys())}}}\n'.replace("'", '"')
    )

    C.record_slice(
        LAYER, SOURCE_ID, SLICE_KEY, "ok",
        url=URL, bytes=bytes_written, sha16=C.sha16_file(zip_dest),
        snapshot_date=snapshot_iso, extracted=list(extracted.keys()),
    )
    C.log_bootstrap(SOURCE_ID, "done", ok=1, fail=0, snapshot_date=snapshot_iso)
    C.set_last_extracted(SOURCE_ID)
    return {"kind": SOURCE_ID, "ok": 1, "fail": 0}


if __name__ == "__main__":
    out = main()
    print(out)
