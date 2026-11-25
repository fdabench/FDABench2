import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb


def main():
    con = duckdb.connect(f'{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb', read_only=True)
    con.execute('SET threads=1')
    records = con.execute("SELECT deal_name, loan_seq_num, tm_state, from_state, n_loans, total_upb FROM portfolio_loans").fetchall()
    summaries, months, transitions = [], [], []
    for r in records:
        if r[2] is not None or r[3] is not None:
            transitions.append(r)
        elif r[1] is not None:
            months.append(r)
        elif r[0] is not None:
            summaries.append(r)
    assert len(records) == len(summaries) + len(months) + len(transitions)
    loans = sum(int(r[4]) for r in summaries)
    balance = sum(float(r[5]) for r in summaries)
    sql = con.execute("SELECT count(*), sum(try_cast(n_loans AS BIGINT)), sum(try_cast(total_upb AS DOUBLE)) FROM portfolio_loans WHERE tm_state IS NULL AND from_state IS NULL AND loan_seq_num IS NULL AND deal_name IS NOT NULL").fetchone()
    assert sql == (len(summaries), loans, balance)
    answer = dict(deal_summary_rows=len(summaries),loan_month_rows=len(months),transition_rows=len(transitions),
                  summary_loan_count=loans,summary_balance=round(balance, 2))
    naive = sum(r[0] is not None and r[1] is None for r in records)
    fingerprints = {'deal_summary_rows':dict(correct=len(summaries),naive=naive,tol=0,context='Deal-name classification before transition classification'),
                    'loan_month_rows':dict(correct=len(months),naive=len(records),tol=0,context='All portfolio records treated as loan months')}
    assert all(fp['correct'] != fp['naive'] for fp in fingerprints.values())
    print(json.dumps(dict(task_id='us_mortgage.24', answer=answer, fingerprints=fingerprints, cross_check='agree: independent aggregate reconciliation'), sort_keys=True))


if __name__ == '__main__':
    main()
