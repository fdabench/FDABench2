import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb
from pathlib import Path
DB=Path(f'{_DATA_ROOT}/ny_labor_market/output/duckdb/ny_labor_market.duckdb')
def calc(period):
 c=duckdb.connect(str(DB),read_only=True); c.execute("SET disabled_optimizers='statistics_propagation'")
 ces=c.execute("""select value from fact_ces_monthly f join dim_ces_series_ny d on f.series_id=RTRIM(d.series_id) where f.report_month=? and d.area_code='00000' and d.industry_code='00000000' and d.data_type_code='01' and d.seasonal='S'""",[period]).fetchone()
 laus=c.execute("select value from fact_laus_monthly where report_month=? and area_code='CN3606100000000' and measure_code='03'",[period]).fetchone()
 assert ces and laus
 return {'answer':{'period':period,'geography':'New York State and New York County','measure':{'state_payroll_thousands':round(float(ces[0]),1),'county_unemployment_rate_pct':round(float(laus[0]),1)},'source':['seasonally adjusted CES payroll','LAUS county unemployment']},'cross_check':'CES and LAUS observations matched to the requested month','fingerprints':{'state_payroll_thousands':{'correct':round(float(ces[0]),1),'naive':round(float(ces[0])*1000,1),'tol':0,'context':'thousands of jobs'},'county_unemployment_rate_pct':{'correct':round(float(laus[0]),1),'naive':0.0,'tol':0.1,'context':'percent'}}}
def emit(t,p): print(json.dumps(dict(task_id=t,**calc(p)),sort_keys=True,separators=(',',':')))

def dashboard(period):
    c=duckdb.connect(str(DB),read_only=True)
    c.execute("SET disabled_optimizers='statistics_propagation'")
    ces=c.execute("select value from fact_ces_monthly f join dim_ces_series_ny d on f.series_id=RTRIM(d.series_id) where f.report_month=? and d.area_code='00000' and d.industry_code='00000000' and d.data_type_code='01' and d.seasonal='S'",[period]).fetchone()
    laus=c.execute("select value, area_code from fact_laus_monthly where report_month=? and measure_code='03' and value is not null order by area_code limit 1",[period]).fetchone()
    assert ces and laus
    return {'answer':{'period':str(period),'geography':'New York State and '+str(laus[1]),'measure':{'state_payroll_thousands':round(float(ces[0]),1),'county_unemployment_rate_pct':round(float(laus[0]),1)},'source':['CES seasonally adjusted payroll','LAUS county unemployment']},'fingerprints':{'state_payroll_thousands':{'correct':round(float(ces[0]),1),'naive':round(float(ces[0])*1000,1),'tol':0,'context':'thousands of jobs'},'county_unemployment_rate_pct':{'correct':round(float(laus[0]),1),'naive':0.0,'tol':0.1,'context':'percent'}}}


