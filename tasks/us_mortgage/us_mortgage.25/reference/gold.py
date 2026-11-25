import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb


def main():
    con = duckdb.connect(f'{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb', read_only=True)
    con.execute('SET threads=1')
    con.execute("CREATE TEMP VIEW calendar AS SELECT d::DATE AS d FROM generate_series(DATE '2024-01-01',DATE '2024-12-31', INTERVAL 1 DAY) t(d)")
    con.execute("CREATE TEMP VIEW rates AS SELECT try_cast(date AS DATE) d, avg(try_cast(MORTGAGE30US AS DOUBLE)) rate FROM macro WHERE try_cast(MORTGAGE30US AS DOUBLE) IS NOT NULL GROUP BY 1")
    calendar = con.execute("SELECT c.d, r.rate FROM calendar c LEFT JOIN rates r USING(d) ORDER BY c.d").fetchall()
    observed = [r for _,r in calendar if r is not None]
    sql = con.execute("SELECT count(*), count(rate), avg(rate), max(rate) FROM calendar LEFT JOIN rates USING(d)").fetchone()
    assert sql[:2] == (len(calendar), len(observed))
    assert abs(sql[2] - sum(observed)/len(observed)) < 1e-10
    answer = dict(calendar_rows=len(calendar), observed_dates=len(observed), unavailable_dates=len(calendar)-len(observed),
                  mean_observed_rate=round(sum(observed)/len(observed),6), maximum_observed_rate=max(observed))
    naive = con.execute("SELECT count(*) FROM calendar c LEFT JOIN macro m ON c.d=try_cast(m.date AS DATE)").fetchone()[0]
    naive_coverage = con.execute("SELECT count(DISTINCT c.d) FROM calendar c JOIN macro m ON c.d=try_cast(m.date AS DATE)").fetchone()[0]
    fingerprints = {'calendar_rows':dict(correct=len(calendar),naive=naive,tol=0,context='Unrestricted macro-date join'),
                    'observed_dates':dict(correct=len(observed),naive=naive_coverage,tol=0,context='Any macro observation treated as mortgage-rate coverage')}
    assert all(fp['correct'] != fp['naive'] for fp in fingerprints.values())
    print(json.dumps(dict(task_id='us_mortgage.25', answer=answer, fingerprints=fingerprints, cross_check='agree: independent aggregate reconciliation'), sort_keys=True))


if __name__ == '__main__':
    main()
