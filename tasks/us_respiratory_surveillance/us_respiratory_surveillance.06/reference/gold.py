"""Weather coverage and a Texas heat example from preserved GHCN values."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
from pathlib import Path
import duckdb
ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
c = duckdb.connect(str(ROOT / 'output/duckdb/us_respiratory_surveillance.duckdb'), read_only=True)
c.execute('SET threads=1')
readme = (ROOT / 'output/documents/methodology/respiratory_data_methodology/raw/ghcnd_readme.txt').read_text()
scale_word = re.search(r'TMAX\s*=\s*Maximum temperature \((\w+) of degrees C\)', readme).group(1)
scale = {'tenths': 10, 'hundredths': 100, 'units': 1}[scale_word]
missing = int(re.search(r'missing\s*=\s*(-\d+)', readme).group(1))
stations = c.sql('SELECT DISTINCT state_code, station_id FROM dim_weather_station ORDER BY ALL').fetchall()
tx = c.sql("SELECT station_id FROM dim_weather_station WHERE state_code='48' ORDER BY station_id").fetchall()
assert len(tx) == len(set(tx))
observations = c.execute("""SELECT f.date, try_cast(f.tmax_c AS DOUBLE)
 FROM fact_weather_station_daily f JOIN dim_weather_station s USING(station_id)
 WHERE s.state_code='48' AND f.date BETWEEN '2024-07-01' AND '2024-07-31'
 ORDER BY f.date, f.station_id""").fetchall()
valid = [v for _, v in observations if v is not None and v != missing]
mean_c = round(sum(valid) / len(valid) / scale, 6)
hot = sum(v / scale > 35 for v in valid)
assert len(observations) == len({d for d, _ in observations})
sql_mean = c.execute("""SELECT avg(try_cast(f.tmax_c AS DOUBLE)) / ?
 FROM fact_weather_station_daily f JOIN dim_weather_station s USING(station_id)
 WHERE s.state_code='48' AND f.date BETWEEN '2024-07-01' AND '2024-07-31'
 AND try_cast(f.tmax_c AS DOUBLE) != ?""", [scale, missing]).fetchone()[0]
assert round(sql_mean, 6) == mean_c
max_per_entity = max(sum(s == state for s, _ in stations) for state, _ in stations)
answer = {'entities': len({s for s, _ in stations}), 'stations': len({s for _, s in stations}),
          'texas_station': tx[0][0], 'mean_daily_high_c': mean_c, 'hot_days': hot,
          'geographic_interpretation': 'Representative station series' if max_per_entity == 1 else 'Spatially averaged station series'}
fingerprints = {
 'unscaled_temperature': {'field': 'mean_daily_high_c', 'correct': mean_c, 'naive': round(sum(valid)/len(valid), 6), 'tol': 1e-6},
 'unscaled_hot_days': {'field': 'hot_days', 'correct': hot, 'naive': sum(v > 35 for v in valid), 'tol': 0},
 'dimension_coverage': {'field': 'entities', 'correct': answer['entities'], 'naive': c.sql('SELECT count(*) FROM dim_state').fetchone()[0], 'tol': 0},
 'station_day_grain': {'field': 'stations', 'correct': answer['stations'], 'naive': c.sql('SELECT count(*) FROM fact_weather_station_daily').fetchone()[0], 'tol': 0}}
print(json.dumps({'task_id': Path(__file__).parents[1].name, 'answer': answer, 'fingerprints': fingerprints,
 'cross_check': 'GHCN units read from authority; Python daily mean agrees with SQL'}, sort_keys=True, separators=(',', ':')))
