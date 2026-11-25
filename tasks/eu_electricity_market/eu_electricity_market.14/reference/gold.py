import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

os.chdir(f"{_DATA_ROOT}/eu_electricity_market")
DB = "output/duckdb/eu_electricity_market.duckdb"
con = duckdb.connect(DB, read_only=True)

raw = con.sql("""
    SELECT ts_utc, temperature_2m, wind_speed_10m
    FROM openmeteo_de
    ORDER BY ts_utc
""").df()
hourly_source_rows = int(len(raw))
raw["ts"] = pd.to_datetime(raw["ts_utc"], utc=True)
raw["local_date"] = raw["ts"].dt.tz_convert("Europe/Berlin").dt.date
daily = (raw.groupby("local_date", sort=True)
    .agg(mean_temperature_c=("temperature_2m", "mean"),
         mean_wind_10m_m_s=("wind_speed_10m", lambda s: s.mean() / 3.6),
         observed_hours=("ts_utc", "count"))
    .reset_index())

def expected_hours(local_date):
    zone = ZoneInfo("Europe/Berlin")
    start = datetime.combine(local_date, time(0), tzinfo=zone)
    end = start + timedelta(days=1)
    return int((end.astimezone(ZoneInfo("UTC")) - start.astimezone(ZoneInfo("UTC"))).total_seconds() // 3600)

daily["mean_temperature_c"] = daily["mean_temperature_c"].round(3)
daily["mean_wind_10m_m_s"] = daily["mean_wind_10m_m_s"].round(3)
daily["expected_hours"] = [expected_hours(d) for d in daily["local_date"]]
assert daily["local_date"].is_unique

assert int(daily.observed_hours.sum()) == hourly_source_rows

check = con.sql("""
    SELECT
      COUNT(DISTINCT CAST((CAST(ts_utc AS TIMESTAMP) AT TIME ZONE 'UTC')
        AT TIME ZONE 'Europe/Berlin' AS DATE)) AS day_count,
      SUM(CASE WHEN CAST((CAST(ts_utc AS TIMESTAMP) AT TIME ZONE 'UTC')
        AT TIME ZONE 'Europe/Berlin' AS DATE) = DATE '2023-04-01' THEN 1 ELSE 0 END) AS first_day_hours,
      SUM(CASE WHEN CAST((CAST(ts_utc AS TIMESTAMP) AT TIME ZONE 'UTC')
        AT TIME ZONE 'Europe/Berlin' AS DATE) = DATE '2026-04-01' THEN 1 ELSE 0 END) AS last_day_hours
    FROM openmeteo_de
""").fetchone()
assert tuple(check) == (len(daily), int(daily.iloc[0].observed_hours), int(daily.iloc[-1].observed_hours))

answer = {
    "observed_hours": int(daily.observed_hours.sum()),
    "incomplete_days": int((daily.observed_hours != daily.expected_hours).sum()),
    "daily_rows": int(len(daily)),
    "mean_wind": float(round(raw["wind_speed_10m"].mean() / 3.6, 3)),
}

utc_day_count = int(con.sql("SELECT COUNT(DISTINCT CAST(ts_utc AS DATE)) FROM openmeteo_de").fetchone()[0])
naive_mean_wind = float(round(raw["wind_speed_10m"].mean(), 3))
naive_fixed_day_hours = int(timedelta(days=1).total_seconds() // 3600)
assert utc_day_count != answer["daily_rows"]
assert abs(naive_mean_wind - answer["mean_wind"]) > 1

fingerprints = {
    "hourly_source_rows": {"correct": hourly_source_rows, "naive": None, "tol": 0, "context": "hour rows"},
    "local_day_rows": {"correct": int(len(daily)), "naive": utc_day_count, "tol": 0, "context": "local days"},
    "first_local_day_observed_hours": {"correct": int(daily.iloc[0].observed_hours), "naive": naive_fixed_day_hours, "tol": 0, "context": "observed hours"},
    "last_local_day_observed_hours": {"correct": int(daily.iloc[-1].observed_hours), "naive": naive_fixed_day_hours, "tol": 0, "context": "observed hours"},
    "spring_dst_expected_hours": {"correct": int(daily.loc[daily.local_date == datetime(2024,3,31).date(), "expected_hours"].iloc[0]), "naive": naive_fixed_day_hours, "tol": 0, "context": "expected hours"},
    "fall_dst_expected_hours": {"correct": int(daily.loc[daily.local_date == datetime(2023,10,29).date(), "expected_hours"].iloc[0]), "naive": naive_fixed_day_hours, "tol": 0, "context": "expected hours"},
    "archive_mean_wind_m_s": {"correct": float(round(raw["wind_speed_10m"].mean() / 3.6, 6)), "naive": float(round(raw["wind_speed_10m"].mean(), 6)), "tol": 0.000001, "context": "wind m/s"},
    "observed_hour_conservation": {"correct": int(daily.observed_hours.sum()), "naive": None, "tol": 0, "context": "observed hours"},
}
for ref, fp in fingerprints.items():
    if fp["naive"] is not None:
        assert abs(fp["correct"] - fp["naive"]) > fp["tol"]

if os.environ.get("A9F_ARTIFACT_ROOT"):
    from pathlib import Path
    artifact = Path(os.environ["A9F_ARTIFACT_ROOT"]) / "submission/14/germany_daily_weather.parquet"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    coverage = {"source": "openmeteo_de", "utc_start": str(raw.ts.min()), "utc_end": str(raw.ts.max()), "source_hours": hourly_source_rows, "incomplete_days": [{"local_date": str(row.local_date), "observed_hours": int(row.observed_hours), "expected_hours": int(row.expected_hours)} for row in daily.itertuples() if row.observed_hours != row.expected_hours]}
    artifact.with_name("coverage.json").write_text(json.dumps(coverage, indent=2)+"\n")
    con.register("daily_panel", daily)
    con.execute("COPY (SELECT CAST(local_date AS DATE) AS local_date, mean_temperature_c, mean_wind_10m_m_s, observed_hours, expected_hours FROM daily_panel ORDER BY local_date) TO ? (FORMAT PARQUET)", [str(artifact)])

print(json.dumps({"task_id": "eu_electricity_market.14", "answer": answer,
                  "cross_check": "agree:pandas-zoneinfo_vs_duckdb-europe-berlin-grouping",
                  "fingerprints": fingerprints}, separators=(",", ":")))
