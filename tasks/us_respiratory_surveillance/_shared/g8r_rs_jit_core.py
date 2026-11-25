import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb

DB = f'{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb'

def compute(state, year, week):
    con = duckdb.connect(DB, read_only=True)
    try:
        ili = con.execute('''SELECT issue, age_group_code, try_cast(num_ili AS DOUBLE),
                                    try_cast(num_patients AS DOUBLE), try_cast(wili AS DOUBLE)
                             FROM fact_ili_weekly
                             WHERE state_code=? AND mmwr_year=? AND mmwr_week=?
                             ORDER BY issue, age_group_code''', [state, str(year), str(week)]).fetchall()
        latest = max((r[0] for r in ili), default=None)
        latest_rows = [r for r in ili if r[0] == latest]
        def sumn(i): return sum((r[i] or 0.0) for r in latest_rows)
        ili_obj = {'all_issue_rows': len(ili), 'latest_issue_rows': len(latest_rows),
                   'age_labels': sorted({r[1] for r in latest_rows}),
                   'num_ili': round(sumn(2), 6), 'num_patients': round(sumn(3), 6),
                   'wili_mean': round(sumn(4) / len(latest_rows), 6) if latest_rows else None}
        hosp_rows = con.execute('''SELECT pathogen_code, age_group_code,
                                          try_cast(weekly_rate AS DOUBLE), try_cast(cumulative_rate AS DOUBLE), rate_type
                                   FROM fact_hospitalization_weekly
                                   WHERE state_code=? AND mmwr_year=? AND mmwr_week=?
                                   ORDER BY pathogen_code, age_group_code''', [state, year, str(week)]).fetchall()
        hosp = [{'pathogen':r[0], 'age_group':r[1], 'weekly_rate':round(float(r[2]),6) if r[2] is not None else None,
                 'cumulative_rate':round(float(r[3]),6) if r[3] is not None else None, 'rate_type':r[4]} for r in hosp_rows]
        vax_rows = con.execute('''SELECT source_id, pathogen_code, age_group_code, dose_class,
                                         try_cast(coverage_pct AS DOUBLE), season_label
                                  FROM fact_vaccination_coverage_weekly_2
                                  WHERE state_code=? AND mmwr_year=? AND mmwr_week=?
                                  ORDER BY source_id, pathogen_code, age_group_code, dose_class''', [state, year, str(week)]).fetchall()
        vax = [{'source_id':r[0], 'pathogen':r[1], 'age_group':r[2], 'dose_class':r[3],
                'coverage_pct':round(float(r[4]),6) if r[4] is not None else None, 'season_label':r[5]} for r in vax_rows]
        answer = {'latest_issue': latest, 'ili_snapshot': ili_obj, 'hospitalization': hosp, 'vaccination': vax,
                  'source_row_counts': {'ili_all_issues': len(ili), 'ili_latest_issue': len(latest_rows),
                                        'hospitalization': len(hosp_rows), 'vaccination': len(vax_rows)}}
        fps = {'ili_issue_rows': {'correct': len(ili), 'naive': len(latest_rows), 'tol': 0, 'context': 'revision history'},
               'issue_count': {'correct': len({r[0] for r in ili}), 'naive': 1 if ili else 0, 'tol': 0, 'context': 'publication issues'},
               'hospitalization_rows': {'correct': len(hosp_rows), 'naive': 1 if hosp_rows else 0, 'tol': 0, 'context': 'pathogen rows'},
               'vaccination_rows': {'correct': len(vax_rows), 'naive': 0, 'tol': 0, 'context': 'source rows'}}


        fps = {name: value for name, value in fps.items()
               if value['correct'] != value['naive']}
        checks = {'state_code': state, 'state_name': con.execute('select state_name from dim_state where state_code=?',[state]).fetchone()[0],
                  'period': f'{year}-W{week}', 'ili_rows': len(ili), 'ili_latest_rows': len(latest_rows),
                  'hospitalization_rows': len(hosp_rows), 'vaccination_rows': len(vax_rows), 'latest_issue': latest}
        return answer, fps, checks
    finally:
        con.close()
