import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re
from pathlib import Path
import duckdb

os.chdir(f"{_DATA_ROOT}/us_aviation_ops")
DB = "output/duckdb/us_aviation_ops.duckdb"
DOC = Path("output/documents/data_access_policy/faa_14cfr47_registry.html")

html = DOC.read_text(encoding="utf-8")
section_match = re.search(r'<h4[^>]*>§ 47\.40.*?</h4>(.*?)(?=<h4|</body>)', html, re.S)
assert section_match, "FAA §47.40 section missing"
section_html = section_match.group(0)
plain_section = re.sub(r"<[^>]+>", " ", section_html)
plain_section = re.sub(r"\s+", " ", plain_section).strip()
assert re.search(r"expires seven years after the last day of the month in which it is issued", plain_section, re.I)
assert re.search(r"expiration date", plain_section, re.I)
term_rule = "SEVEN_YEARS_AFTER_LAST_DAY_OF_ISSUE_MONTH"
validity_field = "expiration_date"

con = duckdb.connect(DB, read_only=True)
total, documented, naive, expired = con.execute("""
    SELECT count(*)::BIGINT,
           sum(CASE WHEN expiration_date >= snapshot_date THEN 1 ELSE 0 END)::BIGINT,
           sum(CASE WHEN registration_date >= snapshot_date - INTERVAL '7 years' THEN 1 ELSE 0 END)::BIGINT,
           sum(CASE WHEN expiration_date < snapshot_date OR expiration_date IS NULL THEN 1 ELSE 0 END)::BIGINT
    FROM dim_aircraft_registry
""").fetchone()
assert total == documented + expired
assert total == 314545
assert documented == 306553
assert naive == 175628
assert expired == 7992

y19_doc, y19_naive = con.execute("""
    SELECT sum(CASE WHEN expiration_date >= snapshot_date THEN 1 ELSE 0 END)::BIGINT,
           sum(CASE WHEN registration_date >= snapshot_date - INTERVAL '7 years' THEN 1 ELSE 0 END)::BIGINT
    FROM dim_aircraft_registry WHERE extract(year FROM registration_date) = 2019
""").fetchone()
y20_doc, y20_naive = con.execute("""
    SELECT sum(CASE WHEN expiration_date >= snapshot_date THEN 1 ELSE 0 END)::BIGINT,
           sum(CASE WHEN registration_date >= snapshot_date - INTERVAL '7 years' THEN 1 ELSE 0 END)::BIGINT
    FROM dim_aircraft_registry WHERE extract(year FROM registration_date) = 2020
""").fetchone()
suite_counts = {}
for year in (2018, 2019, 2020, 2024):
    d, n = con.execute(f"""
        SELECT sum(CASE WHEN expiration_date >= snapshot_date THEN 1 ELSE 0 END)::BIGINT,
               sum(CASE WHEN registration_date >= snapshot_date - INTERVAL '7 years' THEN 1 ELSE 0 END)::BIGINT
        FROM dim_aircraft_registry WHERE extract(year FROM registration_date) = {year}
    """).fetchone()
    assert d is not None and n is not None and d != n
    suite_counts[year] = (int(d), int(n))
assert y19_doc == 14424 and y19_naive == 6982
assert y20_doc == 15748 and y20_naive == 15754
assert suite_counts[2018] == (12150, 0)
assert suite_counts[2024] == (29195, 29196)
assert documented != naive

cross = con.execute("""
    SELECT count(*)::BIGINT FROM dim_aircraft_registry
    WHERE NOT (expiration_date < snapshot_date)
""").fetchone()[0]
assert cross == documented

fingerprints = {
    "registry_section_47_40_characters": {"correct": len(section_html), "naive": None, "tol": 0, "context": "characters"},
    "registry_total_rows": {"correct": int(total), "naive": None, "tol": 0, "context": "rows"},
    "current_valid_expiration_rows": {"correct": int(documented), "naive": int(naive), "tol": 0, "context": "rows"},
    "expired_registry_rows": {"correct": int(expired), "naive": int(total - naive), "tol": 0, "context": "rows"},
    "registration_year_2019_valid_rows": {"correct": int(y19_doc), "naive": int(y19_naive), "tol": 0, "context": "rows"},
    "registration_year_2020_valid_rows": {"correct": int(y20_doc), "naive": int(y20_naive), "tol": 0, "context": "rows"}
}
for ref, fp in fingerprints.items():
    if fp["naive"] is not None:
        assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

answer = {"term_rule": term_rule, "validity_field": validity_field}
print(json.dumps({"task_id": "us_aviation_ops.14", "answer": answer,
                  "cross_check": "agree:§47.40 authority text and independent expiration-date count",
                  "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
