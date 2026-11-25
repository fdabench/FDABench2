import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb"
c = duckdb.connect(DB, read_only=True)
c.execute("SET threads = 1")
TASK_ID = 'us_mortgage.g11w_32'

conflicts = c.execute("""SELECT count(*) FROM (
 SELECT census_tract_id FROM geography_communities GROUP BY 1
 HAVING count(DISTINCT total_population)>1 OR count(DISTINCT below_poverty)>1
 OR count(DISTINCT poverty_universe)>1)""").fetchone()[0]
assert conflicts == 0
query = "SELECT sum(try_cast(total_population AS BIGINT)), sum(try_cast(below_poverty AS BIGINT)), sum(try_cast(poverty_universe AS BIGINT)) FROM {}"
profile = '(SELECT census_tract_id, max(total_population) AS total_population, max(below_poverty) AS below_poverty, max(poverty_universe) AS poverty_universe FROM geography_communities GROUP BY census_tract_id)'
n,p,u = c.execute(query.format(profile)).fetchone()
wrong_n,wrong_p,wrong_u = c.execute(query.format('geography_communities')).fetchone()
answer = dict(community_population=n, poverty_population=p, poverty_universe=u, poverty_rate_pct=round(100*p/u,2))
naive = dict(community_population=wrong_n,poverty_population=wrong_p,poverty_universe=wrong_u,poverty_rate_pct=round(100*wrong_p/wrong_u,2))
tolerances = dict(poverty_rate_pct=0.01)

fingerprints = {key: {"correct": value, "naive": naive.get(key), "tol": tolerances.get(key, 0), "context": key} for key, value in answer.items()}
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
