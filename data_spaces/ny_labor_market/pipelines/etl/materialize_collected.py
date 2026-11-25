#!/usr/bin/env python3
import json
import re
from pathlib import Path

import duckdb
import pandas as pd
import yaml


ROOT = Path(__file__).resolve().parents[1]
COLLECTED = ROOT / "output" / "datasets" / "_collected"
DUCKDB_PATH = ROOT / "output" / "sqlite" / "ny_labor_market.duckdb"
AUDIT_PATH = ROOT / "output" / "audit" / "materialize_ny_labor_market.json"


STRING_COLUMNS = {
    "series_id",
    "period",
    "footnote_codes",
    "src_file",
    "report_month",
    "report_week_ending",
    "state",
    "state_fips",
    "program_code",
    "area_code",
    "measure_code",
    "survey_date",
    "indicator_code",
    "observation_date",
    "title",
}


def clean_string_series(s):
    return s.astype("string").str.strip().replace({"": pd.NA, "nan": pd.NA, "NaN": pd.NA})


def numeric_series(s):
    cleaned = s.astype("string").str.replace("$", "", regex=False).str.replace(",", "", regex=False)
    cleaned = cleaned.str.strip().replace({"": pd.NA, "ND": pd.NA, "N.D.": pd.NA})
    return pd.to_numeric(cleaned, errors="coerce")


def date_string(s, fmt=None):
    parsed = pd.to_datetime(s, format=fmt, errors="coerce")
    return parsed.dt.strftime("%Y-%m-%d").astype("string")


def month_string_from_date(s, fmt=None):
    parsed = pd.to_datetime(s, format=fmt, errors="coerce")
    return parsed.dt.strftime("%Y-%m").astype("string")


def finish_types(df):
    for col in df.columns:
        if col in STRING_COLUMNS or col.endswith("_code") or col.endswith("_id"):
            df[col] = clean_string_series(df[col])
    return df


def coverage_from(df, date_cols):
    parts = []
    for col in date_cols:
        if col in df.columns:
            vals = df[col].dropna().astype(str)
            if not vals.empty:
                parts.append(f"{col}={vals.min()}..{vals.max()}")
    return "; ".join(parts) if parts else ""


def materialize_ui_weekly(path):
    df = pd.read_csv(path, dtype=str)
    out = pd.DataFrame()
    out["state"] = clean_string_series(df["state"])
    out["state_fips"] = "36"
    out["program_code"] = "ALL"
    out["filed_week_ended"] = date_string(df["filed_week_ended"], "%m/%d/%Y")
    out["report_week_ending"] = out["filed_week_ended"]
    out["reflecting_week_ended"] = date_string(df["reflecting_week_ended"], "%m/%d/%Y")
    for col in ["initial_claims", "continued_claims", "covered_employment"]:
        out[col] = numeric_series(df[col]).astype("Int64")
    out["insured_unemployment_rate"] = numeric_series(df["insured_unemployment_rate"])
    return finish_types(out), {
        "source_actual": "US DOL ETA weekly claims CSV in _collected raw",
        "grain": "state-week aggregate; program_code=ALL derived for aggregate weekly claims",
        "caveat": "纽约州周度汇总 claims；原始 CSV 不分 ETA program，program_code 派生为 ALL，不可冒充 dim_program_code 的具体项目代码。",
    }


def materialize_eta5159(path):
    df = pd.read_csv(path, dtype=str)
    out = pd.DataFrame()
    out["period_end"] = date_string(df["period_end"], "%m/%d/%Y")
    out["report_month"] = month_string_from_date(df["period_end"], "%m/%d/%Y")
    out["state_fips"] = "36"
    out["program_code"] = "ALL"
    int_cols = [
        "initial_claims",
        "first_payments",
        "weeks_claimed",
        "weeks_compensated",
        "benefits_paid",
        "final_payments",
    ]
    for col in int_cols:
        out[col] = numeric_series(df[col]).astype("Int64")
    out["avg_weekly_benefit"] = numeric_series(df["avg_weekly_benefit"])
    return finish_types(out), {
        "source_actual": "US DOL ETA 5159 monthly CSV in _collected raw",
        "grain": "state-month aggregate; program_code=ALL derived for aggregate ETA 5159 extract",
        "caveat": "纽约州月度 ETA 5159 汇总；raw 不按 program_code 分组，program_code=ALL 仅表示聚合口径。",
    }


def materialize_laus(path):
    df = pd.read_csv(path, dtype=str)
    out = df.copy()
    for col in ["series_id", "period", "footnote_codes", "src_file", "report_month"]:
        out[col] = clean_string_series(out[col])
    out["series_id"] = out["series_id"].str.replace(r"\s+", "", regex=True)
    out["year"] = numeric_series(out["year"]).astype("Int64")
    out["report_year"] = numeric_series(out["report_year"]).astype("Int64")
    out["value"] = numeric_series(out["value"])
    out["area_code"] = out["series_id"].str.slice(3, -2)
    out["measure_code"] = out["series_id"].str.slice(-2)
    out = out[out["area_code"].str.slice(2, 4) == "36"].reset_index(drop=True)
    return finish_types(out), {
        "source_actual": "BLS LAUS official local export CSV in _collected raw",
        "grain": "area_code-report_month-measure_code monthly series",
        "caveat": "本地已有 BLS 官方层导出的 LAUS 数据，同源官方数据；area_code 从 LAUS series_id 解析，并保留纽约州 area_code。",
    }


