import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
from decimal import Decimal

os.chdir(f"{_DATA_ROOT}/eu_electricity_market")
DB = "output/duckdb/eu_electricity_market.duckdb"
con = duckdb.connect(DB, read_only=True)

source_rows = con.execute("SELECT count(*) FROM regulation_eurostat").fetchone()[0]
logical_observations = con.execute(
    "SELECT count(*) FROM (SELECT freq,nrg_bal,siec,geo,time FROM regulation_eurostat GROUP BY ALL)"
).fetchone()[0]
gwh_observations = con.execute(
    "SELECT count(*) FROM regulation_eurostat WHERE unit='GWH'"
).fetchone()[0]
def stable_total(where_clause):
    vals = con.execute(
        "SELECT value_terajoule FROM regulation_eurostat WHERE " + where_clause +
        " ORDER BY country_iso2, year, nrg_bal, siec, unit, geo, time"
    ).fetchall()
    return sum((Decimal(v) for (v,) in vals if v is not None), Decimal("0"))

gwh_total = stable_total("unit='GWH'")
mixed_total = stable_total("1=1")

assert source_rows == 319380
assert logical_observations == 106460
assert gwh_observations == logical_observations
assert gwh_total == Decimal("1237566867.356")
assert mixed_total == Decimal("5799219185.533")
assert abs(gwh_total - mixed_total) > 1.0

cases = [
    ("AT", 2023, "AFC", "BIOE"),
    ("AT", 2024, "AFC", "BIOE"),
    ("DE", 2023, "AFC", "E7000"),
    ("DE", 2024, "AFC", "E7000"),
    ("FR", 2023, "TI_E", "TOTAL"),
    ("FR", 2024, "TI_E", "TOTAL"),
    ("NO", 2023, "AFC", "G3000"),
    ("SE", 2024, "AFC", "G3000"),
]

def metric_sql(geo, year, flow, product):
    rows = con.execute(
        """SELECT TRY_CAST(value_terajoule AS DOUBLE)
           FROM regulation_eurostat
           WHERE country_iso2=? AND year=? AND nrg_bal=? AND siec=? AND unit='GWH'
           ORDER BY geo, time""",
        [geo, str(year), flow, product],
    ).fetchall()
    assert len(rows) == 1
    return rows[0][0]

validation_count = sum(metric_sql(*case) is not None for case in cases)
assert validation_count == len(cases) == 8
case_values = [metric_sql(*case) for case in cases]
expected_case_values = [62017.419, 62384.826, 463987.0, 471794.0, 2023863.6, 2021492.977, 8887.022, 5899.189]
for got, expected in zip(case_values, expected_case_values):
    assert abs(got - expected) < 1e-9

for case in cases:
    geo, year, flow, product = case
    raw = con.execute(
        """SELECT unit, TRY_CAST(value_terajoule AS DOUBLE)
           FROM regulation_eurostat
           WHERE country_iso2=? AND year=? AND nrg_bal=? AND siec=?
           ORDER BY unit""",
        [geo, str(year), flow, product],
    ).fetchall()
    assert [u for u, _ in raw] == ["GWH", "KTOE", "TJ"]
    assert dict(raw)["GWH"] == metric_sql(*case)

naive_validation_count = 0
assert naive_validation_count != validation_count
naive_unit = "TJ"
assert naive_unit != "GWh"

answer = {
    "metric_path": "submission/06/annual_energy_balance.sql",
    "unit": "GWh",
    "validation_count": int(validation_count),
    "logical_observations": int(logical_observations),
}
fingerprints = {
    "source_rows": {"correct": int(source_rows), "naive": None, "tol": 0, "context": "rows"},
    "logical_observations": {"correct": int(logical_observations), "naive": int(source_rows), "tol": 0, "context": "observations"},
    "gwh_observations": {"correct": int(gwh_observations), "naive": int(source_rows), "tol": 0, "context": "GWh rows"},
    "gwh_total": {"correct": float(gwh_total), "naive": float(mixed_total), "tol": 1e-3, "context": "GWh"},
    "validation_cases_pass": {"correct": int(validation_count), "naive": int(naive_validation_count), "tol": 0, "context": "validation cases"},
}
for ref, value, naive in zip(
    ["case_at_2023_gwh_row", "case_at_2024_gwh_row", "case_de_2023_gwh_row", "case_de_2024_gwh_row", "case_fr_2023_gwh_row", "case_fr_2024_gwh_row", "case_no_2023_gwh_row", "case_se_2024_gwh_row"],
    case_values,
    [290612.666, 292334.331, 2174235.901, 2210819.382, 9483793.505, 9472684.802, 41644.447, 27643.508],
):
    fingerprints[ref] = {"correct": float(value), "naive": naive, "tol": 0.001, "context": "GWh"}
print(json.dumps({"task_id": "eu_electricity_market.06", "answer": answer,
                  "cross_check": "agree:GWh-filtered SQL and independent unit-row selection",
                  "fingerprints": fingerprints}, separators=(",", ":")))
