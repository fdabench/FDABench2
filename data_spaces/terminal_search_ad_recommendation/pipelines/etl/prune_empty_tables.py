#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCENARIO_ID = "terminal_search_ad_recommendation"


def scenario_root() -> Path:
    return Path(__file__).resolve().parents[1]


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def table_names(conn: sqlite3.Connection) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]


def row_count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {quote(table)}").fetchone()[0])


def ddl_for_table(conn: sqlite3.Connection, table: str, kept_tables: set[str]) -> str:
    cols = conn.execute(f"PRAGMA table_info({quote(table)})").fetchall()
    fks = conn.execute(f"PRAGMA foreign_key_list({quote(table)})").fetchall()
    pk_cols = [row[1] for row in sorted(cols, key=lambda r: r[5]) if row[5]]
    single_pk = len(pk_cols) == 1
    lines = []
    for _cid, name, col_type, notnull, default, pk in cols:
        line = f"    {quote(name)} {col_type or 'TEXT'}"
        if single_pk and pk:
            line += " PRIMARY KEY"
        if notnull:
            line += " NOT NULL"
        if default is not None:
            line += f" DEFAULT {default}"
        lines.append(line)
    if len(pk_cols) > 1:
        lines.append("    PRIMARY KEY (" + ", ".join(quote(c) for c in pk_cols) + ")")
    for fk in fks:
        ref_table = fk[2]
        if ref_table not in kept_tables:
            continue
        lines.append(
            f"    FOREIGN KEY ({quote(fk[3])}) REFERENCES {quote(ref_table)}({quote(fk[4])})"
        )
    return f"CREATE TABLE {quote(table)} (\n" + ",\n".join(lines) + "\n);"


def build_inventory(stats: list[dict[str, Any]]) -> str:
    out = [
        f"# Table Inventory - {SCENARIO_ID}",
        "",
        f"_{len(stats)} populated tables / {sum(row['columns'] for row in stats)} columns / {sum(row['rows'] for row in stats):,} rows_",
        "",
        "Schema-only empty tables were removed from the delivered SQLite and schema artifacts on 2026-05-22.",
        "",
    ]
    groups = [
        ("Fact tables", [row for row in stats if row["table"].startswith("fact_")]),
        ("Dimension tables", [row for row in stats if row["table"].startswith("dim_")]),
        ("Bridge tables", [row for row in stats if row["table"].startswith("bridge_")]),
        ("Other tables", [row for row in stats if not row["table"].startswith(("fact_", "dim_", "bridge_"))]),
    ]
    for title, rows in groups:
        if not rows:
            continue
        out.extend(["## " + title, "", "| Table | Rows | Columns |", "|---|---:|---:|"])
        for row in rows:
            out.append(f"| `{row['table']}` | {row['rows']:,} | {row['columns']} |")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def build_er(conn: sqlite3.Connection, kept_tables: list[str]) -> str:
    kept = set(kept_tables)
    lines = ["erDiagram"]
    for table in kept_tables:
        lines.append(f"  {table} {{")
        cols = conn.execute(f"PRAGMA table_info({quote(table)})").fetchall()
        for _cid, name, col_type, _notnull, _default, pk in cols:
            tag = " PK" if pk else ""
            safe_name = name.replace(" ", "_")
            lines.append(f"    {col_type or 'TEXT'} {safe_name}{tag}")
        lines.append("  }")
    for table in kept_tables:
        for fk in conn.execute(f"PRAGMA foreign_key_list({quote(table)})").fetchall():
            ref_table = fk[2]
            if ref_table in kept:
                lines.append(f"  {ref_table} ||--o{{ {table} : \"{fk[3]}\"")
    return "\n".join(lines) + "\n"