def materialize_ces(path):
    df = pd.read_csv(path, dtype=str)
    out = df.copy()
    for col in ["series_id", "period", "footnote_codes", "src_file", "report_month"]:
        out[col] = clean_string_series(out[col])
    out["series_id"] = out["series_id"].str.replace(r"\s+", "", regex=True)
    out["year"] = numeric_series(out["year"]).astype("Int64")
    out["value"] = numeric_series(out["value"])
    return finish_types(out), {
        "source_actual": "BLS CES official local export CSV in _collected raw",
        "grain": "series_id-report_month monthly series",
        "caveat": "本地已有 BLS 官方层导出的 CES 数据，同源官方数据。",
    }


def materialize_jolts(path):
    df = pd.read_csv(path, dtype=str)
    out = df.copy()
    for col in ["series_id", "period", "footnote_codes", "src_file", "report_month"]:
        out[col] = clean_string_series(out[col])
    out["series_id"] = out["series_id"].str.replace(r"\s+", "", regex=True)
    out["year"] = numeric_series(out["year"]).astype("Int64")
    out["value"] = numeric_series(out["value"])
    return finish_types(out), {
        "source_actual": "BLS JOLTS official local export CSV in _collected raw",
        "grain": "series_id-report_month monthly series",
        "caveat": "本地已有 BLS 官方层导出的 JOLTS 数据，同源官方数据。",
    }


def materialize_empire(path):
    df = pd.read_csv(path, dtype=str)
    id_col = "surveyDate"
    value_cols = [c for c in df.columns if c != id_col]
    long = df.melt(id_vars=[id_col], value_vars=value_cols, var_name="indicator_code", value_name="value")
    out = pd.DataFrame()
    out["survey_date"] = date_string(long[id_col])
    out["report_month"] = month_string_from_date(long[id_col])
    out["indicator_code"] = clean_string_series(long["indicator_code"])
    out["value"] = numeric_series(long["value"])
    return finish_types(out), {
        "source_actual": "Federal Reserve Bank of New York Empire State Manufacturing Survey CSV in _collected raw",
        "grain": "survey_date-indicator_code monthly survey indicator",
        "caveat": "raw 为宽表，已按声明 grain 展开为 indicator_code/value 长表；ND 转为空值。",
    }


def materialize_fred(path):
    df = pd.read_csv(path, dtype=str)
    value_cols = [c for c in df.columns if c != "observation_date"]
    long = df.melt(id_vars=["observation_date"], value_vars=value_cols, var_name="series_id", value_name="value")
    out = pd.DataFrame()
    out["series_id"] = clean_string_series(long["series_id"])
    out["observation_date"] = date_string(long["observation_date"])
    out["report_month"] = month_string_from_date(long["observation_date"])
    out["value"] = numeric_series(long["value"])
    return finish_types(out), {
        "source_actual": "FRED observation CSV in _collected raw",
        "grain": "series_id-observation_date observation series",
        "caveat": "raw 当前仅含 NYUR 一个 FRED 序列；已由宽表展开为 series_id/value 长表并派生 report_month。",
    }


MATERIALIZERS = {
    "fact_ui_weekly_claims": materialize_ui_weekly,
    "fact_eta5159_monthly": materialize_eta5159,
    "fact_laus_monthly": materialize_laus,
    "fact_ces_monthly": materialize_ces,
    "fact_jolts_state_monthly": materialize_jolts,
    "fact_empire_state_survey": materialize_empire,
    "fact_fred_observation": materialize_fred,
}


def load_declared_tables():
    model = yaml.safe_load((ROOT / "modeling.yaml").read_text())
    declared = {}
    for section in ("facts", "dimensions", "bridges"):
        for item in model.get(section, []):
            name = item.get("name") or item.get("table") or item.get("id")
            if name:
                declared[name] = item
    return declared


def load_time_scope():
    model = yaml.safe_load((ROOT / "modeling.yaml").read_text())
    scope = model.get("time_scope", {})
    return str(scope.get("start") or ""), str(scope.get("end") or "")


def apply_time_scope(df, start_month, end_month):
    if not start_month or not end_month:
        return df, ""

    before = len(df)
    if "report_month" in df.columns:
        mask = df["report_month"].astype("string").between(start_month, end_month)
        scoped = df[mask.fillna(False)].reset_index(drop=True)
    elif "report_week_ending" in df.columns:
        start_date = f"{start_month}-01"
        end_date = (pd.Period(end_month, freq="M").end_time.strftime("%Y-%m-%d"))
        dates = df["report_week_ending"].astype("string")
        mask = (dates >= start_date) & (dates <= end_date)
        scoped = df[mask.fillna(False)].reset_index(drop=True)
    else:
        scoped = df

    after = len(scoped)
    if after != before:
        return scoped, f" 已按 modeling.time_scope {start_month}..{end_month} 从 raw 派生表 {before} 行截为 {after} 行。"
    return scoped, ""


