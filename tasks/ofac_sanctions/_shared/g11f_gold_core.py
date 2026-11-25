"""Runtime reference calculations for the OFAC R2 supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from datetime import datetime
from pathlib import Path
import json
import re
import subprocess

import duckdb


def r2s_calendar(con, root, p, naive=False):
    year, category = p['year'], p['category']
    rows = con.execute("""
        WITH months AS (
            SELECT strftime(d, '%Y-%m') AS month
            FROM generate_series(make_date(?, 1, 1), make_date(?, 12, 1),
                                 INTERVAL '1 month') AS dates(d)
        )
        SELECT m.month, coalesce(cast(a.action_count AS INTEGER), 0),
               a.month IS NOT NULL
        FROM months m LEFT JOIN fact_action_counts_monthly a
          ON m.month = a.month AND a.action_category = ? ORDER BY m.month
    """, [year, year, category]).fetchall()
    if p['analysis'] == 'reconcile':
        evidence = dict(con.execute("""
            SELECT strftime(action_date, '%Y-%m'), count(*)
            FROM fact_recent_action WHERE year(action_date) = ?
            AND action_category = ? GROUP BY 1
        """, [year, category]).fetchall())
        assert all(n == evidence.get(month, 0) for month, n, present in rows)
    selected = [r for r in rows if r[2]] if naive else rows
    values = [r[1] for r in selected]
    if p['analysis'] == 'reconcile':
        quiet = [r[0] for r in selected if r[1] == 0]
        return dict(quiet_months=len(quiet), quiet_month_labels=quiet,
                    quiet_share_pct=round(100 * len(quiet) / len(selected), 6),
                    published_bulletins=sum(values))
    if p['analysis'] == 'forecast':
        mean = sum(values) / len(values)
        forecast = mean * p['forecast_months']
        fee = forecast * p['dollars_per_bulletin']
        return dict(monthly_rate=round(mean, 6),
                    projected_next_quarter=round(forecast, 6),
                    quarterly_cost_usd=round(fee, 2),
                    funding_decision='Within budget' if fee <= p['budget_usd']
                    else 'Additional funding needed')
    ordered = sorted(values)
    median = (ordered[(len(values) - 1) // 2] + ordered[len(values) // 2]) / 2
    return dict(median_monthly=median,
                low_activity_share_pct=round(100 * sum(v <= p['low_ceiling'] for v in values) / len(values), 6),
                peak_monthly=max(values), peak_to_median_gap=max(values) - median)


def r2s_topics(con, root, p, naive=False):
    predicate = "action_category = 'general_license'" if naive else "lower(short_title) LIKE '%general license%'"
    if p['analysis'] == 'badges':
        rows = con.execute(f"""
            SELECT badge_raw, count(*) AS n FROM fact_recent_action
            WHERE year(action_date) = ? AND {predicate}
            GROUP BY badge_raw ORDER BY n DESC, badge_raw
        """, [p['year']]).fetchall()
        badge, n = rows[0]
        return dict(leading_badge=badge, leading_badge_posts=n,
                    leading_badge_share_pct=round(100 * n / sum(row[1] for row in rows), 6),
                    badge_groups=len(rows))
    if p['analysis'] == 'quote':
        n = con.execute(f"SELECT count(*) FROM fact_recent_action WHERE year(action_date) = ? AND {predicate}",
                        [p['year']]).fetchone()[0]
        fee = n * p['dollars_per_bulletin']
        return dict(bulletins=n, review_cost_usd=fee,
                    budget_balance_usd=p['budget_usd'] - fee,
                    funding_decision='Within budget' if fee <= p['budget_usd']
                    else 'Additional funding needed')
    rows = con.execute(f"""
        SELECT quarter(action_date) AS quarter, count(*) AS n FROM fact_recent_action
        WHERE year(action_date) = ? AND {predicate}
        GROUP BY 1 ORDER BY n DESC, quarter
    """, [p['year']]).fetchall()
    peak = rows[0]
    minimum = min(row[1] for row in rows) if len(rows) == 4 else 0
    return dict(busiest_quarter=f'Q{peak[0]}', peak_bulletins=peak[1],
                quietest_bulletins=minimum, seasonal_spread=peak[1] - minimum)


def r2s_enforcement(con, root, p, naive=False):
    if p['analysis'] == 'case':
        path, action, penalty = con.execute("""
            SELECT case_pdf_path, action_type, penalty_amount_usd
            FROM fact_enforcement_settlement WHERE year = ? AND respondent_name = ?
        """, [p['year'], p['respondent']]).fetchone()
        text = subprocess.check_output(['pdftotext', '-layout', str(root / path), '-'], text=True)
        text = ' '.join(text.split())
        finding = re.search(r'issued a (Finding of Violation)', text, re.I)
        assert finding and re.search(r'in lieu of a civil monetary penalty', text, re.I)
        payments = re.search(r'processed ([\d,]+) outgoing payments', text)
        start = re.search(r'Between ([A-Z][a-z]+ \d+, \d{4}) and', text)
        return dict(action_outcome='Settlement' if naive and action == 'settlement' else finding.group(1),
                    assessed_usd=penalty if naive else 0,
                    payment_count=int(payments.group(1).replace(',', '')),
                    conduct_start=datetime.strptime(start.group(1), '%B %d, %Y').date().isoformat())
    values = [row[0] for row in con.execute("""
        SELECT penalty_amount_usd FROM fact_enforcement_settlement
        WHERE settlement_date >= cast(? AS DATE) AND settlement_date < cast(? AS DATE)
    """, [p['start'], p['end']]).fetchall()]
    values = [v for v in values if v is not None] if naive else [v if v is not None else 0 for v in values]
    if p['analysis'] == 'mean':
        mean = sum(values) / len(values)
        return dict(avg_disposition_usd=round(mean, 2),
                    total_assessments_usd=round(sum(values), 2),
                    dispositions_reviewed=len(values),
                    planning_band='Within allowance' if mean <= p['allowance_usd'] else 'Above allowance')
    values.sort()
    median = (values[(len(values) - 1) // 2] + values[len(values) // 2]) / 2
    return dict(median_assessment_usd=round(median, 2), largest_assessment_usd=max(values),
                median_to_max_pct=round(100 * median / max(values), 6), ranked_cases=len(values))


def r2s_run(private_path, routine, parameters):
    task_dir = Path(private_path).resolve().parents[1]
    task = json.loads((task_dir / 'task.json').read_text())
    fields = task['deliverable']['answer_spec']['fields']
    root = Path(f'{_DATA_ROOT}/ofac_sanctions')
    calculate = {'calendar': r2s_calendar, 'topics': r2s_topics, 'enforcement': r2s_enforcement}[routine]
    with duckdb.connect(str(root / 'output/duckdb/ofac_sanctions.duckdb'), read_only=True) as con:
        answer = calculate(con, root, parameters)
        naive = calculate(con, root, parameters, naive=True)
    fingerprints = {
        field: dict(correct=value, naive=naive[field], tol=fields[field].get('tolerance', 0),
                    context={'calendar': 'Averages and distributions over stored active months omit quiet calendar months.',
                             'topics': 'Filtering the licensing category misses licensing coverage under other publication badges.',
                             'enforcement': 'The structured settlement label and missing penalty do not encode the documented nonmonetary disposition.'}[routine])
        for field, value in answer.items() if value != naive[field]
    }
    print(json.dumps(dict(task_id=task['task_id'], answer=answer, fingerprints=fingerprints),
                     sort_keys=True, separators=(',', ':'), allow_nan=False))
