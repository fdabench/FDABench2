#!/usr/bin/env python3
import json
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from datetime import datetime, timezone
from pathlib import Path

SOURCE_DIR = Path("/data_source/IPEDS/Database/IPEDS_3NF")
TARGET_DIR = Path("/data/DataScenarios/ipeds/output/datasets/outcomes")
MANIFEST = TARGET_DIR / "_manifest.jsonl"
YEAR = 2024

TABLES = [
    "graduation_rate",
    "graduation_rate_200",
    "graduation_rate_pell",
    "graduation_rate_lt2",
    "outcome_measures",
]

TARGET_DIR.mkdir(parents=True, exist_ok=True)

with open(MANIFEST, "w") as mf:
    for table in TABLES:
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
            mf.write(json.dumps(entry) + "\n")
            print(f"SKIP {table}: source not found")
            continue

        file_size = src.stat().st_size
        if file_size <= 1:
            csv_out.write_text("")
            entry["row_count"] = 0
            entry["note"] = "empty source file"
            entry["outputs"] = [str(csv_out)]
            mf.write(json.dumps(entry) + "\n")
            print(f"EMPTY {table}: 0 rows (file size={file_size})")
            continue

        df = pd.read_csv(src, dtype=str, low_memory=False)
        df.insert(0, "year", YEAR)
        df["year"] = df["year"].astype(int)

        df.to_csv(csv_out, index=False)
        table_pa = pa.Table.from_pandas(df, preserve_index=False)
        pq.write_table(table_pa, parquet_out, compression="snappy")

        entry["row_count"] = len(df)
        mf.write(json.dumps(entry) + "\n")
        print(f"OK {table}: {len(df)} rows")

print("outcomes layer done.")
