#!/usr/bin/env python3
import json
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from datetime import datetime, timezone
from pathlib import Path

SOURCE_DIR = Path("/data_source/IPEDS/Database/IPEDS_3NF")
TARGET_DIR = Path("/data/DataScenarios/ipeds/output/datasets/completions")
MANIFEST = TARGET_DIR / "_manifest.jsonl"
YEAR = 2024

NORMAL_TABLES = [
    "completions_programs",
    "completions_recipients",
    "completions_recipients_age",
]

TARGET_DIR.mkdir(parents=True, exist_ok=True)

entries = []

def ingest_completions_award():
    table = "completions_award"
    src = SOURCE_DIR / f"{table}.csv"
    csv_out = TARGET_DIR / f"{table}.csv"
    parquet_out = TARGET_DIR / f"{table}.parquet"

    entry = {
        "table": table,
        "source_csv": str(src),
        "year": YEAR,
        "written_at": datetime.now(timezone.utc).isoformat(),
        "year_stamped": True,
        "outputs": [str(csv_out), str(parquet_out)],
    }

    if not src.exists():
        entry["row_count"] = 0
        entry["note"] = "source file not found"
        entries.append(entry)
        print(f"SKIP {table}: source not found")
        return

    CHUNK = 500_000
    total_rows = 0
    first_chunk = True
    parquet_writer = None

    with open(csv_out, "w") as csv_fh:
        for chunk_df in pd.read_csv(src, dtype=str, low_memory=False, chunksize=CHUNK):
            chunk_df.insert(0, "year", YEAR)
            chunk_df["year"] = chunk_df["year"].astype(int)
            chunk_df.to_csv(csv_fh, index=False, header=first_chunk)
            chunk_table = pa.Table.from_pandas(chunk_df, preserve_index=False)
            if parquet_writer is None:
                parquet_writer = pq.ParquetWriter(
                    parquet_out, chunk_table.schema, compression="zstd"
                )
            parquet_writer.write_table(chunk_table)
            total_rows += len(chunk_df)
            first_chunk = False
            print(f"  {table}: chunk written, cumulative rows={total_rows}")

    if parquet_writer is not None:
        parquet_writer.close()

    entry["row_count"] = total_rows
    entries.append(entry)
    print(f"OK {table}: {total_rows} rows")


ingest_completions_award()

for table in NORMAL_TABLES:
    src = SOURCE_DIR / f"{table}.csv"
    csv_out = TARGET_DIR / f"{table}.csv"
    parquet_out = TARGET_DIR / f"{table}.parquet"

    entry = {
        "table": table,
        "source_csv": str(src),
        "year": YEAR,
        "written_at": datetime.now(timezone.utc).isoformat(),
        "year_stamped": True,
        "outputs": [str(csv_out), str(parquet_out)],
    }

    if not src.exists():
        entry["row_count"] = 0
        entry["note"] = "source file not found"
        entries.append(entry)
        print(f"SKIP {table}: source not found")
        continue

    df = pd.read_csv(src, dtype=str, low_memory=False)
    df.insert(0, "year", YEAR)
    df["year"] = df["year"].astype(int)

    df.to_csv(csv_out, index=False)
    table_pa = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(table_pa, parquet_out, compression="snappy")

    entry["row_count"] = len(df)
    entries.append(entry)
    print(f"OK {table}: {len(df)} rows")

with open(MANIFEST, "w") as mf:
    for entry in entries:
        mf.write(json.dumps(entry) + "\n")

print("completions layer done.")
