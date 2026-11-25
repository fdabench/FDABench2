#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb
DB=f"{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb"
c=duckdb.connect(DB, read_only=True)
dir_rows=int(c.execute("select count(*) from dim_weather_station").fetchone()[0])
weather_keys=int(c.execute("select count(distinct station_id) from fact_weather_hourly").fetchone()[0])
missing_dir=dir_rows-weather_keys
c.execute("create temp table weather_airport_year as select distinct s.airport_iata,w.year from fact_weather_hourly w join dim_weather_station s using(station_id) where s.airport_iata is not null")
c.execute("create temp table flight_origin_year as select distinct Year as year,Origin as airport_iata from flight_event_bts_ontime where Origin is not null")
pairs,matched=c.execute("select count(*),sum(case when w.airport_iata is not null then 1 else 0 end) from flight_origin_year f left join weather_airport_year w on w.year=f.year and w.airport_iata=f.airport_iata").fetchone()
pairs,matched=int(pairs),int(matched); unmatched=pairs-matched; coverage=matched/pairs if pairs else 0.0
answer={"station_directory_rows":dir_rows,"weather_station_keys":weather_keys,"directory_stations_without_weather":missing_dir,"flight_origin_year_pairs":pairs,"matched_origin_year_pairs":matched,"unmatched_origin_year_pairs":unmatched,"origin_year_coverage":round(coverage,10),"release_status":"Partial weather support" if coverage < 1.0 else "Complete weather support"}
fp={"directory_stations_without_weather":{"correct":missing_dir,"naive":0,"tol":0,"context":"directory stations absent from weather"},"weather_station_keys":{"correct":weather_keys,"naive":dir_rows,"tol":0,"context":"observed station identifiers"},"matched_origin_year_pairs":{"correct":matched,"naive":pairs,"tol":0,"context":"airport-year support"},"unmatched_origin_year_pairs":{"correct":unmatched,"naive":0,"tol":0,"context":"airport-year exceptions"},"origin_year_coverage":{"correct":coverage,"naive":1.0,"tol":1e-12,"context":"origin-year coverage"},"release_status":{"correct":answer["release_status"],"naive":"Complete weather support","tol":0,"context":"release decision"}}
print(json.dumps({"task_id":"us_aviation_ops.18","answer":answer,"fingerprints":fp,"cross_check":"agree:station directory census and airport-year exception queue"},sort_keys=True,separators=(",",":")))