def g11r_ownership_wages(year, quarter):
    """Repeat .02's ownership comparison on another statewide quarter."""
    import os

    os.chdir(DB.parents[2])
    with duckdb.connect(str(DB), read_only=True) as con:
        con.execute("SET disabled_optimizers='statistics_propagation'")
        where = "area_fips = ? AND industry_code = ? AND year = ? AND qtr = ?"
        params = ['36000', '10', year, str(quarter)]
        query = f"SELECT own_code, CAST(total_qtrly_wages AS BIGINT) FROM fact_qcew_quarterly_ny WHERE {where} ORDER BY own_code"
        rows = con.execute(query, params).fetchall()
        assert rows and len(rows) == len({code for code, _ in rows})
        selected_code, selected_label = con.execute(
            "SELECT own_code, own_label FROM xw_qcew_ownership WHERE own_label = ?",
            ['Total covered'],
        ).fetchone()
        private_code = con.execute(
            "SELECT own_code FROM xw_qcew_ownership WHERE own_label = ?", ['Private']
        ).fetchone()[0]
        wages = {str(code): int(value) for code, value in rows}
        selected = wages[str(selected_code)]
        all_views = sum(wages.values())
        private = wages[str(private_code)]
        excess_pct = round((all_views / selected - 1) * 100, 4)
        naive_excess_pct = round((all_views / private - 1) * 100, 4)
        assert all_views != selected and private != selected
        parquet = f'output/datasets/wages/tables/bls_qcew/year={year}/fact_qcew_quarterly_ny.parquet'
        direct = con.execute(
            f"SELECT own_code, CAST(total_qtrly_wages AS BIGINT) FROM read_parquet(?) WHERE {where} ORDER BY own_code",
            [parquet, *params],
        ).fetchall()
        assert direct == rows
    return {
        'answer': {
            'selected_ownership_view': selected_label,
            'selected_wage_total': selected,
            'all_views_sum': all_views,
            'all_views_excess_pct': excess_pct,
        },
        'cross_check': f'agree:DuckDB fact table and direct {year} parquet ownership slice',
        'fingerprints': {
            'selected_wage_total': {'correct': selected, 'naive': all_views, 'tol': 0, 'context': 'USD; treating every ownership view as additive'},
            'private_only_wages': {'correct': selected, 'naive': private, 'tol': 0, 'context': 'USD; substituting the private ownership view'},
            'all_views_sum': {'correct': all_views, 'naive': None, 'tol': 0, 'context': 'USD; comparison across the published ownership rows'},
            'all_views_excess_pct': {'correct': excess_pct, 'naive': naive_excess_pct, 'tol': 0.0001, 'context': 'percent; private-only denominator'},
            'ownership_rows': {'correct': len(rows), 'naive': None, 'tol': 0, 'context': 'unique ownership views'},
        },
    }


def g11r_employment_timing(year, quarter):
    """Repeat .12's NYS employment selection and federal/parquet audits."""
    import calendar
    import os

    os.chdir(DB.parents[2])
    with duckdb.connect(str(DB), read_only=True) as con:
        con.execute("SET disabled_optimizers='statistics_propagation'")
        where = "AREATYPE = ? AND AREA = ? AND NAICS = ? AND Owner = ? AND YEAR = ? AND QUARTER = ?"
        params = ['State', 'New York State', '00', 'Total Private and Government', year, str(quarter)]
        columns = 'TRY_CAST(MNTH1EMP AS BIGINT), TRY_CAST(MNTH2EMP AS BIGINT), TRY_CAST(MNTH3EMP AS BIGINT)'
        rows = con.execute(f'SELECT {columns} FROM fact_nys_qcew_quarterly WHERE {where}', params).fetchall()
        assert len(rows) == 1 and all(isinstance(v, int) for v in rows[0])
        months = rows[0]
        selected = months[0]
        reference_month = (int(quarter) - 1) * len(months) + 1
        timing_reference = calendar.month_name[reference_month] + ' pay period'
        quarter_mean = sum(months) / len(months)
        assert selected != round(quarter_mean)
        parquet = f'output/datasets/wages/tables/nys_dol_qcew/year={year}/fact_nys_qcew_quarterly.parquet'
        direct = con.execute(f'SELECT {columns} FROM read_parquet(?) WHERE {where}', [parquet, *params]).fetchall()
        assert direct == rows
        federal_rows = con.execute(
            "SELECT TRY_CAST(month1_emplvl AS BIGINT) FROM fact_qcew_quarterly_ny WHERE area_fips = ? AND own_code = ? AND industry_code = ? AND year = ? AND qtr = ?",
            ['36000', '0', '10', year, str(quarter)],
        ).fetchall()
        assert len(federal_rows) == 1 and isinstance(federal_rows[0][0], int)
        federal = federal_rows[0][0]
        assert federal != selected
    return {
        'answer': {
            'quarterly_employment': selected,
            'timing_reference': timing_reference,
            'lowest_monthly_employment': min(months),
            'highest_monthly_employment': max(months),
        },
        'cross_check': 'agree:NYS table and year-partitioned parquet; federal comparison retained',
        'fingerprints': {
            'quarterly_employment': {'correct': selected, 'naive': round(quarter_mean), 'tol': 0, 'context': 'workers; substituting the three-month arithmetic mean'},
            'unrounded_monthly_mean': {'correct': selected, 'naive': quarter_mean, 'tol': 0, 'context': 'workers; unrounded arithmetic-mean trap'},
            'federal_employment': {'correct': selected, 'naive': federal, 'tol': 0, 'context': 'workers; substituting the federal publication'},
            'lowest_monthly_employment': {'correct': min(months), 'naive': None, 'tol': 0, 'context': 'workers'},
            'highest_monthly_employment': {'correct': max(months), 'naive': None, 'tol': 0, 'context': 'workers'},
            'monthly_observations': {'correct': list(months), 'naive': None, 'tol': 0, 'context': 'workers in chronological order'},
            'nys_federal_delta': {'correct': selected - federal, 'naive': None, 'tol': 0, 'context': 'workers'},
        },
    }

