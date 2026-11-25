from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import SCENARIO_ROOT, tables_dir

DOC_SOURCES = {
    "eia_form_instructions": "regulation",
    "epa_camd_qa_docs": "regulation",
    "policy_actions": "regulation",
    "grid_events": "events",
}


def main() -> None:
    rows = []
    for sid, layer in DOC_SOURCES.items():
        manifest = SCENARIO_ROOT / "output" / "datasets" / layer / "_manifest.jsonl"
        if not manifest.exists():
            continue
        for line in manifest.read_text().splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("source_id") != sid or r.get("status") != "ok":
                continue
            slug = r.get("slice_key", "")
            url = r.get("url", "")
            zip_member = r.get("zip_member", "")
            if zip_member and not url:
                url = f"(extracted from EIA-860 ZIP: {zip_member})"
            rows.append({
                "document_pk": hashlib.sha1(f"{sid}|{slug}|{url}".encode()).hexdigest()[:12],
                "source_id": sid,
                "layer": layer,
                "slug": slug,
                "kind": r.get("kind", ""),
                "url": url,
                "bytes": r.get("bytes", 0),
                "sha16": r.get("sha16", ""),
                "retrieved_at": r.get("retrieved_at", ""),
            })

    df = pd.DataFrame(rows).drop_duplicates(subset=["document_pk"])
    out_root = tables_dir("regulation", "_dim_document")
    out_root.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_root / "dim_document.csv", index=False)
    df.to_parquet(out_root / "dim_document.parquet", compression="zstd", index=False)

    db = SCENARIO_ROOT / "output" / "sqlite" / "us_power_sector.sqlite"
    if db.exists():
        conn = sqlite3.connect(db)
        df_str = df.copy()
        for col in df_str.columns:
            if df_str[col].dtype == object:
                df_str[col] = df_str[col].astype(str)
        df_str.to_sql("dim_document", conn, if_exists="replace", index=False)
        conn.commit()
        conn.close()

    print(f"dim_document rebuilt: {len(df)} rows")
    print(df.groupby('source_id').size().to_string())


if __name__ == "__main__":
    main()
