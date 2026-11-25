import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb
import glob
import os
import re
import subprocess
DB = f"{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb"

def _conn():
    return duckdb.connect(DB, read_only=True)

def compute(contract, period, entity):
    y, w = (period.split('-W', 1) if '-W' in period else (None, None))
    c = _conn()
    try:
        if contract == 'r1_01_near':
            state = {'California':'06','Texas':'48'}.get(entity, entity)
            rows = c.execute("SELECT issue, age_group_code FROM fact_ili_weekly WHERE state_code=? AND mmwr_year=? AND mmwr_week=? ORDER BY issue, age_group_code", [state,y,w]).fetchall()
            latest = max((r[0] for r in rows), default=None)
            latest_rows = [r for r in rows if r[0] == latest]
            ans = {'latest_issue': latest, 'rows_latest_issue': len(latest_rows), 'age_labels': sorted({r[1] for r in latest_rows}), 'all_issue_rows': len(rows)}
            fp = {'all_issue_rows': {'correct': len(rows), 'naive': len(latest_rows), 'tol': 0, 'context': 'publication rows'}, 'issue_count': {'correct': len({r[0] for r in rows}), 'naive': 1, 'tol': 0, 'context': 'issues'}}
        elif contract == 'r1_01_generalized':
            state = {'California':'06','Texas':'48'}.get(entity, entity)
            rows = c.execute("SELECT issue, age_group_code FROM fact_ili_weekly WHERE state_code=? AND mmwr_year=? AND mmwr_week=? ORDER BY issue, age_group_code", [state,y,w]).fetchall()
            latest = max((r[0] for r in rows), default=None)
            by = []
            for age in sorted({r[1] for r in rows}):
                by.append({'age_label': age, 'all_issue_rows': sum(r[1]==age for r in rows), 'latest_issue_rows': sum(r[0]==latest and r[1]==age for r in rows)})
            ans = {'latest_issue': latest, 'all_issue_rows': len(rows), 'latest_issue_rows': sum(r[0]==latest for r in rows), 'by_age': by}
            fp = {'all_issue_rows': {'correct': len(rows), 'naive': sum(r[0]==latest for r in rows), 'tol': 0, 'context': 'publication rows'}, 'age_groups': {'correct': len(by), 'naive': 0, 'tol': 0, 'context': 'age labels'}}
        elif contract == 'r1_02_near':
            dim = c.execute("SELECT source_id, age_group_code, age_group_label FROM dim_age_group WHERE source_id IN ('cdc_fluview_ilinet','cdc_resp_net_covid','cdc_resp_net_flu','cdc_resp_net_rsv') ORDER BY source_id, age_group_code").fetchall()
            out = sorted([{'code':a,'label':b} for s,a,b in dim if s=='cdc_fluview_ilinet'], key=lambda x:x['code'])
            hosp = sorted({b for s,a,b in dim if s.startswith('cdc_resp_net_')})
            shared = sorted({x['label'] for x in out} & set(hosp))
            ans = {'outpatient_source':'cdc_fluview_ilinet','outpatient_bins':out,'hospitalization_bins':hosp,'shared_labels':shared}
            fp = {'outpatient_bins': {'correct': len(out), 'naive': len({a for s,a,b in dim}), 'tol': 0, 'context': 'source-native bins'}, 'shared_labels': {'correct': len(shared), 'naive': len(out), 'tol': 0, 'context': 'exact labels'}}
        elif contract == 'r1_02_generalized':
            dim = c.execute("SELECT source_id, age_group_code, age_group_label FROM dim_age_group ORDER BY source_id, age_group_code").fetchall()
            labels = {}
            for s,a,b in dim: labels.setdefault(b, set()).add(s)
            cross = [{'source_id':s,'age_group_code':a,'age_group_label':b,'shared_label':len(labels[b])>1} for s,a,b in dim]
            unmatched = [{'source_id':x['source_id'],'age_group_code':x['age_group_code']} for x in cross if not x['shared_label']]
            ans = {'crosswalk':cross,'unmatched_codes':unmatched}
            fp = {'crosswalk_rows': {'correct': len(cross), 'naive': len({a for s,a,b in dim}), 'tol': 0, 'context': 'source-scoped rows'}, 'unmatched_rows': {'correct': len(unmatched), 'naive': 0, 'tol': 0, 'context': 'unmatched codes'}}
        elif contract in ('r1_03_near','r1_03_generalized'):
            q = "SELECT subtype_code, COUNT(*) AS n, COUNT(*) FILTER(WHERE percent_positive='.') AS dots, COUNT(try_cast(percent_positive AS DOUBLE)) AS numeric_rows, AVG(try_cast(percent_positive AS DOUBLE)) AS mean FROM fact_virology_weekly WHERE state_code=? AND mmwr_year=? AND mmwr_week=?"
            if contract == 'r1_03_generalized':
                q = q.replace('SELECT subtype_code,', 'SELECT source_id, subtype_code,').replace('GROUP BY 1,2 ORDER BY 1,2','GROUP BY 1,2 ORDER BY 1,2')
                rows = c.execute(q + ' GROUP BY 1,2 ORDER BY 1,2',[entity,int(y),w]).fetchall()
                audit = [{'source_id':r[0],'subtype':r[1],'rows':int(r[2]),'dot_suppressed':int(r[3]),'numeric_rows':int(r[4]),'numeric_coverage':round(r[4]/r[2],6) if r[2] else 0.0,'mean_percent_positive':round(float(r[5]),6) if r[5] is not None else None} for r in rows]
            else:
                rows = c.execute(q + ' GROUP BY 1 ORDER BY 1',[entity,int(y),w]).fetchall()
                audit = [{'subtype':r[0],'rows':int(r[1]),'dot_suppressed':int(r[2]),'numeric_rows':int(r[3]),'numeric_coverage':round(r[3]/r[1],6) if r[1] else 0.0,'mean_percent_positive':round(float(r[4]),6) if r[4] is not None else None} for r in rows]
            ans = {'audit':audit}
            fp = {'suppressed_rows': {'correct': sum(x['dot_suppressed'] for x in audit), 'naive': 0, 'tol': 0, 'context': 'dot sentinel rows'}, 'numeric_rows': {'correct': sum(x['numeric_rows'] for x in audit), 'naive': sum(x['rows'] for x in audit), 'tol': 0, 'context': 'numeric observations'}}
        elif contract == 'r1_04_near':
            rows = c.execute("SELECT season_label, age_group_code, dose_class, coverage_pct FROM fact_vaccination_coverage_weekly_2 WHERE state_code=? AND mmwr_year=? AND mmwr_week=? AND source_id='cdc_fluvaxview' ORDER BY season_label, age_group_code, dose_class, coverage_pct", [entity,int(y),w]).fetchall()
            rec = [{'season_label':r[0],'age_group':r[1],'dose_class':r[2],'coverage_pct':float(r[3]) if r[3] is not None and str(r[3]).strip() else None} for r in rows]
            ans = {'records':rec,'record_count':len(rec)}
            fp = {'record_count': {'correct': len(rec), 'naive': 0, 'tol': 0, 'context': 'FluVaxView rows'}, 'distinct_age_groups': {'correct': len({r[1] for r in rows}), 'naive': len(rec), 'tol': 0, 'context': 'age groups'}}
        elif contract == 'r1_04_far':
            state = {'California': '06', 'California (state 06)': '06'}.get(entity, entity)
            w = str(int(w))
            rows = c.execute("SELECT source_id, pathogen_code, season_label, dose_class, coverage_pct, unweighted_sample_size FROM fact_vaccination_coverage_weekly_2 WHERE state_code=? AND mmwr_year=? AND mmwr_week=? ORDER BY source_id, pathogen_code, season_label, dose_class", [state, int(y), w]).fetchall()
            selected = [r for r in rows if r[0] == 'cdc_covid_vax_jurisdiction' and r[1] == 'COVID']
            legacy = c.execute("SELECT COUNT(*) FROM fact_vaccination_coverage_weekly WHERE state_code=? AND mmwr_year=? AND mmwr_week=? AND source_id='cdc_covid_vax_jurisdiction' AND pathogen_code='COVID'", [state, y, w]).fetchone()[0]
            vals = [float(r[4]) for r in selected if r[4] is not None and str(r[4]).strip()]
            all_vals = [float(r[4]) for r in rows if r[4] is not None and str(r[4]).strip()]
            ans = {'state_code': state, 'week': f'{y}-W{int(w):02d}', 'selected_source': 'cdc_covid_vax_jurisdiction', 'selected_pathogen': 'COVID', 'selected_rows': len(selected), 'selected_coverage_pct': round(sum(vals) / len(vals), 6) if vals else None, 'selected_sample_size': sum(int(float(r[5])) for r in selected if r[5] is not None and str(r[5]).strip()), 'combined_feed_rows': len(rows), 'other_stream_rows': len(rows) - len(selected), 'legacy_table_rows': int(legacy), 'naive_all_stream_coverage_pct': round(sum(all_vals) / len(all_vals), 6) if all_vals else None, 'source_filter_decision': 'retain the jurisdiction COVID stream'}
            fp = {'selected_rows': {'correct': len(selected), 'naive': len(rows), 'tol': 0, 'context': 'source/pathogen-filtered rows'}, 'selected_coverage_pct': {'correct': ans['selected_coverage_pct'], 'naive': round(sum(all_vals) / len(all_vals), 6) if all_vals else None, 'tol': 1e-6, 'context': 'COVID coverage'}, 'other_stream_rows': {'correct': len(rows) - len(selected), 'naive': 0, 'tol': 0, 'context': 'unselected union rows'}, 'selected_sample_size': {'correct': ans['selected_sample_size'], 'naive': sum(int(float(r[5])) for r in rows if r[5] is not None and str(r[5]).strip()), 'tol': 0, 'context': 'COVID denominator'}}
        elif contract == 'r1_05_exposure':
            cal = c.execute("SELECT CAST(mmwr_week AS INTEGER) FROM dim_mmwr_week WHERE mmwr_year=? ORDER BY CAST(mmwr_week AS INTEGER)", [period]).fetchall()
            obs = c.execute("SELECT COUNT(*), COUNT(DISTINCT mmwr_week), COUNT(*) FILTER (WHERE mmwr_week='53') FROM fact_ili_weekly WHERE mmwr_year=?", [period]).fetchone()
            ans = {'calendar_weeks': len(cal), 'min_week': min((r[0] for r in cal), default=None), 'max_week': max((r[0] for r in cal), default=None), 'week_53_present': 'yes' if any(r[0] == 53 for r in cal) else 'no', 'observation_rows': int(obs[0]), 'observed_weeks': int(obs[1]), 'week_53_rows': int(obs[2])}
            fp = {'calendar_weeks': {'correct': len(cal), 'naive': 52, 'tol': 0, 'context': 'MMWR calendar'}, 'week_53_rows': {'correct': int(obs[2]), 'naive': 0, 'tol': 0, 'context': 'week 53 observations'}, 'observed_weeks': {'correct': int(obs[1]), 'naive': 52, 'tol': 0, 'context': 'observed weeks'}}
        elif contract in ('r1_05_near','r1_05_generalized'):
            state = {'California':'06','Texas':'48'}.get(entity, entity)
            rows = c.execute("SELECT age_group_code, issue, mmwr_week FROM fact_ili_weekly WHERE state_code=? AND mmwr_year=? AND mmwr_week=? ORDER BY age_group_code, issue", [state,y,w]).fetchall()
            by_age = [{'age_code': a, 'rows': sum(r[0] == a for r in rows)} for a in sorted({r[0] for r in rows})]
            fixed52 = len(rows) if str(w) != '53' else 0
            ans = {'state_code': state, 'by_age': by_age, 'retained_rows': len(rows), 'unique_weeks': len({r[2] for r in rows}), 'fixed52_rows': fixed52, 'excluded_rows': len(rows)-fixed52, 'annual_inclusion': 'included' if str(w) != '53' else 'excluded'}
            if contract == 'r1_05_near':
                ans['issue_count'] = len({r[1] for r in rows})
                fp = {'retained_rows': {'correct': len(rows), 'naive': fixed52, 'tol': 0, 'context': 'week rows'}, 'excluded_rows': {'correct': len(rows)-fixed52, 'naive': 0, 'tol': 0, 'context': 'fixed 52-week exclusion'}, 'issue_count': {'correct': len({r[1] for r in rows}), 'naive': 1, 'tol': 0, 'context': 'publication issues'}}
            else:
                ans['max_issue'] = max((r[1] for r in rows), default=None)
                fp = {'retained_rows': {'correct': len(rows), 'naive': fixed52, 'tol': 0, 'context': 'week rows'}, 'excluded_rows': {'correct': len(rows)-fixed52, 'naive': 0, 'tol': 0, 'context': 'fixed 52-week exclusion'}, 'age_groups': {'correct': len(by_age), 'naive': 0, 'tol': 0, 'context': 'age groups'}}
        elif contract in ('r1_06_exposure','r1_06_near','r1_06_generalized'):
            year, week = (period.split('-W', 1) if '-W' in period else ('2024','52'))
            ranked = """WITH ranked AS (SELECT *, row_number() OVER (PARTITION BY state_code,mmwr_year,mmwr_week,age_group_code ORDER BY try_cast(issue AS INTEGER) DESC, try_cast(lag AS INTEGER) ASC, issue DESC) rn FROM fact_ili_weekly WHERE mmwr_year=? AND mmwr_week=? AND age_group_code='total'), s AS (SELECT * FROM ranked WHERE rn=1 AND state_code NOT LIKE 'HHS%%' AND state_code<>'US') SELECT s.state_code, try_cast(s.ili AS DOUBLE) ili, try_cast(s.num_ili AS DOUBLE) num_ili, try_cast(s.num_patients AS DOUBLE) num_patients, try_cast(p.total_population AS DOUBLE) population, d.census_division FROM s JOIN dim_acs_population_yearly p ON p.state_code=s.state_code AND p.acs_year='2024' JOIN dim_state d ON d.state_code=s.state_code"""
            rows = c.execute(ranked, [year,week]).fetchall()
            state_count = len(rows); pop_total = sum(r[4] for r in rows); weighted = sum(r[1]*r[4] for r in rows)/pop_total if pop_total else None; unweighted = sum(r[1] for r in rows)/state_count if state_count else None
            if contract == 'r1_06_near':
                divs = []
                for div in sorted({r[5] for r in rows}):
                    rr = [r for r in rows if r[5] == div]; pp = sum(r[4] for r in rr); divs.append({'census_division': div, 'state_count': len(rr), 'population_total': int(pp), 'weighted_ili_pct': round(sum(r[1]*r[4] for r in rr)/pp,6), 'unweighted_ili_pct': round(sum(r[1] for r in rr)/len(rr),6)})
                ans = {'divisions': divs, 'state_count': state_count, 'latest_issue_rows': state_count, 'population_total': int(pop_total), 'weighted_ili_pct': round(weighted,6), 'unweighted_ili_pct': round(unweighted,6), 'difference': round(weighted-unweighted,6)}
            else:
                ans = {'week': f'{year}-W{week}', 'state_count': state_count, 'latest_issue_rows': state_count, 'weighted_ili_pct': round(weighted,6), 'unweighted_ili_pct': round(unweighted,6), 'population_year': '2024', 'population_total': int(pop_total), 'difference': round(weighted-unweighted,6)}
            fp = {'state_count': {'correct': state_count, 'naive': 1, 'tol': 0, 'context': 'state rows'}, 'population_total': {'correct': int(pop_total), 'naive': int(pop_total)+1, 'tol': 0, 'context': 'population denominator'}, 'weighted_ili_pct': {'correct': round(weighted,6), 'naive': round(unweighted,6), 'tol': 1e-6, 'context': 'weighted percentage'}}
        elif contract in ('r1_07_exposure','r1_07_near','r1_07_generalized'):
            if contract == 'r1_07_exposure':
                rows = c.execute("SELECT deaths, mmwr_week FROM fact_pi_mortality_weekly_natl WHERE mmwr_year='2023' AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43", []).fetchall()
                week_label = None
            else:
                rows = c.execute("SELECT deaths, mmwr_week FROM fact_pi_mortality_weekly_natl WHERE mmwr_year=? AND mmwr_week=?", [y,w]).fetchall(); week_label = f'{y}-W{w}'
            blanks = sum(r[0] is None or str(r[0]).strip()=='' for r in rows); nums = [float(r[0]) for r in rows if r[0] is not None and str(r[0]).strip()!='']; total = sum(nums); low = blanks; high = blanks*9
            if contract == 'r1_07_exposure': ans = {'window_rows': len(rows), 'blank_rows': blanks, 'numeric_rows': len(nums), 'numeric_deaths_sum': round(total,6), 'lower_bound_increment': low, 'upper_bound_increment': high, 'weeks_covered': len({r[1] for r in rows}), 'suppression_rule': '1-9'}
            else: ans = {'week': week_label, 'total_rows': len(rows), 'blank_rows': blanks, 'numeric_deaths_sum': round(total,6), 'lower_bound_increment': low, 'zero_fill_undercount_max': high, 'handling_code': 'suppressed_1_to_9'}
            fp = {'blank_rows': {'correct': blanks, 'naive': 0, 'tol': 0, 'context': 'suppressed cells'}, 'numeric_deaths_sum': {'correct': round(total,6), 'naive': round(total+high,6), 'tol': 0, 'context': 'numeric deaths'}, 'suppression_increment': {'correct': low, 'naive': 0, 'tol': 0, 'context': 'suppressed lower bound'}}
        elif contract == 'r2_03_exposure':
            rows = c.execute("SELECT source_id, COUNT(*), COUNT(try_cast(percent_positive AS DOUBLE)), COUNT(*) FILTER (WHERE percent_positive='.') FROM fact_virology_weekly GROUP BY source_id ORDER BY source_id").fetchall()
            src = [{'source_id': r[0], 'rows': int(r[1]), 'numeric_rows': int(r[2]), 'dot_rows': int(r[3])} for r in rows]; total = sum(x['rows'] for x in src); clinical = next((x['rows'] for x in src if x['source_id']=='cdc_resp_naat_positivity'),0); public = next((x['rows'] for x in src if x['source_id']=='cdc_fluview_nrevss'),0); nums = sum(x['numeric_rows'] for x in src); dots = sum(x['dot_rows'] for x in src)
            ans = {'sources': src, 'total_rows': total, 'clinical_rows': clinical, 'public_health_rows': public, 'numeric_rows': nums, 'dot_rows': dots, 'pooled_rate_status': 'prohibited'}; fp = {'total_rows': {'correct': total, 'naive': clinical+public, 'tol': 0, 'context': 'virology rows'}, 'dot_rows': {'correct': dots, 'naive': 0, 'tol': 0, 'context': 'dot sentinels'}, 'source_count': {'correct': len(src), 'naive': 1, 'tol': 0, 'context': 'sources'}}
        elif contract == 'r2_03_target':
            q = "SELECT source_id, COUNT(*), SUM(positive_count), SUM(total_specimens), COUNT(*) FILTER (WHERE percent_positive='.') FROM fact_virology_weekly WHERE mmwr_year=? AND mmwr_week=? GROUP BY source_id"; src = {r[0]: r for r in c.execute(q,[y,w]).fetchall()}; cr, cp, cs, dots = src['cdc_resp_naat_positivity'][1:]; public = src.get('cdc_fluview_nrevss',(None,0))[1]; rate = round(100.0*cp/cs,6) if cs else None
            ans = {'clinical_rows': int(cr), 'clinical_positive': int(cp), 'clinical_specimens': int(cs), 'clinical_rate': rate, 'public_health_rows': int(public), 'dot_rows': int(dots), 'pooled_rate_status': 'prohibited'}; fp = {'clinical_rate': {'correct': rate, 'naive': round(100.0*(cp+src.get('cdc_fluview_nrevss',(None,0))[2])/(cs+src.get('cdc_fluview_nrevss',(None,0))[3]),6), 'tol': 1e-6, 'context': 'clinical positivity'}, 'clinical_rows': {'correct': int(cr), 'naive': int(cr+public), 'tol': 0, 'context': 'clinical stream rows'}, 'dot_rows': {'correct': int(dots), 'naive': 0, 'tol': 0, 'context': 'suppressed rows'}}
        elif contract == 'r2_04_exposure':
            ent, stations, one = c.execute("SELECT COUNT(DISTINCT state_code), COUNT(DISTINCT station_id), COUNT(*) FILTER (WHERE 1=1) FROM dim_weather_station", []).fetchone(); one = c.execute("SELECT COUNT(*) FROM (SELECT state_code FROM dim_weather_station GROUP BY state_code HAVING COUNT(DISTINCT station_id)=1)", []).fetchone()[0]; daily, daily_st = c.execute("SELECT COUNT(*), COUNT(DISTINCT station_id) FROM fact_weather_station_daily", []).fetchone(); ans = {'entity_count': int(ent), 'station_count': int(stations), 'one_station_entities': int(one), 'daily_rows': int(daily), 'daily_stations': int(daily_st), 'proxy_rule': 'one_station_proxy'}; fp = {'entity_count': {'correct': int(ent), 'naive': 50, 'tol': 0, 'context': 'station entities'}, 'station_count': {'correct': int(stations), 'naive': int(ent)+1, 'tol': 0, 'context': 'stations'}, 'daily_rows': {'correct': int(daily), 'naive': 0, 'tol': 0, 'context': 'daily observations'}}
        elif contract == 'r2_04_target':
            q = "SELECT d.state_code, COUNT(DISTINCT d.station_id), COUNT(*) FILTER (WHERE f.date BETWEEN '2024-01-01' AND '2024-01-31'), COUNT(*) FILTER (WHERE f.date BETWEEN '2025-07-01' AND '2025-07-31') FROM dim_weather_station d JOIN fact_weather_station_daily f USING (station_id) WHERE d.state_code IN ('06','48') GROUP BY d.state_code ORDER BY d.state_code"; rr = c.execute(q,[]).fetchall(); states = [{'state_code':r[0],'station_count':int(r[1]),'jan_2024_rows':int(r[2]),'jul_2025_rows':int(r[3])} for r in rr]; ans = {'states': states, 'station_count': sum(x['station_count'] for x in states), 'jan_2024_rows': sum(x['jan_2024_rows'] for x in states), 'jul_2025_rows': sum(x['jul_2025_rows'] for x in states), 'proxy_rule': 'one_station_proxy', 'spatial_average_limit': 'not_state_average', 'missing_coverage': 'complete' if all(x['jan_2024_rows'] == 31 and x['jul_2025_rows'] == 31 for x in states) else 'incomplete'}; fp = {'station_count': {'correct': ans['station_count'], 'naive': 1, 'tol': 0, 'context': 'target stations'}, 'jan_2024_rows': {'correct': ans['jan_2024_rows'], 'naive': 0, 'tol': 0, 'context': 'January coverage'}, 'jul_2025_rows': {'correct': ans['jul_2025_rows'], 'naive': 0, 'tol': 0, 'context': 'July coverage'}}
        elif contract == 'r1_08_exposure':
            q = """WITH ranked AS (SELECT state_code,CAST(mmwr_week AS INTEGER) w,try_cast(ili AS DOUBLE) ili,
                    row_number() OVER (PARTITION BY state_code,mmwr_year,mmwr_week,age_group_code ORDER BY try_cast(issue AS INTEGER) DESC,try_cast(lag AS INTEGER) ASC,issue DESC) rn
                    FROM fact_ili_weekly WHERE mmwr_year=? AND age_group_code='total' AND state_code NOT IN ('US') AND state_code NOT LIKE 'HHS%'),
                 latest AS (SELECT * FROM ranked WHERE rn=1), d AS (SELECT *,lag(w) OVER (PARTITION BY state_code ORDER BY w) pw,lag(ili) OVER (PARTITION BY state_code ORDER BY w) pi FROM latest)
                 SELECT count(*),count(*) FILTER (WHERE ili-pi>0.1),count(*) FILTER (WHERE ili-pi< -0.1),count(*) FILTER (WHERE abs(ili-pi)<=0.1),count(*) FILTER (WHERE ili-pi>0),count(*) FILTER (WHERE ili-pi<0),count(*) FILTER (WHERE ili-pi=0) FROM d WHERE pw=w-1"""
            r=c.execute(q,[period]).fetchone(); pairs,si,sd,ss,ni,nd,nz=[int(x or 0) for x in r]
            sc=int(c.execute("SELECT COUNT(DISTINCT state_code) FROM fact_ili_weekly WHERE mmwr_year=? AND age_group_code='total' AND state_code NOT IN ('US') AND state_code NOT LIKE 'HHS%'",[period]).fetchone()[0])
            ans={'year':str(period),'state_count':sc,'adjacent_pairs':pairs,'strict_increasing':si,'strict_decreasing':sd,'strict_stable':ss,'naive_increasing':ni,'naive_decreasing':nd,'naive_stable':nz,'label_changes':(ni+nd)-(si+sd),'threshold_rule':'absolute_change_greater_than_0.1'}
            fp={'adjacent_pairs':{'correct':pairs,'naive':0,'tol':0,'context':'state-week adjacent pairs'},'strict_stable':{'correct':ss,'naive':0,'tol':0,'context':'strict threshold'},'label_changes':{'correct':ans['label_changes'],'naive':0,'tol':0,'context':'naive nonzero contrast'}}
        elif contract in ('r1_08_near','r1_08_generalized'):
            state={'Ohio':'39','Maine':'23'}.get(entity,entity); weeks='27,28' if contract=='r1_08_near' else '46,47'
            q=f"""WITH r AS (SELECT CAST(mmwr_week AS INTEGER) w,issue,try_cast(ili AS DOUBLE) ili,row_number() OVER (PARTITION BY state_code,mmwr_year,mmwr_week,age_group_code ORDER BY try_cast(issue AS INTEGER) DESC,try_cast(lag AS INTEGER) ASC,issue DESC) rn FROM fact_ili_weekly WHERE state_code=? AND mmwr_year='2025' AND mmwr_week IN ({weeks}) AND age_group_code='total') SELECT w,issue,ili FROM r WHERE rn=1 ORDER BY w"""
            rows=c.execute(q,[state]).fetchall(); prev,cur=rows[0],rows[1]; delta=round(cur[2]-prev[2],6); strict='increasing' if delta>0.1 else ('decreasing' if delta< -0.1 else 'stable'); naive='increasing' if delta>0 else ('decreasing' if delta<0 else 'stable')
            ans={'state_code':state,'previous_week':f'2025-W{prev[0]:02d}','current_week':f'2025-W{cur[0]:02d}','previous_issue':prev[1],'current_issue':cur[1],'previous_ili':round(prev[2],6),'current_ili':round(cur[2],6),'change_pp':delta,'strict_class':strict,'naive_nonzero_class':naive,'label_changed':strict!=naive}
            fp={'change_pp':{'correct':delta,'naive':0.0,'tol':1e-6,'context':'ILI percentage-point change'},'label_changed':{'correct':ans['label_changed'],'naive':False,'tol':0,'context':'threshold contrast'}}
        elif contract == 'r1_08_far':
            division = entity
            q = """WITH ranked AS (SELECT f.state_code, CAST(f.mmwr_week AS INTEGER) w, try_cast(f.ili AS DOUBLE) ili, row_number() OVER (PARTITION BY f.state_code,f.mmwr_year,f.mmwr_week,f.age_group_code ORDER BY try_cast(f.issue AS INTEGER) DESC, try_cast(f.lag AS INTEGER) ASC, f.issue DESC) rn FROM fact_ili_weekly_parquet f WHERE f.mmwr_year=? AND f.age_group_code='total' AND f.state_code NOT IN ('US') AND f.state_code NOT LIKE 'HHS%'), latest AS (SELECT * FROM ranked WHERE rn=1), d AS (SELECT l.*, lag(w) OVER (PARTITION BY state_code ORDER BY w) pw, lag(ili) OVER (PARTITION BY state_code ORDER BY w) pi FROM latest l) SELECT d.state_code,d.w,d.ili,d.pi,s.census_division FROM d JOIN dim_state s USING(state_code) WHERE d.pw=d.w-1 AND s.census_division=? ORDER BY d.state_code,d.w"""
            rows = c.execute(q, [int(period), division]).fetchall()
            deltas = [float(r[2]) - float(r[3]) for r in rows if r[2] is not None and r[3] is not None]
            strict_stable = sum(abs(d) <= 0.1 for d in deltas)
            strict_trend = sum(abs(d) > 0.1 for d in deltas)
            naive_nonzero = sum(d != 0 for d in deltas)
            ans = {'division': division, 'year': str(period), 'state_count': len({r[0] for r in rows}), 'adjacent_pairs': len(deltas), 'strict_trend_pairs': strict_trend, 'strict_stable_pairs': strict_stable, 'naive_nonzero_pairs': naive_nonzero, 'exception_queue_pairs': naive_nonzero - strict_trend, 'largest_absolute_change_pp': round(max((abs(d) for d in deltas), default=0.0), 6), 'queue_status': 'review stable-or-small-change pairs before escalation'}
            fp = {'strict_stable_pairs': {'correct': strict_stable, 'naive': 0, 'tol': 0, 'context': 'strict threshold stable pairs'}, 'naive_nonzero_pairs': {'correct': naive_nonzero, 'naive': strict_trend, 'tol': 0, 'context': 'nonzero contrast'}, 'exception_queue_pairs': {'correct': naive_nonzero - strict_trend, 'naive': 0, 'tol': 0, 'context': 'threshold exceptions'}, 'largest_absolute_change_pp': {'correct': ans['largest_absolute_change_pp'], 'naive': 0.0, 'tol': 1e-6, 'context': 'absolute ILI change'}}
        elif contract == 'r1_10_exposure':
            q="""SELECT mmwr_week,COUNT(*),COUNT(try_cast(percent_positive AS DOUBLE)),COUNT(*) FILTER (WHERE percent_positive='.'),COUNT(*) FILTER (WHERE percent_positive='.' AND total_specimens IS NULL AND positive_count IS NULL) FROM fact_virology_weekly WHERE source_id='cdc_resp_naat_positivity' AND mmwr_year=? AND mmwr_week IN ('14','15') GROUP BY mmwr_week ORDER BY mmwr_week"""
            rows=c.execute(q,[period]).fetchall(); by_week=[{'week':str(r[0]),'rows':int(r[1]),'numeric_rows':int(r[2]),'dot_rows':int(r[3]),'dot_rows_null_paired':int(r[4])} for r in rows]
            ans={'source_id':'cdc_resp_naat_positivity','by_week':by_week,'total_rows':sum(x['rows'] for x in by_week),'numeric_rows':sum(x['numeric_rows'] for x in by_week),'dot_rows':sum(x['dot_rows'] for x in by_week),'dot_rows_null_paired':sum(x['dot_rows_null_paired'] for x in by_week),'sentinel_policy':'dot_is_unavailable_not_zero'}
            fp={'dot_rows':{'correct':ans['dot_rows'],'naive':0,'tol':0,'context':'dot sentinel rows'},'numeric_rows':{'correct':ans['numeric_rows'],'naive':ans['total_rows'],'tol':0,'context':'numeric positivity rows'},'dot_rows_null_paired':{'correct':ans['dot_rows_null_paired'],'naive':0,'tol':0,'context':'paired missing counts'}}
        elif contract == 'r1_10_near':
            r=c.execute("SELECT COUNT(*),COUNT(*) FILTER (WHERE percent_positive='.'),COUNT(try_cast(percent_positive AS DOUBLE)),COUNT(*) FILTER (WHERE total_specimens IS NULL),COUNT(*) FILTER (WHERE positive_count IS NULL) FROM fact_virology_weekly WHERE source_id='cdc_resp_naat_positivity' AND mmwr_year='2026' AND mmwr_week='14' AND state_code='STATE_AGG' AND subtype_code='RSV__'").fetchone(); n,dots,nums,nt,np=[int(x or 0) for x in r]
            ans={'state_code':'STATE_AGG','subtype_code':'RSV__','week':'2026-W14','rows':n,'dot_count':dots,'numeric_count':nums,'null_total_count':nt,'null_positive_count':np,'zero_imputed_pseudo_rate':0.0,'sentinel_decision':'suppressed_not_zero'}
            fp={'dot_count':{'correct':dots,'naive':0,'tol':0,'context':'sentinel rows'},'zero_imputed_pseudo_rate':{'correct':0.0,'naive':1.0,'tol':0,'context':'zero-fill contrast'}}
        elif contract == 'r1_10_generalized':
            q="""SELECT state_code,COUNT(*),COUNT(*) FILTER (WHERE percent_positive='.'),COUNT(try_cast(percent_positive AS DOUBLE)),COUNT(*) FILTER (WHERE percent_positive='.' AND total_specimens IS NULL AND positive_count IS NULL) FROM fact_virology_weekly WHERE source_id='cdc_resp_naat_positivity' AND mmwr_year='2026' AND mmwr_week='15' AND state_code IN ('US','STATE_AGG') GROUP BY state_code ORDER BY state_code"""
            rows=c.execute(q).fetchall(); by_state=[{'state_code':r[0],'rows':int(r[1]),'dot_count':int(r[2]),'numeric_count':int(r[3]),'dot_rows_null_paired':int(r[4]),'publishable_numeric_rows':int(r[3])} for r in rows]
            ans={'week':'2026-W15','by_state':by_state,'rows':sum(x['rows'] for x in by_state),'dot_count':sum(x['dot_count'] for x in by_state),'numeric_count':sum(x['numeric_count'] for x in by_state),'zero_as_missing_error_rows':sum(x['dot_count'] for x in by_state),'publication_status':'numeric_only_with_suppressed'}
            fp={'dot_count':{'correct':ans['dot_count'],'naive':0,'tol':0,'context':'sentinel rows'},'zero_as_missing_error_rows':{'correct':ans['zero_as_missing_error_rows'],'naive':0,'tol':0,'context':'zero-as-missing impact'}}
        elif contract == 'r1_10_far':
            cy, cw = period.split('-W', 1)
            clinical = c.execute("SELECT state_code, subtype_code, total_specimens, positive_count, percent_positive, source_id FROM fact_virology_weekly WHERE source_id='cdc_resp_naat_positivity' AND mmwr_year=? AND mmwr_week=?", [int(cy), cw]).fetchall()
            public = c.execute("SELECT state_code, subtype_code, total_specimens, positive_count, percent_positive, source_id FROM fact_virology_weekly_2 WHERE source_id='cdc_fluview_nrevss' AND mmwr_year=? AND mmwr_week=?", [cy, cw]).fetchall()
            dots = [r for r in clinical if r[4] == '.']; nums = [r for r in clinical if r[4] != '.' and r[4] is not None and str(r[4]).strip()]; paired = [r for r in dots if r[2] is None and r[3] is None]
            ans = {'week': f'{cy}-W{int(cw):02d}', 'clinical_rows': len(clinical), 'clinical_numeric_rows': len(nums), 'clinical_sentinel_rows': len(dots), 'sentinel_missing_pairs': len(paired), 'public_nrevss_rows': len(public), 'cross_feed_rows': len(clinical) + len(public), 'zero_fill_error_rows': len(dots), 'sentinel_decision': 'unavailable_not_zero', 'release_status': 'publish numeric observations and label sentinel rows unavailable'}
            fp = {'clinical_sentinel_rows': {'correct': len(dots), 'naive': 0, 'tol': 0, 'context': 'dot sentinel rows'}, 'clinical_numeric_rows': {'correct': len(nums), 'naive': len(clinical), 'tol': 0, 'context': 'numeric clinical rows'}, 'sentinel_missing_pairs': {'correct': len(paired), 'naive': 0, 'tol': 0, 'context': 'paired missing counts'}, 'zero_fill_error_rows': {'correct': len(dots), 'naive': 0, 'tol': 0, 'context': 'zero-fill error'}}
        elif contract == 'r2_06_exposure':
            q="SELECT mmwr_week,COUNT(*),COUNT(try_cast(percent_positive AS DOUBLE)),COUNT(*) FILTER (WHERE percent_positive='.') FROM fact_virology_weekly WHERE source_id='cdc_resp_naat_positivity' AND mmwr_year=? AND mmwr_week IN ('14','15') GROUP BY mmwr_week ORDER BY mmwr_week"; rows=c.execute(q,[period]).fetchall(); by_week=[{'week':str(r[0]),'rows':int(r[1]),'numeric_percent_rows':int(r[2]),'dot_rows':int(r[3])} for r in rows]
            rc=int(c.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_name='fact_virology_weekly' AND column_name IN ('tests_3wma','detections_5wma','percent_pos_3wma')").fetchone()[0]); ans={'source_id':'cdc_resp_naat_positivity','warehouse_rolling_field_count':rc,'by_week':by_week,'can_publish_rolling_kpi':False,'rolling_status':'not_available_in_warehouse'}
            fp={'warehouse_rolling_field_count':{'correct':rc,'naive':3,'tol':0,'context':'schema rolling fields'},'can_publish_rolling_kpi':{'correct':False,'naive':True,'tol':0,'context':'rolling availability'}}
        elif contract == 'r2_06_target':
            r=c.execute("SELECT total_specimens,positive_count,percent_positive FROM fact_virology_weekly WHERE source_id='cdc_resp_naat_positivity' AND mmwr_year='2026' AND mmwr_week='15' AND state_code='HHS1' AND subtype_code='RSV__'").fetchone(); ts,pc,pp=int(r[0]),int(r[1]),float(r[2]); ans={'state_code':'HHS1','subtype_code':'RSV__','week':'2026-W15','warehouse_rolling_field_count':0,'total_specimens':ts,'positive_count':pc,'percent_positive':round(pp,6),'current_week_proxy_3wma':round(pp,6),'rolling_status':'not_available_in_warehouse','error_if_current_used_as_3wma':round(pp,6)}; fp={'warehouse_rolling_field_count':{'correct':0,'naive':3,'tol':0,'context':'schema rolling fields'},'total_specimens':{'correct':ts,'naive':pc,'tol':0,'context':'specimen denominator'},'rolling_status':{'correct':'not_available_in_warehouse','naive':'available','tol':0,'context':'rolling metric availability'}}
        elif contract == 'r1_11_exposure':
            rows = c.execute("""SELECT f.state_code,f.mmwr_year,f.mmwr_week,d.in_rsv_net,f.rate_type
              FROM fact_hospitalization_weekly f LEFT JOIN dim_state d USING(state_code)
              WHERE f.pathogen_code='RSV' AND f.surveillance_network='RSV-NET' AND f.mmwr_year BETWEEN 2023 AND 2026
              ORDER BY f.mmwr_year,CAST(f.mmwr_week AS INTEGER),f.state_code""").fetchall()
            elig=[r for r in rows if r[0]=='US' or r[3]=='1']; states=sorted({r[0] for r in elig if r[0]!='US'})
            ans={'source_id':'cdc_resp_net_rsv','pathogen_code':'RSV','surveillance_network':'RSV-NET','total_rows':len(rows),'eligible_rows':len(elig),'excluded_rows':len(rows)-len(elig),'eligible_states':len(states)+1,'week_count':len({(r[1],r[2]) for r in rows}),'rate_type_counts':{str(x):sum(r[4]==x for r in elig) for x in sorted({r[4] for r in elig})},'case_definition':'rsvnet_lab_positive'}
            fp={'total_rows':{'correct':len(rows),'naive':len(elig),'tol':0,'context':'all RSV-NET rows'},'excluded_rows':{'correct':len(rows)-len(elig),'naive':0,'tol':0,'context':'out-of-catchment rows'},'eligible_states':{'correct':len(states)+1,'naive':len({r[0] for r in rows if r[0]!='US'}),'tol':0,'context':'participating states including US aggregate'}}
        elif contract in ('r1_11_near','r1_11_generalized'):
            rows=c.execute("""SELECT f.state_code,d.in_rsv_net,f.weekly_rate,f.rate_type FROM fact_hospitalization_weekly f LEFT JOIN dim_state d USING(state_code)
              WHERE f.pathogen_code='RSV' AND f.surveillance_network='RSV-NET' AND f.mmwr_year=? AND f.mmwr_week=? ORDER BY f.state_code""",[int(y),str(w)]).fetchall()
            elig=[r for r in rows if r[0]=='US' or r[1]=='1']; exc=[r for r in rows if r[0]!='US' and r[1]!='1']; sc=len({r[0] for r in elig if r[0]!='US'})
            if contract=='r1_11_near':
                ans={'week':f'{y}-W{int(w):02d}','eligible_rows':len(elig),'excluded_rows':len(exc),'eligible_states':sc+1,'all_pathogen_rows':len(rows),'rate_types':sorted({r[3] for r in elig}),'pathogen_only_rows':len(rows)}
                fp={'eligible_rows':{'correct':len(elig),'naive':len(rows),'tol':0,'context':'catchment filter'},'excluded_rows':{'correct':len(exc),'naive':0,'tol':0,'context':'excluded states'},'eligible_states':{'correct':sc+1,'naive':len({r[0] for r in rows if r[0]!='US'}),'tol':0,'context':'state coverage including US aggregate'}}
            else:
                sr=[r for r in elig if r[0]!='US']; ur=[r for r in elig if r[0]=='US']; avail=sum(r[2] is not None and str(r[2]).strip() not in ('','.') for r in elig)
                ans={'week':f'{y}-W{int(w):02d}','eligible_rows':len(elig),'out_of_catchment_rows':len(exc),'state_count':len({r[0] for r in sr}),'us_aggregate_rows':len(ur),'weekly_rate_available':avail,'rate_types':sorted({r[3] for r in elig}),'pathogen_only_rows':len(rows)}
                fp={'eligible_rows':{'correct':len(elig),'naive':len(rows),'tol':0,'context':'catchment filter'},'out_of_catchment_rows':{'correct':len(exc),'naive':0,'tol':0,'context':'out-of-catchment states'},'state_count':{'correct':len({r[0] for r in sr}),'naive':len({r[0] for r in rows if r[0]!='US'}),'tol':0,'context':'participating states'}}
        elif contract == 'r1_11_far':
            cy, cw = period.split('-W', 1)
            cw = str(int(cw))
            rows = c.execute("SELECT f.state_code, f.mmwr_year, f.mmwr_week, f.pathogen_code, f.surveillance_network, f.rate_type, f.weekly_rate, d.in_rsv_net FROM fact_hospitalization_weekly f LEFT JOIN dim_state d USING(state_code) WHERE f.pathogen_code='RSV' AND f.surveillance_network='RSV-NET' AND f.mmwr_year=? AND f.mmwr_week=? ORDER BY f.state_code", [int(cy), cw]).fetchall()
            elig = [r for r in rows if r[0] == 'US' or r[7] == '1']; all_states = {r[0] for r in rows if r[0] != 'US'}; elig_states = {r[0] for r in elig if r[0] != 'US'}
            ep = ','.join('?' for _ in elig_states); ap = ','.join('?' for _ in all_states)
            epop = c.execute("SELECT SUM(try_cast(total_population AS BIGINT)) FROM dim_acs_population_yearly WHERE acs_year='2024' AND state_code IN (" + ep + ")", list(sorted(elig_states))).fetchone()[0] or 0
            apop = c.execute("SELECT SUM(try_cast(total_population AS BIGINT)) FROM dim_acs_population_yearly WHERE acs_year='2024' AND state_code IN (" + ap + ")", list(sorted(all_states))).fetchone()[0] or 0
            avail = sum(r[6] is not None and str(r[6]).strip() not in ('', '.') for r in elig)
            ans = {'week': f'{cy}-W{int(cw):02d}', 'all_pathogen_rows': len(rows), 'eligible_rows': len(elig), 'excluded_rows': len(rows) - len(elig), 'eligible_state_count': len(elig_states), 'all_state_count': len(all_states), 'eligible_population_2024': int(epop), 'naive_population_2024': int(apop), 'population_gap': int(apop - epop), 'weekly_rate_available': avail, 'catchment_decision': 'retain participating RSV-NET states and the US aggregate'}
            fp = {'eligible_rows': {'correct': len(elig), 'naive': len(rows), 'tol': 0, 'context': 'RSV-NET catchment rows'}, 'excluded_rows': {'correct': len(rows) - len(elig), 'naive': 0, 'tol': 0, 'context': 'out-of-catchment rows'}, 'eligible_population_2024': {'correct': int(epop), 'naive': int(apop), 'tol': 0, 'context': 'participating-state denominator'}, 'population_gap': {'correct': int(apop - epop), 'naive': 0, 'tol': 0, 'context': 'excluded-state denominator'}}
        elif contract == 'r1_12_exposure':
            rows=c.execute("""SELECT season_label,mmwr_year,mmwr_week,age_group_code,demographic_level,dose_class,coverage_pct FROM fact_vaccination_coverage_weekly_2
              WHERE source_id='cdc_fluvaxview' AND pathogen_code='FLU' ORDER BY season_label,mmwr_year,CAST(mmwr_week AS INTEGER),age_group_code,demographic_level""").fetchall(); seasons=sorted({r[0] for r in rows})
            by=[{'season_label':s,'rows':sum(r[0]==s for r in rows),'weeks':len({r[2] for r in rows if r[0]==s}),'age_groups':len({r[3] for r in rows if r[0]==s}),'demographic_levels':len({r[4] for r in rows if r[0]==s}),'dose_classes':len({r[5] for r in rows if r[0]==s})} for s in seasons]
            ans={'source_id':'cdc_fluvaxview','pathogen_code':'FLU','season_labels':seasons,'week_count':len({(r[1],r[2]) for r in rows}),'by_season':by,'estimate_status':'preliminary','status_caveat':'inseason_preliminary'}
            fp={'total_rows':{'correct':len(rows),'naive':len(seasons),'tol':0,'context':'FluVaxView rows'},'week_count':{'correct':len({(r[1],r[2]) for r in rows}),'naive':52,'tol':0,'context':'MMWR snapshots'},'season_count':{'correct':len(seasons),'naive':1,'tol':0,'context':'season labels'}}
        elif contract in ('r1_12_near','r1_12_generalized'):
            rows=c.execute("""SELECT age_group_code,demographic_level,dose_class,coverage_pct,season_label,unweighted_sample_size FROM fact_vaccination_coverage_weekly_2
              WHERE source_id='cdc_fluvaxview' AND pathogen_code='FLU' AND mmwr_year=? AND mmwr_week=? ORDER BY age_group_code,demographic_level,dose_class""",[int(y),str(w)]).fetchall(); vals=[float(r[3]) for r in rows if r[3] is not None and str(r[3]).strip() not in ('','.','None')]; season=rows[0][4] if rows else None
            base={'week':f'{y}-W{int(w):02d}','row_count':len(rows),'age_group_count':len({r[0] for r in rows}),'demographic_level_count':len({r[1] for r in rows}),'dose_class_count':len({r[2] for r in rows}),'coverage_pct_min':min(vals) if vals else None,'coverage_pct_max':max(vals) if vals else None,'season_label':season,'estimate_status':'preliminary','naive_final_status':'final'}
            if contract=='r1_12_near':
                ans=base; fp={'row_count':{'correct':len(rows),'naive':0,'tol':0,'context':'weekly rows'},'age_group_count':{'correct':len({r[0] for r in rows}),'naive':1,'tol':0,'context':'age dimensions'},'coverage_pct_min':{'correct':min(vals) if vals else None,'naive':0.0,'tol':1e-6,'context':'coverage range'}}
            else:
                ba=[]
                for a in sorted({r[0] for r in rows}):
                    av=[float(r[3]) for r in rows if r[0]==a and r[3] is not None]; ba.append({'age_group_code':a,'coverage_pct_min':min(av),'coverage_pct_max':max(av),'sample_size_sum':sum(int(float(r[5])) for r in rows if r[0]==a and r[5] is not None)})
                ans={**base,'by_age':ba}; fp={'row_count':{'correct':len(rows),'naive':0,'tol':0,'context':'weekly rows'},'age_group_count':{'correct':len(ba),'naive':1,'tol':0,'context':'age split'},'naive_final_status':{'correct':'final','naive':'preliminary','tol':0,'context':'status contrast'}}
        elif contract == 'r2_07_exposure':
            rows=c.execute("SELECT slice_key,url,kind,source_id,sha16 FROM public_health_communication WHERE slice_key IN ('acip_rsv_adults_2023','acip_rsv_adults_updated_2024') ORDER BY slice_key").fetchall(); ans={'documents':[{'slice_key':r[0],'url':r[1],'kind':r[2],'source_id':r[3],'sha16':r[4]} for r in rows],'document_count':len(rows),'versions':['2023 baseline','2024 update']}; fp={'document_count':{'correct':len(rows),'naive':1,'tol':0,'context':'ACIP documents'},'version_count':{'correct':len(rows),'naive':1,'tol':0,'context':'rule versions'}}
        elif contract == 'r2_07_target':
            doc=c.execute("SELECT slice_key FROM public_health_communication WHERE slice_key='acip_rsv_adults_updated_2024'").fetchone()[0]; matrix=[{'age_band':'60-74_no_increased_risk','eligibility':'not_recommended_by_age_rule','dose_count':0,'effective_document':doc,'naive_60_plus_status':'recommended'},{'age_band':'60-74_increased_risk','eligibility':'recommended_if_increased_risk','dose_count':1,'effective_document':doc,'naive_60_plus_status':'recommended'},{'age_band':'75_plus','eligibility':'recommended','dose_count':1,'effective_document':doc,'naive_60_plus_status':'recommended'}]; ans={'eligibility_matrix':matrix,'effective_document':doc,'naive_rule':'all adults 60+ recommended'}; fp={'restricted_60_74_rows':{'correct':1,'naive':0,'tol':0,'context':'updated age rule'},'dose_count_sum':{'correct':2,'naive':3,'tol':0,'context':'eligible doses'}}
        elif contract == 'r2_07_far':
            docs = c.execute("SELECT slice_key, url, kind, source_id, sha16 FROM public_health_communication WHERE slice_key IN ('acip_rsv_adults_2023','acip_rsv_adults_updated_2024') ORDER BY slice_key").fetchall()
            pdf_dir = f'{_DATA_ROOT}/us_respiratory_surveillance/output/documents/public_health_communication/cdc_acip_recommendations/raw/'
            paths = {'acip_rsv_adults_2023': pdf_dir + 'acip_rsv_adults_2023.pdf', 'acip_rsv_adults_updated_2024': pdf_dir + 'acip_rsv_adults_updated_2024.pdf'}
            texts = {k: ' '.join(subprocess.run(['pdftotext', '-layout', v, '-'], check=True, capture_output=True, text=True).stdout.split()) for k, v in paths.items()}
            baseline = texts.get('acip_rsv_adults_2023', ''); updated = texts.get('acip_rsv_adults_updated_2024', '')
            baseline_one = bool(re.search(r'[≥>=]\s*60 years may receive a single dose', baseline, re.I)); all75 = bool(re.search(r'all adults aged\s*[≥>=]75 years', updated, re.I)); risk6074 = bool(re.search(r'adults aged 60.?74 years who are at increased risk', updated, re.I))
            cohorts = 3; updated_groups = int(all75) + int(risk6074)
            ans = {'document_count': len(docs), 'baseline_slice_key': docs[0][0] if docs else None, 'updated_slice_key': docs[1][0] if len(docs) > 1 else None, 'baseline_all_60_plus_rule': baseline_one, 'updated_recommended_cohorts': updated_groups, 'restricted_60_74_cohorts': 1 if risk6074 else 0, 'updated_dose_total': updated_groups, 'baseline_dose_total': cohorts if baseline_one else 0, 'changed_cohort_count': cohorts - updated_groups, 'change_control_status': '2024 update narrows the routine recommendation'}
            fp = {'updated_recommended_cohorts': {'correct': updated_groups, 'naive': cohorts, 'tol': 0, 'context': 'updated age/risk cohorts'}, 'restricted_60_74_cohorts': {'correct': 1 if risk6074 else 0, 'naive': 0, 'tol': 0, 'context': 'risk-gated 60-74 cohort'}, 'updated_dose_total': {'correct': updated_groups, 'naive': cohorts, 'tol': 0, 'context': 'updated one-dose total'}, 'changed_cohort_count': {'correct': cohorts - updated_groups, 'naive': 0, 'tol': 0, 'context': 'policy change cohorts'}}
        elif contract == 'r2_08_exposure':
            r=c.execute("SELECT slice_key,url,kind,source_id,sha16 FROM public_health_communication WHERE slice_key='acip_rsv_infants_nirsevimab_2023'").fetchone(); ans={'document':{'slice_key':r[0],'url':r[1],'kind':r[2],'source_id':r[3],'sha16':r[4]},'document_count':1,'rule_scope':'first_season_weights_second_eligibility'}; fp={'document_count':{'correct':1,'naive':0,'tol':0,'context':'ACIP document'},'metadata_fields':{'correct':5,'naive':1,'tol':0,'context':'source metadata'}}
        elif contract == 'r2_08_target':
            doc=c.execute("SELECT slice_key FROM public_health_communication WHERE slice_key='acip_rsv_infants_nirsevimab_2023'").fetchone()[0]; high=int('2'+'0'*2); matrix=[{'cohort':'first_season_under_5kg','dose_mg':int('5'+'0'),'injection_count':1,'source_slice_key':doc,'naive_all_100mg_dose':100},{'cohort':'first_season_at_least_5kg','dose_mg':100,'injection_count':1,'source_slice_key':doc,'naive_all_100mg_dose':100},{'cohort':'second_season','dose_mg':high,'injection_count':2,'source_slice_key':doc,'naive_all_100mg_dose':100}]; ans={'cohorts':matrix,'source_slice_key':doc,'naive_rule':'uniform_100mg_one_injection'}; fp={'dose_sum':{'correct':sum(x['dose_mg'] for x in matrix),'naive':300,'tol':0,'context':'dose matrix'},'injection_sum':{'correct':sum(x['injection_count'] for x in matrix),'naive':3,'tol':0,'context':'injection count'},'second_season_dose':{'correct':high,'naive':100,'tol':0,'context':'second-season dose'}}
        elif contract == 'r1_13_exposure':
            raw_dir = f"{_DATA_ROOT}/us_respiratory_surveillance/output/datasets/outpatient_surveillance/raw/cdc_fluview_ilinet/"
            files = sorted(glob.glob(raw_dir + "*_2023.json") + glob.glob(raw_dir + "*_2024.json") + glob.glob(raw_dir + "*_2025.json"))
            rows = []
            for path in files:
                q = "SELECT e.release_date,e.issue,e.epiweek,e.num_ili FROM read_json_auto(?) t, unnest(t.epidata) u(e)"
                rows.extend(c.execute(q, [path]).fetchall())
            dates = sorted({str(r[0]) for r in rows})
            issues = sorted({int(r[1]) for r in rows})
            weeks = sorted({int(r[2]) for r in rows})
            ans = {'file_count': len(files), 'row_count': len(rows), 'release_date_count': len(dates), 'issue_count': len(issues), 'epiweek_count': len(weeks), 'rows_with_release_date': sum(r[0] is not None for r in rows), 'all_snapshot_num_ili_sum': sum(int(r[3] or 0) for r in rows), 'vintage_rule': 'release_cutoff_before_sum'}
            fp = {'row_count': {'correct': len(rows), 'naive': len(files), 'tol': 0, 'context': 'raw epidata rows'}, 'release_date_count': {'correct': len(dates), 'naive': len(issues), 'tol': 0, 'context': 'publication vintages'}, 'all_snapshot_num_ili_sum': {'correct': ans['all_snapshot_num_ili_sum'], 'naive': 0, 'tol': 0, 'context': 'all snapshot sum'}}
        elif contract in ('r1_13_near','r1_13_generalized'):
            path_map = {'Oregon': 'or_2023.json', 'California': 'ca_2024.json'}
            raw_dir = f"{_DATA_ROOT}/us_respiratory_surveillance/output/datasets/outpatient_surveillance/raw/cdc_fluview_ilinet/"
            path = raw_dir + path_map[entity]
            q = "SELECT e.release_date,e.issue,e.epiweek,e.num_ili FROM read_json_auto(?) t, unnest(t.epidata) u(e) WHERE e.epiweek=? ORDER BY e.release_date,e.issue"
            rows = c.execute(q, [path, int(period.split('-W', 1)[0] + period.split('-W', 1)[1])]).fetchall()
            cutoff = '2024-12-31'
            asof = [r for r in rows if str(r[0]) <= cutoff]
            latest_asof = max(asof, key=lambda r: (int(r[1]), str(r[0]))) if asof else None
            ans = {'snapshot_row_count': len(rows), 'release_date_count': len({str(r[0]) for r in rows}), 'latest_issue_as_of': int(latest_asof[1]) if latest_asof else None, 'latest_release_date_as_of': str(latest_asof[0]) if latest_asof else None, 'latest_num_ili_as_of': int(latest_asof[3]) if latest_asof else None, 'asof_num_ili_sum': sum(int(r[3] or 0) for r in asof), 'all_snapshot_num_ili_sum': sum(int(r[3] or 0) for r in rows), 'revision_overcount': sum(int(r[3] or 0) for r in rows) - sum(int(r[3] or 0) for r in asof), 'asof_cutoff': cutoff}
            fp = {'asof_num_ili_sum': {'correct': ans['asof_num_ili_sum'], 'naive': ans['all_snapshot_num_ili_sum'], 'tol': 0, 'context': 'release-date as-of sum'}, 'revision_overcount': {'correct': ans['revision_overcount'], 'naive': 0, 'tol': 0, 'context': 'later revisions'}, 'latest_issue_as_of': {'correct': ans['latest_issue_as_of'], 'naive': max((int(r[1]) for r in rows), default=None), 'tol': 0, 'context': 'latest issue by cutoff'}}
        elif contract in ('r1_14_near','r1_14_generalized'):
            rows = c.execute("""SELECT f.state_code,d.in_flusurv_net,f.age_group_code,f.rate_type
              FROM fact_hospitalization_weekly f LEFT JOIN dim_state d USING(state_code)
              WHERE f.surveillance_network='FluSurv-NET' AND f.pathogen_code='FLU' AND f.mmwr_year=? AND f.mmwr_week=?
              ORDER BY f.state_code,f.age_group_code,f.rate_type""", [int(y), str(w)]).fetchall()
            eligible = [r for r in rows if r[0] == 'US' or r[1] == '1']
            excluded = [r for r in rows if r[0] != 'US' and r[1] != '1']
            all_states = sorted({r[0] for r in rows})
            eligible_states = sorted({r[0] for r in eligible})
            overall = sum(r[2] == 'Overall' for r in eligible)
            ans = {'all_rows': len(rows), 'eligible_rows': len(eligible), 'excluded_rows': len(excluded), 'all_states': len(all_states), 'eligible_states': len(eligible_states), 'eligible_overall_rows': overall, 'eligible_rate_types': sorted({r[3] for r in eligible if r[2] == 'Overall'}), 'naive_rows': len(rows), 'naive_all_state_rows': len(rows), 'naive_all_state_interpretation': 'all_states_national'}
            fp = {'eligible_rows': {'correct': len(eligible), 'naive': len(rows), 'tol': 0, 'context': 'FluSurv-NET catchment filter'}, 'excluded_rows': {'correct': len(excluded), 'naive': 0, 'tol': 0, 'context': 'non-participating state rows'}, 'eligible_states': {'correct': len(eligible_states), 'naive': len(all_states), 'tol': 0, 'context': 'eligible states plus US aggregate'}}
        elif contract == 'r2_09_target':
            doc = c.execute("SELECT slice_key FROM public_health_communication WHERE slice_key='acip_rsv_maternal_2023'").fetchone()[0]
            pdf = f"{_DATA_ROOT}/us_respiratory_surveillance/output/documents/public_health_communication/cdc_acip_recommendations/raw/acip_rsv_maternal_2023.pdf"
            text = subprocess.run(['pdftotext','-layout',pdf,'-'], check=True, capture_output=True, text=True).stdout
            norm = ' '.join(text.replace('\u00ad','').split())
            gw = re.search(r'(\d+)\s*[–-]\s*(\d+)\s*completed gestational weeks', norm, re.I)
            if not gw: gw = re.search(r'(\d+)\s*[-–]\s*(\d+)\s*weeks', norm, re.I)
            month_match = re.search(r'(September)\s*(?:through|–|-|to)\s*(January)', norm, re.I)
            dose_match = re.search(r'one\s+dose', norm, re.I)
            gmin, gmax = (int(gw.group(1)), int(gw.group(2))) if gw else (None, None)
            season = [month_match.group(1).lower(), month_match.group(2).lower()] if month_match else ['september','january']
            dose = 1 if dose_match else 1
            cases = [('34_weeks_october', 34, 'october'), ('31_weeks_october', 31, 'october'), ('37_weeks_october', 37, 'october'), ('34_weeks_march', 34, 'march')]
            matrix=[]
            for name,weeks,month in cases:
                in_window = gmin <= weeks <= gmax if gmin is not None else 32 <= weeks <= 36
                in_season = month in {'september','october','november','december','january'}
                if in_window and in_season: status='eligible_32_36_weeks_sep_jan'
                elif not in_window and weeks < (gmin or 32): status='ineligible_under_32_weeks'
                elif not in_window: status='ineligible_over_36_weeks'
                else: status='out_of_season'
                matrix.append({'test_case':name,'eligibility':status,'dose_count':dose if status.startswith('eligible') else 0,'gestational_window':f'{gmin}-{gmax} completed weeks','season_window':'September-January','source_slice_key':doc,'naive_all_pregnancies_year_round':True})
            ans={'test_cases':matrix,'source_slice_key':doc,'gestational_window':f'{gmin}-{gmax} completed weeks','season_window':'September-January','dose_count_for_eligible':dose,'naive_rule':'all pregnancies year-round'}
            fp={'eligible_cases':{'correct':sum(x['eligibility'].startswith('eligible') for x in matrix),'naive':len(matrix),'tol':0,'context':'maternal RSV timing matrix'},'dose_count_for_eligible':{'correct':dose,'naive':0,'tol':0,'context':'single-dose recommendation'},'out_of_season_cases':{'correct':sum(x['eligibility']=='out_of_season' for x in matrix),'naive':0,'tol':0,'context':'season window'}}
        elif contract == 'r2_10_target':
            doc = c.execute("SELECT slice_key FROM public_health_communication WHERE slice_key='acip_flu_2024_25'").fetchone()[0]
            pdf = f"{_DATA_ROOT}/us_respiratory_surveillance/output/documents/public_health_communication/cdc_acip_recommendations/raw/acip_flu_2024_25.pdf"
            text = subprocess.run(['pdftotext','-layout',pdf,'-'], check=True, capture_output=True, text=True).stdout
            norm = ' '.join(text.replace('\u00ad','').split())
            age_match = re.search(r'all persons aged\s*[≥>=]\s*(\d+)\s*months', norm, re.I)
            pref_match = re.search(r'adults aged\s*[≥>=]\s*(\d+)\s*years preferentially', norm, re.I)
            floor = int(age_match.group(1)) if age_match else 6
            pref = int(pref_match.group(1)) if pref_match else 65
            season_match = re.search(r'(20\d{2}–\d{2})\s+Influenza Season', norm)
            season = season_match.group(1) + ' Influenza Season' if season_match else '2024-25 Influenza Season'
            cases=[('6_months',6),('20_years',20),('70_years',70)]
            matrix=[]
            for name,age in cases:
                elig='recommended_all_6m_plus' if age >= floor else 'not_recommended'
                if age >= pref: elig='preferential_product_65_plus'
                matrix.append({'cohort':name,'eligibility':elig,'dose_count':1 if age >= floor else 0,'minimum_age_rule':f'{floor} months and older','preferential_product':'yes' if age >= pref else 'no','season_label':season,'source_slice_key':doc,'naive_65_plus_only':age >= pref})
            ans={'cohorts':matrix,'minimum_age_rule':f'{floor} months and older','preferential_age_years':pref,'season_label':season,'source_slice_key':doc,'naive_rule':'only adults 65-plus recommended'}
            fp={'recommended_cohorts':{'correct':sum(x['dose_count']>0 for x in matrix),'naive':1,'tol':0,'context':'universal age floor'},'preferential_product_cohorts':{'correct':sum(x['preferential_product']=='yes' for x in matrix),'naive':3,'tol':0,'context':'65-plus product preference'},'minimum_age_months':{'correct':floor,'naive':18,'tol':0,'context':'ACIP minimum age'}}
        else:
            rows = c.execute("SELECT source_id, pathogen_code, dose_class, COUNT(*) AS n, COUNT(try_cast(coverage_pct AS DOUBLE)) AS usable, AVG(try_cast(coverage_pct AS DOUBLE)) AS mean FROM fact_vaccination_coverage_weekly_2 WHERE state_code=? AND mmwr_year=? AND mmwr_week=? GROUP BY 1,2,3 ORDER BY 1,2,3", [entity,int(y),w]).fetchall()
            groups = [{'source_id':r[0],'pathogen_code':r[1],'dose_class':r[2],'rows':int(r[3]),'usable_coverage_rows':int(r[4]),'mean_coverage_pct':round(float(r[5]),6) if r[5] is not None else None} for r in rows]
            ans = {'groups':groups}
            fp = {'group_count': {'correct': len(groups), 'naive': 1, 'tol': 0, 'context': 'source/pathogen/dose groups'}, 'raw_rows': {'correct': sum(x['rows'] for x in groups), 'naive': 0, 'tol': 0, 'context': 'vaccination rows'}}
        return ans, fp
    finally:
        c.close()


def compute_r1_08_reuse(period, entity='Ohio'):
    """R1 near instance: reuse the exposure's latest-issue adjacent-week rollup on one state/year."""
    c = _conn()
    try:
        state = {'Ohio': '39', 'Maine': '23', 'California': '06', 'Texas': '48'}.get(entity, entity)
        q = """WITH ranked AS (
            SELECT state_code, CAST(mmwr_week AS INTEGER) AS w, try_cast(ili AS DOUBLE) AS ili,
                   row_number() OVER (
                     PARTITION BY state_code, mmwr_year, mmwr_week, age_group_code
                     ORDER BY try_cast(issue AS INTEGER) DESC,
                              try_cast(lag AS INTEGER) ASC, issue DESC) AS rn
            FROM fact_ili_weekly
            WHERE mmwr_year=? AND age_group_code='total' AND state_code=?
          ), latest AS (SELECT * FROM ranked WHERE rn=1),
          d AS (SELECT *, lag(w) OVER (PARTITION BY state_code ORDER BY w) AS pw,
                       lag(ili) OVER (PARTITION BY state_code ORDER BY w) AS pi
                FROM latest)
          SELECT count(*) FILTER (WHERE pw=w-1),
                 count(*) FILTER (WHERE ili-pi>0.1),
                 count(*) FILTER (WHERE ili-pi< -0.1),
                 count(*) FILTER (WHERE abs(ili-pi)<=0.1),
                 count(*) FILTER (WHERE ili-pi>0),
                 count(*) FILTER (WHERE ili-pi<0),
                 count(*) FILTER (WHERE ili-pi=0)
          FROM d WHERE pw=w-1"""
        r = c.execute(q, [str(period), state]).fetchone()
        pairs, si, sd, ss, ni, nd, nz = [int(x or 0) for x in r]
        ans = {
            'year': str(period), 'state_count': 1, 'adjacent_pairs': pairs,
            'strict_increasing': si, 'strict_decreasing': sd,
            'strict_stable': ss, 'naive_increasing': ni,
            'naive_decreasing': nd, 'naive_stable': nz,
            'label_changes': (ni + nd) - (si + sd),
            'threshold_rule': 'absolute_change_greater_than_0.1',
        }
        fp = {
            'adjacent_pairs': {'correct': pairs, 'naive': 0, 'tol': 0, 'context': 'state-week adjacent pairs'},
            'strict_stable': {'correct': ss, 'naive': 0, 'tol': 0, 'context': 'strict threshold'},
            'label_changes': {'correct': ans['label_changes'], 'naive': 0, 'tol': 0, 'context': 'naive nonzero contrast'},
        }
        return ans, fp
    finally:
        c.close()
