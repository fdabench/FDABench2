from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import _collect
from . import fluview_delphi
from . import resp_net
from . import mortality
from . import vaccination
from . import census_acs
from . import noaa_weather
from . import mmwr_pdfs
from . import acip_docs


SCENARIO_ROOT = _collect.SCENARIO_ROOT
SCENARIO_ID = _collect.SCENARIO_ID


COMPONENTS = {
    "dims":        lambda: emit_static_dims(),
    "fluview":     fluview_delphi.main,
    "resp_net":    resp_net.main,
    "mortality":   mortality.main,
    "vaccination": vaccination.main,
    "acs":         census_acs.main,
    "noaa":        noaa_weather.main,
    "mmwr":        mmwr_pdfs.main,
    "acip":        acip_docs.main,
    "sqlite":      lambda: build_sqlite_bundle(),
    "schema":      lambda: write_schema_artifacts(),
}

ORDERED_COMPONENTS = [
    "dims", "fluview", "resp_net", "mortality", "vaccination",
    "acs", "noaa", "mmwr", "acip", "sqlite", "schema",
]


def emit_static_dims() -> None:
    p1 = _collect.emit_dim_state()
    p2 = _collect.emit_dim_mmwr_week()
    p3 = _collect.emit_dim_pathogen()
    p4 = _collect.emit_dim_virus_subtype()
    p5 = _collect.emit_dim_age_group()
    print(f"  dims: {p1.name} {p2.name} {p3.name} {p4.name} {p5.name}")


