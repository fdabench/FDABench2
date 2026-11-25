from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd

from ._common import (
    DATASETS_ROOT, ManifestEntry, append_bootstrap_log,
    append_manifest, http_get, logger, md5, now_iso, sha16,
    write_bytes,
)

SOURCE_ID = "cfpb_complaints"
LAYER = "complaint_event"
BULK_URL = "https://files.consumerfinance.gov/ccdb/complaints.csv.zip"

START_YEAR = 2018
END_YEAR = 2026


def run() -> int:
    raw_dir = DATASETS_ROOT / LAYER / "cfpb_complaints" / "raw"
    tables_dir = DATASETS_ROOT / LAYER / "cfpb_complaints" / "tables"
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    as_of = datetime.utcnow().strftime("%Y%m%d")
    zip_path = raw_dir / f"complaints_{as_of}.csv.zip"

    logger.info("[%s] downloading bulk CSV (~600 MB)...", SOURCE_ID)
    r = http_get(BULK_URL, timeout=600.0, max_retries=3)
    if r.error or r.status != 200:
        append_bootstrap_log(SOURCE_ID, "fail", reason=r.error or f"http_{r.status}")
        logger.error("[%s] bulk fetch failed: %s", SOURCE_ID, r.error)
        return 1

    write_bytes(zip_path, r.content)
    logger.info("[%s] downloaded %.1f MB", SOURCE_ID, len(r.content) / 1e6)

    logger.info("[%s] partitioning by year...", SOURCE_ID)
    with zipfile.ZipFile(zip_path) as zf:
        csv_name = zf.namelist()[0]
        with zf.open(csv_name) as f:
            df = pd.read_csv(
                f,
                dtype=str,
                keep_default_na=False,
                na_filter=False,
                low_memory=False,
            )

    if "Date received" not in df.columns:
        logger.error("[%s] unexpected schema; columns=%s", SOURCE_ID, list(df.columns)[:5])
        append_bootstrap_log(SOURCE_ID, "fail", reason="unexpected_schema")
        return 1

    df["__year"] = df["Date received"].str.slice(0, 4)
    total_rows = 0
    written_years: list[str] = []
    for year, part in df.groupby("__year"):
        if not year or not year.isdigit():
            continue
        y = int(year)
        if y < START_YEAR or y > END_YEAR:
            continue
        out_dir = tables_dir / f"year={year}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "part-0.parquet"
        part = part.drop(columns=["__year"])
        part.to_parquet(out_path, compression="zstd", index=False)
        rows = len(part)
        total_rows += rows
        written_years.append(year)
        logger.info("[%s]   year=%s rows=%d", SOURCE_ID, year, rows)

        append_manifest(
            ManifestEntry(
                source_id=SOURCE_ID,
                slice_key=f"year={year}",
                status="ok",
                retrieved_at=now_iso(),
                url=BULK_URL,
                bytes=out_path.stat().st_size,
                sha16=sha16(out_path.read_bytes()),
                extra={"row_count": rows},
            ),
            LAYER,
        )

    append_bootstrap_log(
        SOURCE_ID, "ok",
        total_rows=total_rows,
        years_written=written_years,
        zip_bytes=len(r.content),
        zip_md5=md5(r.content),
    )
    logger.info("[%s] done — %d rows across %d years", SOURCE_ID, total_rows, len(written_years))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
