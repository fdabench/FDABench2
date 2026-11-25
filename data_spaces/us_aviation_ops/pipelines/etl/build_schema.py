from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

from . import _collect as C

ER_MERMAID = """erDiagram
    DIM_CARRIER ||--o{ FACT_FLIGHT_EVENT : "op_unique_carrier = unique_carrier"
    DIM_AIRPORT ||--o{ FACT_FLIGHT_EVENT : "origin = airport_iata"
    DIM_AIRPORT ||--o{ FACT_FLIGHT_EVENT : "dest = airport_iata"
    DIM_AIRCRAFT_REGISTRY ||--o{ FACT_FLIGHT_EVENT : "tail_num = n_number"
    DIM_CARRIER ||--o{ FACT_T100_SEGMENT : "unique_carrier = unique_carrier"
    DIM_AIRPORT ||--o{ FACT_T100_SEGMENT : "origin = airport_iata"
    DIM_AIRPORT ||--o{ FACT_T100_SEGMENT : "dest = airport_iata"
    DIM_AIRCRAFT_MODEL ||--o{ FACT_T100_SEGMENT : "aircraft_type = aircraft_type_code"
    DIM_WEATHER_STATION ||--o{ FACT_WEATHER_HOURLY : "station_id = station_id"
    DIM_AIRPORT ||--o{ DIM_WEATHER_STATION : "airport_icao = airport_icao"
    DIM_AIRCRAFT_REGISTRY ||--o{ FACT_SAFETY_EVENT : "n_number = n_number"
    DIM_AIRPORT ||--o{ FACT_SAFETY_EVENT : "location_identifier = airport_id"
    DIM_DOCUMENT_ATCR ||--o{ FACT_FLIGHT_EVENT : "(report_year, report_month) ↔ year_month(fl_date)"
"""


