import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb


def main():
    con = duckdb.connect(f'{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb', read_only=True)
    con.execute('SET threads=1')
    rows = con.execute("SELECT complaint_id, company FROM events_complaints").fetchall()
    companies = {}
    for cid, company in rows:
        if cid is not None:
            companies.setdefault(company, set()).add(cid)
    ranking = sorted(companies.items(), key=lambda x: (-len(x[1]), x[0] or ''))
    leader, ids = ranking[0]
    entities = len({cid for cid, _ in rows if cid is not None})
    missing = sum(cid is None for cid, _ in rows)
    repeated = len(rows) - missing - entities
    sql = con.execute("SELECT company, count(DISTINCT complaint_id) n FROM events_complaints WHERE complaint_id IS NOT NULL GROUP BY company ORDER BY n DESC, company LIMIT 1").fetchone()
    assert sql == (leader, len(ids))
    answer = dict(leading_company=leader, leading_cases=len(ids), total_cases=entities,
                  leading_share_pct=round(len(ids)/entities*100, 6), intake_reconciliation_exceptions=missing,
                  case_reconciliation_adjustment=repeated)
    naive = sum(company == leader for _, company in rows)
    fingerprints = {'leading_cases':dict(correct=len(ids),naive=naive,tol=0,context='Leading company case concentration'),
                    'total_cases':dict(correct=entities,naive=len(rows),tol=0,context='Feed records counted as cases')}
    assert all(fp['correct'] != fp['naive'] for fp in fingerprints.values())
    print(json.dumps(dict(task_id='us_mortgage.23', answer=answer, fingerprints=fingerprints, cross_check='agree: independent aggregate reconciliation'), sort_keys=True))


if __name__ == '__main__':
    main()
