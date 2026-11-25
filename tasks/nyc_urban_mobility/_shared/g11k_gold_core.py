"""Runtime computations for the NYC batch targets; source data is read-only."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import duckdb


def kdep_connection():
    root = Path(f'{_DATA_ROOT}/nyc_urban_mobility')
    con = duckdb.connect(str(root / 'output/duckdb/nyc_urban_mobility.duckdb'), read_only=True)
    con.execute('SET threads=1')
    return con, root


def kdep_trip_relation(root, kind, period):
    path = root / f'output/datasets/trip_event/raw/{kind}/{kind}_tripdata_{period}.parquet'
    return f"read_parquet('{path}')"


def kdep_pay(con, root, variant):
    period, license = ('2024-02', 'HV0003') if variant == 1 else ('2024-03', 'HV0005')
    rel = kdep_trip_relation(root, 'fhvhv', period)
    def calculate(metric):
        if variant == 1:
            row = con.execute(f'''SELECT count(*) FILTER (WHERE {metric}<15),
                100.0*count(*) FILTER (WHERE {metric}<15)/count(*),
                sum({metric}) FILTER (WHERE {metric}<15),
                sum(15-{metric}) FILTER (WHERE {metric}<15)
                FROM {rel} WHERE hvfhs_license_num=?''', [license]).fetchone()
            return dict(qualifying_rides=int(row[0]), qualifying_share_pct=round(row[1],6),
                        current_compensation_usd=round(row[2],2), support_budget_usd=round(row[3],2))
        row = con.execute(f'''SELECT sum({metric}+tips), avg({metric}+tips),
            100.0*sum(tips)/sum({metric}+tips), 0.05*sum({metric})
            FROM {rel} WHERE hvfhs_license_num=?''', [license]).fetchone()
        return dict(earnings_usd=round(row[0],2), earnings_per_ride_usd=round(row[1],6),
                    gratuity_share_pct=round(row[2],6), bonus_budget_usd=round(row[3],2))
    return calculate('driver_pay'), calculate('base_passenger_fare')


def kdep_bridge(con, root, variant):
    period = '2024-02' if variant == 1 else '2024-03'
    rel = kdep_trip_relation(root, 'yellow', period)
    def calculate(join):
        row = con.execute(f'''SELECT count(*),
            100.0*count(b.station_id)/count(*),
            count(*) FILTER (WHERE b.station_id IS NULL),
            coalesce(sum(total_amount) FILTER (WHERE b.station_id IS NULL),0)
            FROM {rel} t {join} JOIN bridge_zone_station b
            ON t.PULocationID=try_cast(b.locationid AS INTEGER)''').fetchone()
        return dict(reviewed_rides=int(row[0]), weather_reach_pct=round(row[1],6),
                    unavailable_rides=int(row[2]), unavailable_revenue_usd=round(row[3],2))
    return calculate('LEFT'), calculate('INNER')


def kdep_surcharge(con, root, variant):
    period = '2025-04' if variant == 1 else '2025-05'
    rel = kdep_trip_relation(root, 'yellow', period)
    def calculate(metric):
        credit = f'0.10*({metric})' if variant == 1 else f'least({metric},2.0)'
        row = con.execute(f'''SELECT count(*) FILTER (WHERE {metric}>0),
            100.0*count(*) FILTER (WHERE {metric}>0)/count(*),
            sum({credit}) FILTER (WHERE {metric}>0),
            avg({credit}) FILTER (WHERE {metric}>0) FROM {rel}''').fetchone()
        return dict(eligible_rides=int(row[0]), eligible_share_pct=round(row[1],6),
                    relief_budget_usd=round(row[2],2), relief_per_ride_usd=round(row[3],6))
    return calculate('congestion_surcharge'), calculate('(coalesce(congestion_surcharge,0)+coalesce(cbd_congestion_fee,0))')


def kdep_subway(con, root, variant):
    period, station, rate = ('2024-02', '628', 4.0) if variant == 1 else ('2024-03', '620', 6.0)
    path = root / f'output/datasets/transit_baseline/raw/mta_subway/{period}.csv'
    observed, raw = con.execute(f'''SELECT count(DISTINCT date_trunc('hour',transit_timestamp)),count(*)
        FROM read_csv_auto('{path}') WHERE station_complex_id=?''', [station]).fetchone()
    hours = con.execute("SELECT date_diff('hour',cast(? AS DATE),cast(? AS DATE)+INTERVAL '1 month')", [period+'-01',period+'-01']).fetchone()[0]
    def calculate(n):
        return dict(monitoring_cost_usd=round(n*rate,2), contingency_usd=round(n*rate*0.10,2),
                    total_budget_usd=round(n*rate*1.10,2), budget_per_calendar_day_usd=round(n*rate*1.10/(hours/24),6))
    return calculate(observed), calculate(raw)


def kdep_weather(con, root, variant):
    period, station, zone = ('2024-03','72503014732',138) if variant == 1 else ('2024-04','74486094789',132)
    path = root / f'output/datasets/weather/raw/lcd/{station}/{period}.csv'
    columns = '{'+','.join(f"'c{i}':'VARCHAR'" for i in range(125))+'}'
    weather = f'''read_csv('{path}',columns={columns},header=true,delim=',',quote='"',strict_mode=false)'''
    rel = kdep_trip_relation(root, 'yellow', period)
    def calculate(filtered):
        where = "WHERE trim(c3)='FM-15'" if filtered else ''
        row = con.execute(f'''SELECT count(*),sum(t.trip_distance),sum(t.total_amount),avg(t.total_amount)
            FROM {rel} t JOIN (SELECT date_trunc('hour',cast(c2 AS TIMESTAMP)) hr FROM {weather} {where}) w
            ON date_trunc('hour',t.tpep_pickup_datetime)=w.hr WHERE t.PULocationID=?''', [zone]).fetchone()
        return dict(supported_rides=int(row[0]), supported_miles=round(row[1],2),
                    supported_charges_usd=round(row[2],2), charge_per_ride_usd=round(row[3],6))
    return calculate(True), calculate(False)


def kdep_compute(event, variant):
    con, root = kdep_connection()
    try:
        functions = {'NYC-R1-03':kdep_pay, 'NYC-R1-04':kdep_bridge, 'NYC-R2-01':kdep_surcharge,
                     'NYC-R2-03':kdep_subway, 'NYC-R2-04':kdep_weather}
        answer, naive = functions[event](con, root, variant)
        fingerprints = {}
        for field, correct in answer.items():
            tol = 0.01 if field.endswith(('_usd','_miles')) else 0.000001
            if isinstance(correct,int): tol = 0.1
            if 'per_' in field: tol = 0.000001
            fingerprints[field] = {'correct':correct,'naive':naive[field],'tol':tol,
                'context':f'{event}, target {variant}; naive computation ignores the event definition or grain'}
        assert any(abs(v['correct']-v['naive']) > 3*v['tol'] for v in fingerprints.values())
        return answer, fingerprints
    finally:
        con.close()