def _csv_to_table(conn: sqlite3.Connection, table: str, csv_path: Path,
                  col_types: dict[str, str] | None = None) -> int:
    if not csv_path.exists():
        return 0
    with csv_path.open("r", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        if not rows:
            return 0
        cols = list(rows[0].keys())
    col_defs = []
    for c in cols:
        ctype = (col_types or {}).get(c, "TEXT")
        col_defs.append(f'"{c}" {ctype}')
    conn.execute(f'DROP TABLE IF EXISTS "{table}"')
    conn.execute(f'CREATE TABLE "{table}" ({", ".join(col_defs)})')
    qmarks = ",".join("?" * len(cols))
    conn.executemany(
        f'INSERT INTO "{table}" ({",".join(chr(34)+c+chr(34) for c in cols)}) VALUES ({qmarks})',
        [tuple(r.get(c) for c in cols) for r in rows],
    )
    conn.commit()
    return len(rows)


def build_sqlite_bundle() -> None:
    sqlite_dir = SCENARIO_ROOT / "output" / "sqlite"
    sqlite_dir.mkdir(parents=True, exist_ok=True)
    db_path = sqlite_dir / f"{SCENARIO_ID}.sqlite"
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = OFF;")

    dims_dir = SCENARIO_ROOT / "output" / "datasets" / "_dimensions" / "tables"
    tables = SCENARIO_ROOT / "output" / "datasets"

    counts: dict[str, int] = {}
    counts["dim_state"]              = _csv_to_table(conn, "dim_state", dims_dir / "dim_state.csv",
                                                     col_types={"in_flusurv_net": "INTEGER", "in_rsv_net": "INTEGER",
                                                                "in_covid_net": "INTEGER", "in_ilinet": "INTEGER"})
    counts["dim_mmwr_week"]          = _csv_to_table(conn, "dim_mmwr_week", dims_dir / "dim_mmwr_week.csv",
                                                     col_types={"mmwr_year": "INTEGER", "mmwr_week": "INTEGER", "epiweek": "INTEGER"})
    counts["dim_age_group"]          = _csv_to_table(conn, "dim_age_group", dims_dir / "dim_age_group.csv",
                                                     col_types={"age_min": "INTEGER", "age_max": "INTEGER"})
    counts["dim_pathogen"]           = _csv_to_table(conn, "dim_pathogen", dims_dir / "dim_pathogen.csv")
    counts["dim_virus_subtype"]      = _csv_to_table(conn, "dim_virus_subtype", dims_dir / "dim_virus_subtype.csv")
    counts["dim_weather_station"]    = _csv_to_table(conn, "dim_weather_station", dims_dir / "dim_weather_station.csv",
                                                     col_types={"latitude": "REAL", "longitude": "REAL", "elevation_m": "REAL"})
    counts["dim_acs_population_yearly"] = _csv_to_table(conn, "dim_acs_population_yearly",
                                                        tables / "population_denominator/tables/census_acs5_state_population/dim_acs_population_yearly.csv",
                                                        col_types={"acs_year": "INTEGER"})

    counts["fact_ili_weekly"]        = _csv_to_table(conn, "fact_ili_weekly",
                                                     tables / "outpatient_surveillance/tables/cdc_fluview_ilinet/fact_ili_weekly.csv",
                                                     col_types={"mmwr_year": "INTEGER", "mmwr_week": "INTEGER", "issue": "INTEGER", "lag": "INTEGER"})
    counts["fact_virology_weekly"]   = _csv_to_table(conn, "fact_virology_weekly",
                                                     tables / "lab_virology/tables/_combined/fact_virology_weekly.csv",
                                                     col_types={"mmwr_year": "INTEGER", "mmwr_week": "INTEGER"})
    counts["fact_hospitalization_weekly"] = _csv_to_table(conn, "fact_hospitalization_weekly",
                                                          tables / "hospitalization/tables/cdc_resp_net/fact_hospitalization_weekly.csv",
                                                          col_types={"mmwr_year": "INTEGER", "mmwr_week": "INTEGER"})
    counts["fact_pi_mortality_weekly_state"] = _csv_to_table(conn, "fact_pi_mortality_weekly_state",
                                                             tables / "mortality/tables/cdc_nchs_pi_mortality_state/fact_pi_mortality_weekly_state.csv",
                                                             col_types={"mmwr_year": "INTEGER", "mmwr_week": "INTEGER"})
    counts["fact_pi_mortality_weekly_natl"]  = _csv_to_table(conn, "fact_pi_mortality_weekly_natl",
                                                             tables / "mortality/tables/cdc_nchs_pi_mortality_natl/fact_pi_mortality_weekly_natl.csv",
                                                             col_types={"mmwr_year": "INTEGER", "mmwr_week": "INTEGER"})

    flu_csv = tables / "vaccination/tables/cdc_fluvaxview/fact_vaccination_coverage_weekly.csv"
    cov_csv = tables / "vaccination/tables/cdc_covid_vax_jurisdiction/fact_vaccination_coverage_weekly.csv"
    combined_csv = SCENARIO_ROOT / "output" / "datasets" / "vaccination" / "tables" / "_combined" / "fact_vaccination_coverage_weekly.csv"
    combined_csv.parent.mkdir(parents=True, exist_ok=True)
    with combined_csv.open("w", newline="") as fh:
        writer = None
        for src in (flu_csv, cov_csv):
            if not src.exists():
                continue
            with src.open("r", newline="") as src_fh:
                reader = csv.DictReader(src_fh)
                for row in reader:
                    if writer is None:
                        writer = csv.DictWriter(fh, fieldnames=reader.fieldnames or [])
                        writer.writeheader()
                    writer.writerow(row)
    counts["fact_vaccination_coverage_weekly"] = _csv_to_table(
        conn, "fact_vaccination_coverage_weekly", combined_csv,
        col_types={"mmwr_year": "INTEGER", "mmwr_week": "INTEGER"})

    counts["fact_weather_station_daily"] = _csv_to_table(conn, "fact_weather_station_daily",
                                                         tables / "weather/tables/noaa_ghcnd_state_weekly/fact_weather_station_daily.csv")

    for ix_sql in [
        'CREATE INDEX IF NOT EXISTS ix_ili_state_week  ON fact_ili_weekly(state_code, mmwr_year, mmwr_week)',
        'CREATE INDEX IF NOT EXISTS ix_viro_state_week ON fact_virology_weekly(state_code, mmwr_year, mmwr_week)',
        'CREATE INDEX IF NOT EXISTS ix_hosp_state_week ON fact_hospitalization_weekly(state_code, mmwr_year, mmwr_week)',
        'CREATE INDEX IF NOT EXISTS ix_mort_state      ON fact_pi_mortality_weekly_state(state_code, mmwr_year, mmwr_week)',
        'CREATE INDEX IF NOT EXISTS ix_mort_natl       ON fact_pi_mortality_weekly_natl(mmwr_year, mmwr_week, pathogen_code)',
        'CREATE INDEX IF NOT EXISTS ix_vax_state_week  ON fact_vaccination_coverage_weekly(state_code, mmwr_year, mmwr_week, pathogen_code)',
        'CREATE INDEX IF NOT EXISTS ix_wx_station_date ON fact_weather_station_daily(station_id, date)',
    ]:
        conn.execute(ix_sql)
    conn.commit()

    integrity = conn.execute("PRAGMA integrity_check").fetchone()
    print(f"  sqlite integrity: {integrity[0]}")
    for t, n in counts.items():
        print(f"  {t}: {n} rows")
    conn.close()


def write_schema_artifacts() -> None:
    schema_dir = SCENARIO_ROOT / "output" / "schema"
    schema_dir.mkdir(parents=True, exist_ok=True)
    er_mmd = schema_dir / "er_diagram.mmd"
    mermaid = """erDiagram
  DIM_STATE                       ||--o{ FACT_ILI_WEEKLY                     : "state_code"
  DIM_MMWR_WEEK                   ||--o{ FACT_ILI_WEEKLY                     : "mmwr_year+mmwr_week"
  DIM_AGE_GROUP                   ||--o{ FACT_ILI_WEEKLY                     : "(source_id, age_group_code)"
  DIM_STATE                       ||--o{ FACT_VIROLOGY_WEEKLY                : "state_code"
  DIM_VIRUS_SUBTYPE               ||--o{ FACT_VIROLOGY_WEEKLY                : "subtype_code"
  DIM_STATE                       ||--o{ FACT_HOSPITALIZATION_WEEKLY        : "state_code"
  DIM_PATHOGEN                    ||--o{ FACT_HOSPITALIZATION_WEEKLY        : "pathogen_code"
  DIM_AGE_GROUP                   ||--o{ FACT_HOSPITALIZATION_WEEKLY        : "(source_id, age_group_code)"
  DIM_STATE                       ||--o{ FACT_PI_MORTALITY_WEEKLY_STATE     : "state_code"
  DIM_STATE                       ||--o{ FACT_PI_MORTALITY_WEEKLY_NATL      : "state_code (US only)"
  DIM_PATHOGEN                    ||--o{ FACT_PI_MORTALITY_WEEKLY_NATL      : "pathogen_code"
  DIM_STATE                       ||--o{ FACT_VACCINATION_COVERAGE_WEEKLY   : "state_code"
  DIM_PATHOGEN                    ||--o{ FACT_VACCINATION_COVERAGE_WEEKLY   : "pathogen_code"
  DIM_AGE_GROUP                   ||--o{ FACT_VACCINATION_COVERAGE_WEEKLY   : "(source_id, age_group_code)"
  DIM_WEATHER_STATION             ||--o{ FACT_WEATHER_STATION_DAILY         : "station_id"
  DIM_STATE                       ||--o{ DIM_WEATHER_STATION                : "state_code"
  DIM_STATE                       ||--o{ DIM_ACS_POPULATION_YEARLY          : "state_code"
"""
    er_mmd.write_text(mermaid)
    print(f"  schema: er_diagram.mmd written ({len(mermaid)} chars)")


def update_sources_yaml_last_extracted() -> None:
    import json
    import yaml
    log_path = SCENARIO_ROOT / "output" / "summary" / "_source_last_extracted.jsonl"
    if not log_path.exists():
        return
    last_by_source: dict[str, str] = {}
    for line in log_path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        last_by_source[rec["source_id"]] = rec["last_extracted"]
    sources_path = SCENARIO_ROOT / "sources.yaml"
    data = yaml.safe_load(sources_path.read_text())
    changed = False
    for s in data.get("sources", []):
        sid = s.get("id")
        if sid in last_by_source:
            ts = (s.get("time_scope") or {})
            ts["last_extracted"] = last_by_source[sid]
            s["time_scope"] = ts
            changed = True
    if changed:
        sources_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    scen_path = SCENARIO_ROOT / "scenario.yaml"
    sdata = yaml.safe_load(scen_path.read_text())
    sdata.setdefault("time_scope", {})["last_extracted"] = datetime.now(timezone.utc).isoformat()
    scen_path.write_text(yaml.safe_dump(sdata, sort_keys=False, allow_unicode=True))


def write_bootstrap_summary(results: dict[str, dict]) -> None:
    summary_path = SCENARIO_ROOT / "output" / "summary" / "bootstrap.jsonl"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    import json
    with summary_path.open("a") as fh:
        for comp, info in results.items():
            fh.write(json.dumps({
                "ts": datetime.now(timezone.utc).isoformat(),
                "component": comp,
                **info,
            }) + "\n")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--component", choices=list(COMPONENTS.keys()), default=None,
                    help="Run only one component")
    ap.add_argument("--skip", nargs="*", default=[],
                    help="Skip these components")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    components = [args.component] if args.component else [c for c in ORDERED_COMPONENTS if c not in args.skip]
    results: dict[str, dict] = {}
    for comp in components:
        print(f"[bootstrap] {comp} ...")
        try:
            COMPONENTS[comp]()
            results[comp] = {"status": "ok"}
        except Exception as exc:
            traceback.print_exc()
            _collect.log_decision("bootstrap", None, "component_fail", f"{comp}: {exc}")
            results[comp] = {"status": "fail", "error": str(exc)}
        print(f"[bootstrap] {comp} {results[comp]['status']}")
    update_sources_yaml_last_extracted()
    write_bootstrap_summary(results)
    return 0 if all(r.get("status") == "ok" for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
