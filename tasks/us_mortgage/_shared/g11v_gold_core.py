import duckdb
from sources import src

def conn():
 c=duckdb.connect(src('duckdb/us_mortgage.duckdb','us_mortgage'),read_only=True); c.execute('set threads=1'); return c

def agg(year, county=None):
 c=conn(); p="" if county is None else " AND substr(census_tract::varchar,1,5)='"+county+"'"
 return c.execute(f"select count(distinct census_tract), sum(total_population) from read_csv_auto(?) where acs_year={year}{p}",[src('datasets/origination/hmda/ext_acs_tract.csv', 'us_mortgage')]).fetchone()

def statewide_profile(year):
    c = conn()
    return c.execute("""
        SELECT COUNT(DISTINCT census_tract)::BIGINT,
               SUM(CAST(total_population AS BIGINT))::BIGINT,
               COUNT(DISTINCT census_tract) FILTER (WHERE CAST(median_household_income AS DOUBLE) < 50000)::BIGINT,
               SUM(CAST(total_population AS BIGINT)) FILTER (WHERE CAST(median_household_income AS DOUBLE) < 50000)::BIGINT
        FROM origination_hmda WHERE acs_year = ?
    """, [str(year)]).fetchone()

def county_profile(year, prefix):
    c = conn()
    return c.execute("""
        SELECT COUNT(DISTINCT census_tract)::BIGINT,
               SUM(CAST(total_population AS BIGINT))::BIGINT,
               AVG(CAST(total_population AS DOUBLE)),
               COUNT(DISTINCT census_tract) FILTER (WHERE CAST(median_household_income AS DOUBLE) < 50000)::BIGINT
        FROM origination_hmda
        WHERE acs_year = ? AND substr(census_tract::VARCHAR, 1, 5) = ?
    """, [str(year), prefix]).fetchone()