def checkpoint_wal(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()


def main() -> None:
    root = scenario_root()
    db_path = root / "output" / "sqlite" / f"{SCENARIO_ID}.sqlite"
    tmp_path = db_path.with_suffix(".sqlite.tmp")
    schema_dir = root / "output" / "schema"
    summary_dir = root / "output" / "summary"
    schema_dir.mkdir(parents=True, exist_ok=True)
    summary_dir.mkdir(parents=True, exist_ok=True)

    checkpoint_wal(db_path)
    if tmp_path.exists():
        tmp_path.unlink()

    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    all_tables = table_names(src)
    counts = {table: row_count(src, table) for table in all_tables}
    original_columns = sum(
        len(src.execute(f"PRAGMA table_info({quote(table)})").fetchall())
        for table in all_tables
    )
    kept_tables = [table for table in all_tables if counts[table] > 0]
    removed_tables = [table for table in all_tables if counts[table] == 0]
    kept_set = set(kept_tables)
    ddl_map = {table: ddl_for_table(src, table, kept_set) for table in kept_tables}

    dst = sqlite3.connect(str(tmp_path))
    try:
        dst.execute("PRAGMA foreign_keys = OFF")
        for table in kept_tables:
            dst.execute(ddl_map[table])
        dst.execute("ATTACH DATABASE ? AS old", (str(db_path),))
        for table in kept_tables:
            dst.execute(f"INSERT INTO {quote(table)} SELECT * FROM old.{quote(table)}")
        dst.commit()
        dst.execute("DETACH DATABASE old")
        dst.execute("PRAGMA foreign_keys = ON")
        fk_failures = dst.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        dst.close()
        src.close()

    os.replace(tmp_path, db_path)
    for sidecar in [db_path.with_suffix(db_path.suffix + "-wal"), db_path.with_suffix(db_path.suffix + "-shm")]:
        if sidecar.exists():
            sidecar.unlink()

    conn = sqlite3.connect(str(db_path))
    try:
        stats = []
        for table in table_names(conn):
            stats.append(
                {
                    "table": table,
                    "rows": row_count(conn, table),
                    "columns": len(conn.execute(f"PRAGMA table_info({quote(table)})").fetchall()),
                }
            )
        schema_sql = [
            f"-- {SCENARIO_ID} populated-delivery schema",
            "-- generated by scripts/prune_empty_tables.py; schema-only empty tables removed",
            "PRAGMA foreign_keys = ON;",
            "",
        ]
        for table in table_names(conn):
            create_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()[0]
            schema_sql.extend([create_sql + ";", ""])
        (schema_dir / "schema.sql").write_text("\n".join(schema_sql), encoding="utf-8")
        (schema_dir / "table_inventory.md").write_text(build_inventory(stats), encoding="utf-8")
        (schema_dir / "er_diagram.mmd").write_text(build_er(conn, table_names(conn)), encoding="utf-8")
    finally:
        conn.close()

    report = {
        "scenario_id": SCENARIO_ID,
        "cleaned_at": datetime.now(timezone.utc).isoformat(),
        "action": "removed_schema_only_empty_tables_from_delivery_sqlite",
        "before": {
            "tables": len(all_tables),
            "columns": original_columns,
            "empty_tables": len(removed_tables),
            "non_empty_tables": len(kept_tables),
        },
        "after": {
            "tables": len(stats),
            "columns": sum(row["columns"] for row in stats),
            "rows": sum(row["rows"] for row in stats),
            "empty_tables": 0,
        },
        "removed_tables": removed_tables,
        "kept_tables": stats,
        "foreign_key_check_failures": [tuple(row) for row in fk_failures],
    }
    (summary_dir / "empty_table_cleanup_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8"
    )
    md = [
        f"# Empty Table Cleanup - {SCENARIO_ID}",
        "",
        f"- cleaned_at: `{report['cleaned_at']}`",
        f"- removed empty tables: {len(removed_tables)}",
        f"- delivered tables now: {report['after']['tables']}",
        f"- delivered columns now: {report['after']['columns']}",
        f"- delivered rows now: {report['after']['rows']:,}",
        f"- foreign_key_check_failures: {len(fk_failures)}",
        "",
        "## Removed Tables",
        "",
    ]
    md.extend(f"- `{table}`" for table in removed_tables)
    md.extend(["", "## Kept Tables", ""])
    md.extend(f"- `{row['table']}`: {row['rows']:,} rows, {row['columns']} columns" for row in stats)
    (summary_dir / "empty_table_cleanup_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ["scenario_id", "action", "after", "removed_tables", "foreign_key_check_failures"]}, indent=2))


if __name__ == "__main__":
    main()
