"""Runtime duration assessments for old-period UK-REV-01 requests."""
import datetime as dt
import json
from pathlib import Path

import duckdb

from sources import src
from g11v_gold_core import uk_rev_01_assess, uk_rev_01_date, uk_rev_01_terms


def uk_rev_01_old(task_path):
    task = json.loads(Path(task_path).read_text())
    request = task['term_request']
    awarded = dt.date.fromisoformat(request['award_date'])
    with duckdb.connect(src('duckdb/uk_gcloud_saas.duckdb', 'uk_gcloud_saas'), read_only=True) as con:
        frameworks = con.execute(
            'SELECT framework_id, start_date, end_date FROM dim_framework'
        ).fetchall()
    active = [
        (framework_id, uk_rev_01_date(start), uk_rev_01_date(end, end=True))
        for framework_id, start, end in frameworks
        if uk_rev_01_date(start) <= awarded <= uk_rev_01_date(end, end=True)
    ]
    if len(active) != 1:
        raise ValueError('Award date must identify one governing framework')
    generation = active[0][0].removeprefix('g-cloud-')
    other = {'10': '14', '14': '10'}[generation]
    fields = task['deliverable']['answer_spec']['fields']
    assessed = uk_rev_01_assess(request, uk_rev_01_terms(generation), True)
    counterfactual = uk_rev_01_assess(request, uk_rev_01_terms(other), True)
    answer = {field: assessed[field] for field in fields}
    context = (
        'Apply G-Cloud ' + other + ' duration terms to the same proposal, '
        'holding award eligibility fixed; the framework register selects G-Cloud '
        + generation + ' for the award date.'
    )
    fingerprints = {
        field: {
            'correct': value,
            'naive': counterfactual[field],
            'tol': fields[field].get('tolerance', 0),
            'context': context,
        }
        for field, value in answer.items()
    }
    return {'task_id': task['task_id'], 'answer': answer, 'fingerprints': fingerprints}


def print_uk_rev_01_old(task_path):
    print(json.dumps(uk_rev_01_old(task_path), sort_keys=True, separators=(',', ':')))
