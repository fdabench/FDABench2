"""IO helpers for the eight individually authored A9f NYC rebuilds."""
import html
import json
import re
import subprocess
from decimal import Decimal
from pathlib import Path
import duckdb
from sources import src as _src


def source(relative):
    return _src(relative, scenario='nyc_urban_mobility')


def connection():
    con = duckdb.connect(source('duckdb/nyc_urban_mobility.duckdb'), read_only=True)
    con.execute('SET threads=2')
    return con


def document(name):
    path = source('documents/regulation/' + name)
    if path.endswith('.pdf'):
        text = subprocess.check_output(['pdftotext', '-layout', path, '-'], text=True)
    else:
        text = Path(path).read_text()
        text = re.sub(r'<script\b[^>]*>.*?</script>', '', text, flags=re.S | re.I)
        text = html.unescape(re.sub(r'<[^>]+>', ' ', text))
    return re.sub(r'\s+', ' ', text).strip()


def money(value):
    return float(round(Decimal(value), 2))


def fingerprint(correct, naive=None, tol=0, context='rows'):
    if naive is not None:
        assert abs(float(correct) - float(naive)) > tol
    return dict(correct=correct, naive=naive, tol=tol, context=context)


def emit(task_id, answer, fingerprints, cross_check):
    print(json.dumps(dict(task_id=task_id, answer=answer, fingerprints=fingerprints,
                         cross_check=cross_check), sort_keys=True, separators=(',', ':')))


def quarter_reconciliation(borough, year):
    """Run the existing JIT-02 aggregation and expose its coverage audit.

    The original shared computation remains unchanged; this wrapper makes the
    recurring handoff reconcile selected-borough rows with the matched city
    denominator and the unmapped pickup rows.
    """
    from jit_core import compute

    answer, fingerprints, checks = compute(borough, year)
    answer.pop('borough', None)
    answer.pop('year', None)
    answer['selected_borough_rows'] = checks['borough_rows']
    answer['matched_city_rows'] = checks['city_rows']
    answer['unmapped_pickup_rows'] = checks['unmatched_pickup_rows']
    fingerprints['selected_borough_rows'] = fingerprint(
        checks['borough_rows'], fingerprints['pickup_borough_rows']['naive'], 0, 'trips')
    fingerprints['matched_city_rows'] = fingerprint(
        checks['city_rows'], checks['source_rows'], 0, 'trips')
    fingerprints['unmapped_pickup_rows'] = fingerprint(
        checks['unmatched_pickup_rows'], 0, 0, 'trips')
    return answer, fingerprints, checks
