"""January operator-week accessibility portfolio, independently reconciled."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from fractions import Fraction
from pathlib import Path
import duckdb

TASK_ID = 'nyc_urban_mobility.g8f_nyc-r2-07_far'
SCENARIO = Path(f'{_DATA_ROOT}/nyc_urban_mobility')
old = os.getcwd()
os.chdir(SCENARIO)
try:
    c = duckdb.connect('output/duckdb/nyc_urban_mobility.duckdb', read_only=True)
    c.execute('SET threads=2')
    p = 'output/datasets/trip_event/raw/fhvhv/fhvhv_tripdata_2025-01.parquet'
    assert c.execute('SELECT count(*)=count(DISTINCT hvfhs_license_num) FROM dim_hvfhs_operator').fetchone()[0]
    raw = c.execute("""
        SELECT o.operator_name, o.operator_status,
               date_trunc('week', t.pickup_datetime)::DATE,
               count(*),
               count(*) FILTER (WHERE t.wav_match_flag='Y'),
               count(*) FILTER (WHERE t.wav_request_flag='Y'),
               count(*) FILTER (WHERE t.wav_match_flag='Y' AND coalesce(t.wav_request_flag,'N')<>'Y'),
               count(*) FILTER (WHERE t.wav_match_flag='Y' AND t.wav_request_flag='Y')
        FROM read_parquet(?) t
        LEFT JOIN dim_hvfhs_operator o ON t.hvfhs_license_num=o.hvfhs_license_num
        GROUP BY 1,2,3 ORDER BY 1,3
    """, [p]).fetchall()
    weeks = []
    for operator, status, week, total, completed, requested, unanticipated, anticipated in raw:
        assert operator is not None and week is not None
        assert completed == unanticipated + anticipated
        weeks.append(dict(operator_name=operator, operator_status=status, week_start=str(week),
                          total_trips=total, completed_accessible_rows=completed,
                          advance_indication_rows=requested, unanticipated_accessible_rows=unanticipated,
                          anticipated_accessible_rows=anticipated,
                          completed_service_rate=round(completed / total, 6),
                          unanticipated_rate=round(unanticipated / completed, 6) if completed else 0.0))
    total = sum(x['total_trips'] for x in weeks)
    completed = sum(x['completed_accessible_rows'] for x in weeks)
    requested = sum(x['advance_indication_rows'] for x in weeks)
    unanticipated = sum(x['unanticipated_accessible_rows'] for x in weeks)
    cells = c.execute('SELECT wav_request_flag,wav_match_flag,count(*) FROM read_parquet(?) GROUP BY 1,2', [p]).fetchall()
    assert {flag for req, match, _ in cells for flag in (req, match)} <= {'Y', 'N'}
    assert (total, completed, requested, unanticipated) == (
        sum(n for _, _, n in cells), sum(n for _, match, n in cells if match == 'Y'),
        sum(n for req, _, n in cells if req == 'Y'),
        sum(n for req, match, n in cells if req == 'N' and match == 'Y'))
    worst = min(weeks, key=lambda x: (
        -Fraction(x['unanticipated_accessible_rows'], x['completed_accessible_rows'])
        if x['completed_accessible_rows'] else Fraction(0), x['operator_name'], x['week_start']))
    answer = dict(operator_weekly=weeks, operator_count=len({x['operator_name'] for x in weeks}),
                  week_count=len({x['week_start'] for x in weeks}), total_trip_rows=total,
                  completed_accessible_rows=completed, advance_indication_rows=requested,
                  unanticipated_accessible_rows=unanticipated,
                  completed_service_rate=round(completed / total, 6),
                  worst_operator_week=worst['operator_name'] + ' ' + worst['week_start'],
                  worst_unanticipated_rate=worst['unanticipated_rate'])
    request_only = sum(n for req, match, n in cells if req == 'Y' and match == 'N')
    fingerprints = {
        'completed_accessible_rows': dict(correct=completed, naive=requested, tol=0, context='match semantics'),
        'unanticipated_accessible_rows': dict(correct=unanticipated, naive=request_only, tol=0, context='request-only substituted for match without request'),
        'operator_count': dict(correct=answer['operator_count'], naive=1, tol=0, context='operator dimension'),
        'week_count': dict(correct=answer['week_count'], naive=1, tol=0, context='weekly portfolio'),
        'worst_unanticipated_rate': dict(correct=answer['worst_unanticipated_rate'],
                                       naive=round(worst['unanticipated_accessible_rows']/worst['total_trips'], 6),
                                       tol=1e-6, context='all-trip denominator substituted for accessible-trip denominator'),
    }
    print(json.dumps(dict(task_id=TASK_ID, answer=answer, fingerprints=fingerprints),
                     sort_keys=True, separators=(',', ':')))
finally:
    if 'c' in locals():
        c.close()
    os.chdir(old)
