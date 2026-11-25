
from __future__ import annotations

import sqlite3
import textwrap
from pathlib import Path

import yaml

from _common import SCENARIO_DIR, SCHEMA_DIR, SQLITE_DIR, DB_PATH, ensure_dir


DEFAULT_TYPE = "TEXT"
TYPE_OVERRIDES: dict[str, str] = {
    "*_id": "TEXT",
    "*_ip": "TEXT",
    "rating_avg": "REAL",
    "price": "REAL",
    "size_bytes": "INTEGER",
    "esci_label": "TEXT",
    "hour": "INTEGER",
    "banner_pos": "INTEGER",
    "click": "INTEGER",
    "conversion": "INTEGER",
    "rating": "REAL",
    "is_atomic": "INTEGER",
}


def resolve_type(col: str) -> str:
    if col in TYPE_OVERRIDES:
        return TYPE_OVERRIDES[col]
    for pattern, t in TYPE_OVERRIDES.items():
        if pattern.startswith("*"):
            suffix = pattern[1:]
            if col.endswith(suffix):
                return t
    return DEFAULT_TYPE


def quote(name: str) -> str:
    return f'"{name}"'


def build_ddl(table: dict) -> str:
    name = table["name"]
    pk = table.get("primary_key") or []
    cols_min = table.get("columns_minimum") or []
    fks = table.get("foreign_keys") or []

    cols: list[str] = []
    seen: set[str] = set()
    for c in pk + cols_min + [fk["column"] for fk in fks]:
        if c not in seen:
            cols.append(c)
            seen.add(c)
    if not cols:
        cols = ["row_id"]

    lines = []
    for c in cols:
        t = resolve_type(c)
        lines.append(f"    {quote(c)} {t}")

    if len(pk) == 1:
        idx = cols.index(pk[0])
        lines[idx] = lines[idx] + " PRIMARY KEY"
    elif len(pk) > 1:
        lines.append("    PRIMARY KEY (" + ", ".join(quote(c) for c in pk) + ")")

    for fk in fks:
        ref = fk["references"]
        ref_table, ref_col = ref.split(".", 1)
        lines.append(
            f"    FOREIGN KEY ({quote(fk['column'])}) REFERENCES "
            f"{quote(ref_table)}({quote(ref_col)})"
        )

    body = ",\n".join(lines)
    return f"CREATE TABLE IF NOT EXISTS {quote(name)} (\n{body}\n);"


def build_er_mermaid(tables: list[dict]) -> str:
    lines = ["erDiagram"]
    for t in tables:
        name = t["name"]
        cols = []
        pk = set(t.get("primary_key") or [])
        for c in (t.get("columns_minimum") or []):
            tag = "PK" if c in pk else ""
            cols.append(f"    {resolve_type(c)} {c} {tag}".rstrip())
        for fk_col in [fk["column"] for fk in (t.get("foreign_keys") or [])]:
            if fk_col not in {c for c in (t.get("columns_minimum") or [])}:
                cols.append(f"    {resolve_type(fk_col)} {fk_col} FK")
        for c in (t.get("primary_key") or []):
            if c not in {x.split()[1] for x in cols}:
                cols.append(f"    {resolve_type(c)} {c} PK")
        lines.append(f"  {name} {{")
        lines.extend(cols if cols else ["    TEXT row_id PK"])
        lines.append("  }")
    for t in tables:
        for fk in (t.get("foreign_keys") or []):
            ref_table = fk["references"].split(".", 1)[0]
            lines.append(f"  {ref_table} ||--o{{ {t['name']} : \"{fk['column']}\"")
    return "\n".join(lines)


def build_inventory(tables: list[dict], entities: list[dict]) -> str:
    out: list[str] = []
    out.append("# Table Inventory — terminal_search_ad_recommendation\n")
    out.append(f"_{len(tables)} tables / {len(entities)} entities_\n")
    facts = [t for t in tables if t["name"].startswith("fact_")]
    dims = [t for t in tables if t["name"].startswith("dim_")]
    bridges = [t for t in tables if t["name"].startswith("bridge_")]
    others = [t for t in tables if t not in facts + dims + bridges]

    def section(title: str, rows: list[dict]) -> None:
        if not rows:
            return
        out.append(f"\n## {title}\n")
        out.append("| Table | Grain | PK | Sources |")
        out.append("|---|---|---|---|")
        for t in rows:
            pk = ", ".join(t.get("primary_key") or [])
            srcs = ", ".join(t.get("sources") or [])
            out.append(f"| `{t['name']}` | {t.get('grain','')} | `{pk}` | {srcs} |")

    section("Fact tables", facts)
    section("Dimension tables", dims)
    section("Bridge tables", bridges)
    section("Other", others)

    out.append("\n## Entities\n")
    out.append("| Entity | Candidate PK | Backed by |")
    out.append("|---|---|---|")
    for e in entities:
        pk = ", ".join(e.get("candidate_pk") or [])
        srcs = ", ".join(e.get("backed_by") or [])
        out.append(f"| `{e['name']}` | `{pk}` | {srcs} |")

    return "\n".join(out) + "\n"


def main() -> None:
    modeling = yaml.safe_load((SCENARIO_DIR / "modeling.yaml").read_text())
    tables = modeling.get("tables") or []
    entities = modeling.get("entities") or []

    ensure_dir(SCHEMA_DIR)
    ensure_dir(SQLITE_DIR)
    ddl_path = SCHEMA_DIR / "schema.sql"
    db_path = DB_PATH
    inv_path = SCHEMA_DIR / "table_inventory.md"
    er_path = SCHEMA_DIR / "er_diagram.mmd"

    ddl_lines = [
        "-- terminal_search_ad_recommendation schema",
        "-- generated from modeling.yaml; do not edit by hand",
        "PRAGMA foreign_keys = ON;",
        "",
    ]
    for t in tables:
        ddl_lines.append(build_ddl(t))
        ddl_lines.append("")
    ddl_text = "\n".join(ddl_lines)
    ddl_path.write_text(ddl_text, encoding="utf-8")

    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(str(db_path))
    try:
        con.executescript(ddl_text)
        con.commit()
        row = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_count = len(row)
    finally:
        con.close()

    inv_path.write_text(build_inventory(tables, entities), encoding="utf-8")
    er_path.write_text(build_er_mermaid(tables), encoding="utf-8")

    print(f"[build_schema] wrote {ddl_path}  ({len(ddl_text):,} bytes)")
    print(f"[build_schema] wrote {db_path}  ({table_count} tables applied)")
    print(f"[build_schema] wrote {inv_path}")
    print(f"[build_schema] wrote {er_path}")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
