import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"

with duckdb.connect(DB, read_only=True) as c:
    pairs = c.execute("""
        WITH prices AS (
            SELECT location_desc, short_desc, domain_desc, domaincat_desc,
                   prodn_practice_desc, util_practice_desc, Value,
                   CASE reference_period_desc WHEN 'JAN' THEN 1 WHEN 'FEB' THEN 2
                       WHEN 'MAR' THEN 3 WHEN 'APR' THEN 4 WHEN 'MAY' THEN 5 WHEN 'JUN' THEN 6 END AS month
            FROM fact_nass_annual_production
            WHERE commodity_desc='WHEAT' AND location_desc IN ('IDAHO','MONTANA')
              AND year=2023 AND statisticcat_desc='PRICE RECEIVED' AND unit_desc='$ / BU'
              AND reference_period_desc IN ('JAN','FEB','MAR','APR','MAY','JUN')
        )
        SELECT p.location_desc, p.short_desc, p.month, p.Value, q.Value
        FROM prices p JOIN prices q
          ON p.location_desc=q.location_desc AND p.short_desc=q.short_desc
         AND p.domain_desc=q.domain_desc AND p.domaincat_desc=q.domaincat_desc
         AND p.prodn_practice_desc IS NOT DISTINCT FROM q.prodn_practice_desc
         AND p.util_practice_desc IS NOT DISTINCT FROM q.util_practice_desc
         AND q.month=p.month+1
        ORDER BY p.location_desc, p.short_desc, p.month
    """).fetchall()
assert pairs and len({r[:3] for r in pairs})==len(pairs)
usable = [(state,new-old) for state,_,_,old,new in pairs if old is not None and new is not None]
assert usable
states = sorted({r[0] for r in pairs})
answer = {
    'matched_pairs':len(usable), 'unpriced_pairs':len(pairs)-len(usable),
    'mean_change':round(sum(v for _,v in usable)/len(usable),6),
    'rising_pairs':sum(v>0 for _,v in usable),
    'state_changes':[{'state':s,'matched_pairs':sum(st==s for st,_ in usable),
        'mean_change':round(sum(v for st,v in usable if st==s)/sum(st==s for st,_ in usable),6),
        'rising_pairs':sum(v>0 for st,v in usable if st==s)} for s in states],
}
naive = [(new if new is not None else 0)-(old if old is not None else 0) for _,_,_,old,new in pairs]
fingerprints = {k:{'correct':v,'naive':None,'tol':0} for k,v in answer.items()}
fingerprints['matched_pairs']['naive'] = len(pairs)
fingerprints['mean_change']['naive'] = round(sum(naive)/len(naive),6)
fingerprints['rising_pairs']['naive'] = sum(v>0 for v in naive)

print(json.dumps({"task_id": "us_agriculture_commodities.g11w_09", "answer": answer, "fingerprints": fingerprints}, sort_keys=True))
