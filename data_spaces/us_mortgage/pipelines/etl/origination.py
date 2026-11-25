from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from archive.EnvGenerationSkills.skills.datacollect.scripts.storage import save_csv, save_json, save_text

SCENARIO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SCENARIO_ROOT.parents[1]
HOME_MORTGATE_ROOT = PROJECT_ROOT.parent / "home_mortgate"
VERIFIED_DB = HOME_MORTGATE_ROOT / "Database"
VERIFIED_REPORT = HOME_MORTGATE_ROOT / "sourcebucket" / "data_quality_report.md"
VERIFIED_ER = HOME_MORTGATE_ROOT / "ER_diagram.png"
VERIFIED_SCHEMA_MAP = HOME_MORTGATE_ROOT / "reference_schema_map.pdf"

CORE_TABLES = [
    "fact_applications.csv",
    "dim_geography.csv",
    "dim_lender.csv",
    "dim_lender_yearly.csv",
    "dim_applicant_demographics.csv",
    "dim_property.csv",
    "dim_loan_features.csv",
]

CONTEXT_TABLES = [
    "ext_acs_tract.csv",
    "ext_county_unemployment.csv",
    "ext_hpi_county.csv",
    "ext_hpi_tract.csv",
    "ext_macro_yearly.csv",
    "ext_pudb_sf_ctf.csv",
    "ext_sonyma_target.csv",
]


def _load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _sync_verified_tables() -> list[dict[str, Any]]:
    datasets_dir = SCENARIO_ROOT / "output" / "datasets" / "origination" / "hmda"
    inventory: list[dict[str, Any]] = []

    for filename in CORE_TABLES + CONTEXT_TABLES:
        src = VERIFIED_DB / filename
        if not src.exists():
            continue
        dst = datasets_dir / filename
        _copy_file(src, dst)

        df = pd.read_csv(src, nrows=5, low_memory=False)
        row_count = sum(1 for _ in open(src, encoding="utf-8")) - 1
        inventory.append(
            {
                "file": filename,
                "table_name": filename.replace(".csv", ""),
                "rows": max(row_count, 0),
                "columns": len(df.columns),
                "category": "core" if filename in CORE_TABLES else "context",
            }
        )

    return inventory


def _write_sqlite(inventory: list[dict[str, Any]]) -> Path:
    sqlite_path = SCENARIO_ROOT / "output" / "sqlite" / "housing_mortgage_foundation.sqlite"
    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    if sqlite_path.exists():
        sqlite_path.unlink()

    with sqlite3.connect(sqlite_path) as conn:
        for item in inventory:
            csv_path = SCENARIO_ROOT / "output" / "datasets" / "origination" / "hmda" / item["file"]
            df = pd.read_csv(csv_path, low_memory=False)
            df.to_sql(item["table_name"], conn, if_exists="replace", index=False)

    return sqlite_path


def _write_schema_artifacts(inventory: list[dict[str, Any]]) -> None:
    schema_dir = SCENARIO_ROOT / "output" / "schema"
    schema_dir.mkdir(parents=True, exist_ok=True)

    inventory_df = pd.DataFrame(inventory)
    save_csv(inventory_df, schema_dir / "table_inventory.csv")

    join_rows = [
        {"relation_path": "fact_applications -> dim_lender", "left_key": "lender_id", "right_key": "lender_id", "strength": "strong"},
        {"relation_path": "fact_applications -> dim_geography", "left_key": "geography_id", "right_key": "geography_id", "strength": "strong"},
        {"relation_path": "fact_applications -> dim_applicant_demographics", "left_key": "demographics_id", "right_key": "demographics_id", "strength": "strong"},
        {"relation_path": "fact_applications -> dim_property", "left_key": "property_id", "right_key": "property_id", "strength": "strong"},
        {"relation_path": "fact_applications -> dim_loan_features", "left_key": "loan_feature_id", "right_key": "loan_feature_id", "strength": "strong"},
        {"relation_path": "dim_lender_yearly -> dim_lender", "left_key": "lender_id", "right_key": "lender_id", "strength": "strong"},
        {"relation_path": "dim_geography -> ext_acs_tract", "left_key": "census_tract", "right_key": "census_tract", "strength": "strong"},
        {"relation_path": "fact_applications -> ext_macro_yearly", "left_key": "activity_year", "right_key": "year", "strength": "strong"},
        {"relation_path": "dim_geography -> ext_pudb_sf_ctf", "left_key": "census_tract", "right_key": "census_tract", "strength": "moderate"},
    ]
    save_csv(pd.DataFrame(join_rows), schema_dir / "join_key_map.csv")

    if VERIFIED_ER.exists():
        _copy_file(VERIFIED_ER, schema_dir / "er_diagram.png")
    if VERIFIED_SCHEMA_MAP.exists():
        _copy_file(VERIFIED_SCHEMA_MAP, schema_dir / "reference_schema_map.pdf")
    if VERIFIED_REPORT.exists():
        _copy_file(VERIFIED_REPORT, schema_dir / "data_quality_report.md")
    external_sources = VERIFIED_DB / "external_data_sources.md"
    if external_sources.exists():
        _copy_file(external_sources, schema_dir / "external_data_sources.md")


def _write_summary(inventory: list[dict[str, Any]], sqlite_path: Path) -> None:
    summary_dir = SCENARIO_ROOT / "output" / "summary"
    summary_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# HMDA Origination Sync",
        "",
        "This scenario currently reuses the already-validated HMDA database artifacts from `home_mortgate/Database`.",
        "",
        "## Tables synced",
        "",
    ]
    for item in inventory:
        lines.append(
            f"- `{item['table_name']}`: {item['rows']:,} rows, {item['columns']} columns, category={item['category']}"
        )
    lines.extend(
        [
            "",
            f"SQLite bundle: `{sqlite_path}`",
            "",
            "## Notes",
            "",
            "- `fact_applications` remains the verified origination fact table name for now.",
            "- Modeling files explain how these verified tables map to scenario-level concepts.",
            "",
        ]
    )
    save_text("\n".join(lines), summary_dir / "origination-sync.md")


def run_sync() -> dict[str, Any]:
    if not VERIFIED_DB.exists():
        raise FileNotFoundError(f"Verified database not found: {VERIFIED_DB}")

    inventory = _sync_verified_tables()
    sqlite_path = _write_sqlite(inventory)
    _write_schema_artifacts(inventory)
    _write_summary(inventory, sqlite_path)

    meta = {
        "mode": "sync_verified_database",
        "source_database": str(VERIFIED_DB),
        "tables_synced": inventory,
        "sqlite_path": str(sqlite_path),
    }
    save_json(meta, SCENARIO_ROOT / "metadata" / "hmda_modified_lar_ny.json")
    return meta


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Materialize the verified HMDA origination foundation")
    parser.add_argument(
        "--mode",
        choices=["sync_verified_database"],
        default="sync_verified_database",
        help="Current implementation mode",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.mode != "sync_verified_database":
        raise ValueError(f"Unsupported mode: {args.mode}")
    meta = run_sync()
    print("HMDA origination foundation synced.")
    print(json.dumps({"mode": meta["mode"], "sqlite_path": meta["sqlite_path"]}, indent=2))


if __name__ == "__main__":
    main()