def main() -> dict | None:
    schema_dir = C.SCHEMA
    schema_dir.mkdir(parents=True, exist_ok=True)
    (schema_dir / "er_diagram.mmd").write_text(ER_MERMAID)

    svg_path = schema_dir / "er_diagram.svg"
    rendered = False
    try:
        import shutil, subprocess, tempfile
        if shutil.which("mmdc"):
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / "er.mmd"
                src.write_text(ER_MERMAID)
                subprocess.run(["mmdc", "-i", str(src), "-o", str(svg_path)], check=True, timeout=120)
                rendered = True
    except Exception:
        rendered = False
    if not rendered:
        svg_lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="640" viewBox="0 0 900 640">',
            '  <rect x="0" y="0" width="900" height="640" fill="#fff"/>',
            '  <text x="20" y="30" font-family="monospace" font-size="14" fill="#333">us_aviation_ops ER (mermaid source — render with mmdc for graphical output)</text>',
        ]
        for i, line in enumerate(ER_MERMAID.split("\n")):
            svg_lines.append(f'  <text x="20" y="{60 + i*16}" font-family="monospace" font-size="11" fill="#222">{_esc(line)}</text>')
        svg_lines.append('</svg>')
        svg_path.write_text("\n".join(svg_lines) + "\n")

    db_path = C.SQLITE / "us_aviation_ops.sqlite"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")

    loaded = []

    p = C.tables_dir("carrier_dimension", "bts_carrier_decode") / "dim_carrier.csv"
    if p.exists():
        _load_csv(conn, "dim_carrier", p, pk_cols=["unique_carrier"])
        loaded.append("dim_carrier")

    p = C.tables_dir("airport_metric", "faa_nasr_airports") / "dim_airport.csv"
    if not p.exists():
        apt = C.tables_dir("airport_metric", "faa_nasr_airports") / "APT_BASE.csv"
        if apt.exists():
            p = apt
    if p.exists():
        _load_csv(conn, "dim_airport", p, pk_cols=None)
        loaded.append("dim_airport")

    p = C.tables_dir("aircraft_dimension", "faa_aircraft_registry") / "MASTER.csv"
    if p.exists():
        _load_csv(conn, "dim_aircraft_registry", p, pk_cols=None)
        loaded.append("dim_aircraft_registry")

    p = C.tables_dir("aircraft_dimension", "faa_aircraft_registry") / "ACFTREF.csv"
    if p.exists():
        _load_csv(conn, "dim_aircraft_model", p, pk_cols=None)
        loaded.append("dim_aircraft_model")

    p = C.tables_dir("weather", "noaa_lcd_airport") / "dim_weather_station.csv"
    if p.exists():
        _load_csv(conn, "dim_weather_station", p, pk_cols=["station_id"])
        loaded.append("dim_weather_station")

    p = C.tables_dir("regulation", "dot_atcr_monthly") / "dim_document_atcr.csv"
    if p.exists():
        _load_csv(conn, "dim_document_atcr", p, pk_cols=None)
        loaded.append("dim_document_atcr")

    fact_dir = C.tables_dir("flight_event", "bts_ontime")
    csvs = sorted(fact_dir.rglob("*.csv"))
    if csvs:
        sample = next((c for c in csvs if "2024-06" in c.name), csvs[0])
        _load_csv(conn, "fact_flight_event_sample", sample, pk_cols=None)
        loaded.append("fact_flight_event_sample")

    p = C.tables_dir("operational_notice", "ntsb_aviation_events") / "fact_safety_event.csv"
    if p.exists():
        _load_csv(conn, "fact_safety_event", p, pk_cols=None)
        loaded.append("fact_safety_event")

    _safe_exec(conn, "CREATE INDEX IF NOT EXISTS idx_flight_carrier ON fact_flight_event_sample (op_unique_carrier);")
    _safe_exec(conn, "CREATE INDEX IF NOT EXISTS idx_flight_origin ON fact_flight_event_sample (origin);")
    _safe_exec(conn, "CREATE INDEX IF NOT EXISTS idx_flight_dest ON fact_flight_event_sample (dest);")
    _safe_exec(conn, "CREATE INDEX IF NOT EXISTS idx_flight_tail ON fact_flight_event_sample (tail_num);")

    fk = list(conn.execute("PRAGMA foreign_key_check;"))
    integrity = conn.execute("PRAGMA integrity_check;").fetchone()
    conn.close()

    out = {"loaded": loaded, "fk_violations": len(fk),
           "integrity": (integrity or [None])[0],
           "db_bytes": db_path.stat().st_size}
    C.log_bootstrap("build_schema", "done", **out)
    return out


def _load_csv(conn: sqlite3.Connection, table: str, path: Path, pk_cols: list[str] | None) -> None:
    with path.open("r", newline="", encoding="utf-8", errors="replace") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if not header:
            return
        cols_sql = ", ".join(_quote_col(c) + " TEXT" for c in header)
        pk_sql = ""
        if pk_cols and all(c in header for c in pk_cols):
            pk_sql = f", PRIMARY KEY ({', '.join(_quote_col(c) for c in pk_cols)})"
        conn.execute(f"CREATE TABLE IF NOT EXISTS {table} ({cols_sql}{pk_sql});")
        qmarks = ",".join("?" * len(header))
        sql = f"INSERT OR IGNORE INTO {table} VALUES ({qmarks});"
        cur = conn.cursor()
        batch = []
        for row in reader:
            row = list(row) + [""] * (len(header) - len(row))
            batch.append(row[:len(header)])
            if len(batch) >= 5000:
                cur.executemany(sql, batch)
                batch.clear()
        if batch:
            cur.executemany(sql, batch)
        conn.commit()


def _quote_col(c: str) -> str:
    return '"' + c.replace('"', '""') + '"'


def _safe_exec(conn: sqlite3.Connection, sql: str) -> None:
    try:
        conn.execute(sql)
        conn.commit()
    except sqlite3.OperationalError:
        pass


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


if __name__ == "__main__":
    out = main()
    print(out)
