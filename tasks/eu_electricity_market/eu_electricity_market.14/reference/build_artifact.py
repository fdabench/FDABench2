import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb
import pandas as pd
from datetime import datetime, timedelta, time
from pathlib import Path
from zoneinfo import ZoneInfo

DB = f"{_DATA_ROOT}/eu_electricity_market/output/duckdb/eu_electricity_market.duckdb"
OUT = Path(__file__).with_name("germany_daily_weather.parquet")

def expected_hours(local_date):
    zone = ZoneInfo("Europe/Berlin")
    start = datetime.combine(local_date, time(0), tzinfo=zone)
    end = start + timedelta(days=1)
    return int((end.astimezone(ZoneInfo("UTC")) - start.astimezone(ZoneInfo("UTC"))).total_seconds() // 3600)

con = duckdb.connect(DB, read_only=True)
df = con.sql("""
    SELECT ts_utc, temperature_2m, wind_speed_10m
    FROM openmeteo_de
    ORDER BY ts_utc
""").df()
df["ts_utc_parsed"] = pd.to_datetime(df["ts_utc"], utc=True)
df["local_date"] = df["ts_utc_parsed"].dt.tz_convert("Europe/Berlin").dt.date
daily = (df.groupby("local_date", sort=True)
    .agg(mean_temperature_c=("temperature_2m", "mean"),
         mean_wind_10m_m_s=("wind_speed_10m", lambda s: s.mean() / 3.6),
         observed_hours=("ts_utc", "count"))
    .reset_index())
daily["mean_temperature_c"] = daily["mean_temperature_c"].round(3)
daily["mean_wind_10m_m_s"] = daily["mean_wind_10m_m_s"].round(3)
daily["expected_hours"] = [expected_hours(d) for d in daily["local_date"]]
daily = daily[["local_date", "mean_temperature_c", "mean_wind_10m_m_s", "observed_hours", "expected_hours"]]
daily.to_parquet(OUT, index=False, engine="pyarrow", compression="zstd", coerce_timestamps="us")
print(OUT)
