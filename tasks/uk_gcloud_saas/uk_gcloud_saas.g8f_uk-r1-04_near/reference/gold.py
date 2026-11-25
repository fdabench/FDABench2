"""Rerun the exposure's parsing and coverage procedure on the DWP quarter."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from decimal import Decimal, InvalidOperation
import duckdb

DB = f'{_DATA_ROOT}/uk_gcloud_saas/output/duckdb/uk_gcloud_saas.duckdb'
with duckdb.connect(DB, read_only=True) as con:
    con.execute('SET threads=1')
    rows = con.execute("SELECT amount_gbp FROM fact_dept_spend_over25k WHERE department='dwp' AND return_month_iso BETWEEN '2024-01' AND '2024-03' ORDER BY return_month_iso, amount_gbp").fetchall()

def parse(raw, clean=False):
    if raw is None:
        return None
    value = str(raw).strip()
    if clean:
        value = ''.join(value.replace('£', '').replace(',', '').split())
    try:
        result = Decimal(value)
        return result if result.is_finite() else None
    except InvalidOperation:
        return None

raw = [parse(row[0]) for row in rows]
clean = [parse(row[0], True) for row in rows]
included = sum(v is not None for v in clean)
rejected = sum(a is None and b is not None for a,b in zip(raw,clean))
review = len(rows)-included
money = lambda values: float(sum((v for v in values if v is not None),Decimal()).quantize(Decimal('.01')))
answer = dict(parsed_total_gbp=money(clean),included_rows=included,total_rows=len(rows),review_rows=review,findings=[dict(defect_kind='currency_formatted_amounts_rejected_by_direct_cast',location='fact_dept_spend_over25k.amount_gbp',magnitude=rejected),dict(defect_kind='missing_amount_values',location='fact_dept_spend_over25k.amount_gbp',magnitude=sum(v[0] is None for v in rows))])
fingerprints = {
    'parsed_total_gbp':dict(correct=answer['parsed_total_gbp'],naive=money(raw),tol=.01,context='Direct decimal conversion rejects currency-formatted amounts'),
    'included_rows':dict(correct=included,naive=sum(v is not None for v in raw),tol=0,context='Direct-cast coverage before currency normalization'),
    'review_rows':dict(correct=review,naive=sum(v is None for v in raw),tol=0,context='Direct-cast failures incorrectly treated as missing amounts'),
}
print(json.dumps(dict(task_id='uk_gcloud_saas.g8f_uk-r1-04_near',answer=answer,fingerprints=fingerprints),sort_keys=True,separators=(',',':')))
