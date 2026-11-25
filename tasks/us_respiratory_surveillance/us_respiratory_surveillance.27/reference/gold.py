#!/usr/bin/env python3
import contextlib, io, json, runpy
_buf=io.StringIO()
with contextlib.redirect_stdout(_buf):
    runpy.run_path(__file__.replace('gold.py','gold_impl.py'), run_name='__main__')
obj=json.loads([x for x in _buf.getvalue().splitlines() if x.strip()][-1]); fp=obj.get('fingerprints') or {}
obj['answer']={
 'station_count': obj['answer']['station_count'],
 'represented_entity_count': fp['represented_entities']['correct'],
 'station_dimension_rows': fp['station_dimension_rows']['correct'],
 'daily_weather_rows': fp['daily_weather_rows']['correct'],
 'max_stations_per_entity': fp['max_stations_per_entity']['correct'],
 'interpretation_code': {'one_station_proxy_not_state_average':'Representative station series','multiple_stations_spatial_average':'Spatially averaged station series','stationless_entity_dimension':'Geographic listing without station observations'}[obj['answer']['interpretation_code']]}
print(json.dumps(obj, sort_keys=True, separators=(',',':')))
