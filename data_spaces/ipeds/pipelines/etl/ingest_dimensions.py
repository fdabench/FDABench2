#!/usr/bin/env python3
import json
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from datetime import datetime, timezone
from pathlib import Path

SOURCE_DIR = Path("/data_source/IPEDS/Database/IPEDS_3NF")
TARGET_DIR = Path("/data/DataScenarios/ipeds/output/datasets/dimensions")
MANIFEST = TARGET_DIR / "_manifest.jsonl"

TARGET_DIR.mkdir(parents=True, exist_ok=True)

dim_files = sorted(SOURCE_DIR.glob("dim_*.csv"))
print(f"Found {len(dim_files)} dimension files.")

with open(MANIFEST, "w") as mf:
    for src in dim_files:
        table = src.stem
        csv_out = TARGET_DIR / f"{table}.csv"
        parquet_out = TARGET_DIR / f"{table}.parquet"

        entry = {
            "table": table,
            "source_csv": str(src),
            "year": None,
            "written_at": datetime.now(timezone.utc).isoformat(),
            "year_stamped": False,
            "outputs": [str(csv_out), str(parquet_out)],
        }

        df = pd.read_csv(src, dtype=str, low_memory=False)

        df.to_csv(csv_out, index=False)
        table_pa = pa.Table.from_pandas(df, preserve_index=False)
        pq.write_table(table_pa, parquet_out, compression="snappy")

        entry["row_count"] = len(df)
        mf.write(json.dumps(entry) + "\n")
        print(f"OK {table}: {len(df)} rows")

print("dimensions layer done.")