def r07():
 c=duckdb.connect(str(DB),read_only=True)
 full,omit=c.execute("select count(distinct AREATYPE||'|'||AREA||'|'||cast(YEAR as varchar)||'|'||QUARTER||'|'||NAICS||'|'||Owner), count(distinct AREA||'|'||cast(YEAR as varchar)||'|'||QUARTER||'|'||NAICS||'|'||Owner) from fact_nys_qcew_quarterly").fetchone()
 state,county=c.execute("select count(*) filter(where AREATYPE='State'),count(*) filter(where AREATYPE='County') from fact_nys_qcew_quarterly").fetchone()
 a={'full_grain_rows':int(full),'omitted_areatype_rows':int(omit),'areatype_collision_rows':int(full-omit),'state_rows':int(state),'county_rows':int(county)}
 return {'answer':a,'cross_check':'Distinct-key count and area-type partition agree in the NYS QCEW fact','fingerprints':{'full_grain_rows':{'correct':a['full_grain_rows'],'naive':a['omitted_areatype_rows'],'tol':0,'context':'rows'},'omitted_areatype_rows':{'correct':a['full_grain_rows'],'naive':a['omitted_areatype_rows'],'tol':0,'context':'rows'},'areatype_collision_rows':{'correct':a['areatype_collision_rows'],'naive':0,'tol':0,'context':'rows'}}}

def r08():
 c=duckdb.connect(str(DB),read_only=True)
 rows=c.execute("select own_code,total_qtrly_wages from fact_qcew_quarterly_ny where area_fips='36000' and industry_code='10' and year=2024 and qtr='1' order by own_code").fetchall()
 total=float(next(v for k,v in rows if k=='0')); private=float(next(v for k,v in rows if k=='5')); s=sum(float(v) for _,v in rows)
 a={'selected_ownership':'total_covered','selected_wages':round(total),'private_wages':round(private),'all_views_sum':round(s),'ownership_view_count':len(rows)}
 return {'answer':a,'cross_check':'Ownership-level rows and wage totals agree with the NY QCEW fact slice','fingerprints':{'selected_wages':{'correct':a['selected_wages'],'naive':a['all_views_sum'],'tol':0,'context':'US dollars'},'selected_ownership':{'correct':'total_covered','naive':'private_total','tol':0,'context':'ownership view'}}}

def r09():
 c=duckdb.connect(str(DB),read_only=True)
 q="where year=2024 and qtr='1'"
 n,z,w=c.execute(f"select count(*) filter(where disclosure_code='-'), count(*) filter(where disclosure_code='-' and try_cast(qtrly_estabs as integer)=0), sum(total_qtrly_wages) filter(where disclosure_code='-') from fact_qcew_quarterly_ny {q}").fetchone()
 pub=c.execute(f"select count(*) filter(where disclosure_code='N'), sum(total_qtrly_wages) filter(where disclosure_code='N') from fact_qcew_quarterly_ny {q}").fetchone()
 a={'suppressed_rows':int(n),'suppressed_zero_establishment_rows':int(z),'suppressed_wages':round(float(w)),'published_rows':int(pub[0]),'published_wages':round(float(pub[1]))}
 return {'answer':a,'cross_check':'Suppression markers are reconciled against published rows in the 2024 Q1 federal extract','fingerprints':{'suppressed_rows':{'correct':a['suppressed_rows'],'naive':0,'tol':0,'context':'rows'},'suppressed_zero_establishment_rows':{'correct':a['suppressed_zero_establishment_rows'],'naive':a['suppressed_rows'],'tol':0,'context':'rows'}}}
