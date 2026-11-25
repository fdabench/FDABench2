"""Runtime old-period roster calculations for AV-REV-01-P2."""
from g11v_gold_core import av_rev_01_pilot2_rosters
import duckdb
from sources import src

def av_rev_01_p2_result(role):
    """Compute an old-period station request under both documented rosters."""
    airport = {'p1': 'ATL', 'p2': 'JFK'}[role]
    rosters = av_rev_01_pilot2_rosters()
    path = 'datasets/flight_event/tables/bts_ontime/year=2023/2023-01.csv'
    with duckdb.connect() as con:
        rows = con.execute('''
            SELECT Reporting_Airline, count(*) AS scheduled,
                   sum(CAST(Cancelled AS DOUBLE)) AS cancelled,
                   sum(coalesce(CAST(DepDelayMinutes AS DOUBLE), 0)) AS delay_minutes
            FROM read_csv(?, all_varchar=true)
            WHERE CAST(FlightDate AS DATE) >= DATE '2023-01-01'
              AND CAST(FlightDate AS DATE) < DATE '2023-02-01'
              AND Origin = ?
            GROUP BY Reporting_Airline
        ''', [src(path, 'us_aviation_ops'), airport]).fetchall()
    answers = []
    for roster in rosters:
        selected = [row for row in rows if row[0] in roster['carriers']]
        scheduled = sum(row[1] for row in selected)
        cancelled = int(sum(row[2] for row in selected))
        answers.append({
            'scheduled_flights': scheduled,
            'cancelled_flights': cancelled,
            'cancellation_pct': round(100 * cancelled / scheduled, 6),
            'departure_delay_minutes': int(sum(row[3] for row in selected)),
        })
    answer, other = answers[0], answers[1]
    fingerprints = {
        field: {'correct': value, 'naive': other[field],
                'tol': 0.000001 if field == 'cancellation_pct' else 0.5}
        for field, value in answer.items()
    }
    return {
        'task_id': f'us_aviation_ops.g11u_av_rev_01_p{role[-1]}',
        'answer': answer,
        'fingerprints': fingerprints,
    }
