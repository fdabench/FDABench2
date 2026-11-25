import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import conn, statewide_profile
from sources import src

def run():
    with open(src("documents/methodology/round4_acs_2019_2023_lmi_refresh_notice.md", scenario="us_mortgage"), encoding="utf-8") as evidence:
        notice = evidence.read()
        assert "acs_year = 2023" in notice
    c = conn()
    old_n, old_p, _, _ = statewide_profile(2022)
    new_n, new_p, _, _ = statewide_profile(2023)
    shared = c.execute("""
      SELECT COUNT(*) FROM (
        SELECT DISTINCT census_tract FROM origination_hmda WHERE acs_year = '2022'
        INTERSECT
        SELECT DISTINCT census_tract FROM origination_hmda WHERE acs_year = '2023'
      )
    """).fetchone()[0]
    answer = {'tract_count': new_n, 'resident_population': new_p, 'removed_tracts': old_n-new_n, 'shared_tracts': shared}
    naive = {'tract_count': old_n, 'resident_population': old_p, 'removed_tracts': 0, 'shared_tracts': old_n}
    fp = {k:{'correct':answer[k], 'naive':naive[k], 'tol':0, 'context':k} for k in answer}
    return {'task_id':'us_mortgage.g11q_mtg_rev_01_c','answer':answer,'fingerprints':fp}
print(json.dumps(run(), sort_keys=True, separators=(',',':')))