def broken_join_keys():
    declared = load_declared_tables()
    keys = {}
    graph_path = ROOT / "output" / "audit" / "dependency_graph.jsonl"
    for line in graph_path.read_text().splitlines():
        if not line.strip():
            continue
        edge = json.loads(line)
        if edge.get("type") != "BROKEN_CLAIM" and edge.get("evidence") != "BROKEN_CLAIM":
            continue
        left = edge.get("left")
        right = edge.get("right")
        if left not in MATERIALIZERS:
            continue
        right_grain = declared.get(right, {}).get("grain", [])
        left_grain = declared.get(left, {}).get("grain", [])
        chosen = []
        for key in right_grain:
            if key in left_grain or key in {"report_month", "report_week_ending", "area_code", "document_pk", "event_date"}:
                chosen.append(key)
        if not chosen:
            if right == "dim_time_month":
                chosen = ["report_month"]
            elif right == "dim_time_week":
                chosen = ["report_week_ending"]
            elif right == "dim_geography_ny":
                chosen = ["area_code"]
        keys.setdefault(left, set()).update(chosen)
    return {k: sorted(v) for k, v in keys.items()}


def raw_file_for(table):
    raw_dir = COLLECTED / table / "raw"
    files = sorted(p for p in raw_dir.iterdir() if p.is_file())
    if not files:
        raise FileNotFoundError(f"No raw file for {table}")
    if len(files) != 1:
        csvs = [p for p in files if p.suffix.lower() == ".csv"]
        if len(csvs) == 1:
            return csvs[0]
        raise RuntimeError(f"Expected one raw file for {table}, found {files}")
    return files[0]


def format_name(path):
    suffix = path.suffix.lower().lstrip(".")
    if suffix in {"csv", "zip", "json"}:
        return suffix
    return suffix or "unknown"


def parquet_path_for(table):
    table_dir = COLLECTED / table / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)
    return table_dir / f"{table}.parquet"


def sql_literal(path):
    return str(path).replace("'", "''")


def register_views(tables):
    con = duckdb.connect(str(DUCKDB_PATH), read_only=False)
    try:
        for table, parquet_path in tables.items():
            con.execute(
                f'CREATE OR REPLACE VIEW "{table}" AS '
                f"SELECT * FROM read_parquet('{sql_literal(parquet_path)}')"
            )
    finally:
        con.close()


def verify_registered(table):
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        return con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    finally:
        con.close()


def main():
    declared = load_declared_tables()
    start_month, end_month = load_time_scope()
    join_keys = broken_join_keys()
    audit_tables = []
    parquet_paths = {}

    for table in sorted(MATERIALIZERS):
        if table not in declared:
            raise RuntimeError(f"{table} is not declared in modeling.yaml")
        raw_path = raw_file_for(table)
        if raw_path.suffix.lower() != ".csv":
            raise RuntimeError(f"{table}: only CSV raw files found in this scenario run, got {raw_path.name}")

        df, meta = MATERIALIZERS[table](raw_path)
        df, scope_note = apply_time_scope(df, start_month, end_month)
        parquet_path = parquet_path_for(table)
        df.to_parquet(parquet_path, index=False, engine="pyarrow")
        parquet_paths[table] = parquet_path

        needed_keys = join_keys.get(table, [])
        join_key_present = all(key in df.columns for key in needed_keys)
        date_cols = [c for c in ["report_week_ending", "report_month", "survey_date", "observation_date", "period_end"] if c in df.columns]
        coverage = coverage_from(df, date_cols)

        audit_tables.append(
            {
                "table": table,
                "source_actual": meta["source_actual"],
                "format": format_name(raw_path),
                "n_rows": int(len(df)),
                "columns": list(df.columns),
                "join_key_present": bool(join_key_present),
                "is_substitute": False,
                "grain": meta["grain"],
                "coverage": coverage,
                "registered": False,
                "caveat": meta["caveat"] + scope_note + (f" BROKEN 边所需键: {needed_keys}。" if needed_keys else ""),
            }
        )

    register_views(parquet_paths)
    expected_rows = {item["table"]: item["n_rows"] for item in audit_tables}
    for item in audit_tables:
        try:
            item["registered"] = verify_registered(item["table"]) == expected_rows[item["table"]]
        except Exception as exc:
            item["registered"] = False
            item["caveat"] += f" 注册校验失败: {exc}"

    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_PATH.write_text(
        json.dumps({"scenario": "ny_labor_market", "tables": audit_tables}, ensure_ascii=False, indent=2) + "\n"
    )

    for item in audit_tables:
        print(
            f"{item['table']}: rows={item['n_rows']} registered={item['registered']} "
            f"join_key_present={item['join_key_present']}"
        )
    print(f"audit={AUDIT_PATH}")


if __name__ == "__main__":
    main()
