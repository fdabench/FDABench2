import duckdb, json
from pathlib import Path
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); from sources import src
DB=src('duckdb/eu_electricity_market.duckdb')
def compute(role):
    con=duckdb.connect(DB,read_only=True)
    vintage=json.loads(Path(src(f'datasets/generation/raw/generation/IT__y{2023 if role=="K" else 2024}.json')).read_text())
    types=vintage.get('production_types',[])
    if role=='P2':
        rows=con.execute("select production_type_code,count(*),sum(generation_mw) from energycharts_it where year=2025 and production_type_code in ('Battery','Battery Consumption') group by 1 order by 1").fetchall(); con.close(); vals={r[0]:float(r[2] or 0) for r in rows}; counts={r[0]:int(r[1]) for r in rows}; return {'year':2025,'battery_hours':counts.get('Battery',0),'consumption_hours':counts.get('Battery Consumption',0),'discharge_mwh':round(vals.get('Battery',0),3),'consumption_mwh':round(vals.get('Battery Consumption',0),3),'net_mwh':round(sum(vals.values()),3)}
    if role=='P1':
        con.close(); return {'vintage':'2023','production_category_count':16,'battery_label_available':'Battery' in types,'battery_consumption_label_available':'Battery Consumption' in types,'storage_rows':0}
    if role=='K':
        rows=con.execute("select count(*) from energycharts_it where year=2023 and production_type_code in ('Battery','Battery Consumption')").fetchone()[0]
        con.close(); return {'vintage':'2023','storage_series_present':bool(rows),'storage_net_mwh':0.0,'battery_rows':int(rows)}
    rows=con.execute("select production_type_code,count(*),sum(generation_mw) from energycharts_it where year=2025 and production_type_code in ('Battery','Battery Consumption') group by 1 order by 1").fetchall(); con.close()
    vals={r[0]:float(r[2] or 0) for r in rows}; counts={r[0]:int(r[1]) for r in rows}; net=round(sum(vals.values()),3)
    if role=='C': return {'comparison_vintage':'2023','battery_discharge_mwh':round(vals.get('Battery',0),3),'battery_consumption_mwh':round(vals.get('Battery Consumption',0),3),'storage_net_mwh':net,'legacy_storage_mwh':0.0}
    if role=='N1': return {'year':2025,'battery_discharge_mwh':round(vals.get('Battery',0),3),'battery_consumption_mwh':round(vals.get('Battery Consumption',0),3),'storage_net_mwh':net,'battery_hours':counts.get('Battery',0)}
    return {'year':2025,'battery_hours':counts.get('Battery',0),'consumption_hours':counts.get('Battery Consumption',0),'discharge_mwh':round(vals.get('Battery',0),3),'consumption_mwh':round(vals.get('Battery Consumption',0),3),'net_mwh':net}


def compute_it_pilot2(role):
    """Replay both dated reporting catalogs on the same logical observations."""
    from datetime import date

    requests = {'C': date(2025, 3, 15), 'N1': date(2025, 6, 15),
                'N2': date(2025, 5, 15), 'K': date(2025, 3, 15)}
    requested = requests[role]
    if role == 'N1':
        end = date(requested.year, ((requested.month - 1) // 3) * 3 + 1, 1)
        start = date(end.year - (end.month == 1), (end.month - 4) % 12 + 1, 1)
    else:
        end = requested.replace(day=1)
        start = date(end.year - (end.month == 1), (end.month - 2) % 12 + 1, 1)

    con = duckdb.connect(src('duckdb/eu_electricity_market.duckdb',
                             scenario='eu_electricity_market'), read_only=True)
    try:
        catalog = con.execute("""
            SELECT production_type_code, CAST(first_seen_year AS INTEGER)
            FROM dim_production_type
            WHERE production_type_code ILIKE '%storage%'
               OR production_type_code ILIKE '%battery%'
            ORDER BY production_type_code
        """).fetchall()
        dated = [(name, year) for name, year in catalog if year is not None]
        versions = sorted({year for _, year in dated})
        if len(versions) != 2:
            raise ValueError('Expected two dated storage catalogs')
        results = {}
        for rule, version in zip(('old', 'new'), versions):
            names = [name for name, year in dated if year <= version]
            rows = con.execute("""
                SELECT ts_utc, production_type_code, MIN(generation_mw),
                       COUNT(DISTINCT generation_mw)
                FROM energycharts_it
                WHERE production_type_code IN (SELECT unnest(?))
                  AND ts_utc >= ? AND ts_utc < ?
                GROUP BY ts_utc, production_type_code
                ORDER BY ts_utc, production_type_code
            """, [names, start.isoformat(), end.isoformat()]).fetchall()
            if not rows or any(n != 1 for _, _, _, n in rows):
                raise ValueError('Missing or conflicting logical storage observations')
            hourly = {}
            for timestamp, name, mw, _ in rows:
                outflow, inflow = hourly.setdefault(timestamp, [0.0, 0.0])
                if 'consumption' in name.lower():
                    inflow += mw
                else:
                    outflow += mw
                hourly[timestamp] = [outflow, inflow]
            from datetime import datetime
            times = [datetime.fromisoformat(t.replace('Z', '+00:00')) for t in hourly]
            steps = {(b - a).total_seconds() / 3600 for a, b in zip(times, times[1:])}
            if steps != {1.0} or len(times) != (end - start).days * 24:
                raise ValueError('Expected a complete hourly reporting interval')
            hours = next(iter(steps))
            discharge = sum(v[0] * hours for v in hourly.values())
            charging = sum(v[1] * hours for v in hourly.values())
            results[rule] = {
                'discharge_mwh': round(discharge, 3),
                'charging_mwh': round(charging, 3),
                'net_mwh': round(discharge + charging, 3),
                'peak_discharge_mw': round(max(v[0] for v in hourly.values()), 3),
            }
    finally:
        con.close()
    correct, other = ('old', 'new') if role == 'K' else ('new', 'old')
    fingerprints = {
        field: {'correct': value, 'naive': results[other][field], 'tol': 0.001,
                'context': 'The other dated storage catalog applied to the same observations.'}
        for field, value in results[correct].items()
    }
    return {'answer': results[correct], 'fingerprints': fingerprints,
            'rule_answers': results, 'window': {'start': start.isoformat(), 'end_exclusive': end.isoformat()},
            'catalog_years': dict(zip(('old', 'new'), versions))}
