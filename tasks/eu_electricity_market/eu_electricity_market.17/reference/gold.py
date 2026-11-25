import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import math
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/eu_electricity_market"
DB = os.path.join(SCENARIO, "output/duckdb/eu_electricity_market.duckdb")
TASK_ID = "eu_electricity_market.17"


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)

    scoped = """
        from fact_cross_border_flow_hourly f
        join dim_interconnector d using (interconnector_id)
        where d.in_scope = '1'
          and f.ts_utc >= '2023-04-01T00:00:00Z'
          and f.ts_utc <= '2026-03-31T23:00:00Z'
    """
    scoped_interconnectors = con.execute(
        "select count(*) from dim_interconnector where in_scope = '1'"
    ).fetchone()[0]
    all_interconnectors = con.execute("select count(*) from dim_interconnector").fetchone()[0]
    directed_rows = con.execute(f"select count(*) {scoped}").fetchone()[0]
    all_rows = con.execute("select count(*) from fact_cross_border_flow_hourly").fetchone()[0]
    groups = con.execute(
        f"select count(*) from (select f.interconnector_id, f.ts_utc {scoped} group by 1,2)"
    ).fetchone()[0]
    canonical_rows = con.execute(
        f"""
        select count(*) {scoped}
          and f.country_from_iso2 = d.country_a_iso2
          and f.country_to_iso2 = d.country_b_iso2
        """
    ).fetchone()[0]
    canonical_sql = con.execute(
        f"""
        select sum(abs(f.net_flow_mw)) {scoped}
          and f.country_from_iso2 = d.country_a_iso2
          and f.country_to_iso2 = d.country_b_iso2
        """
    ).fetchone()[0]
    naive_double_sql = con.execute(f"select sum(abs(f.net_flow_mw)) {scoped}").fetchone()[0]
    complete_year_groups = con.execute(
        f"""
        select count(*) from (
          select f.interconnector_id, f.ts_utc {scoped}
            and f.country_from_iso2 = d.country_a_iso2
            and f.country_to_iso2 = d.country_b_iso2
            and substr(f.ts_utc, 1, 4) in ('2024', '2025')
          group by 1,2
        )
        """
    ).fetchone()[0]
    min_ts, max_ts = con.execute(
        f"select min(f.ts_utc), max(f.ts_utc) {scoped}"
    ).fetchone()

    assert canonical_rows == groups
    assert min_ts == "2023-04-01T00:00:00Z" and max_ts == "2026-03-31T23:00:00Z"
    assert canonical_sql is not None and naive_double_sql is not None
    assert round(canonical_sql, 3) != round(naive_double_sql, 3)

    vals = con.execute(
        f"""
        select f.net_flow_mw {scoped}
          and f.country_from_iso2 = d.country_a_iso2
          and f.country_to_iso2 = d.country_b_iso2
        order by f.interconnector_id, f.ts_utc
        """
    ).fetchnumpy()["net_flow_mw"]
    py_total = math.fsum(abs(float(v)) for v in vals)
    assert round(py_total, 3) == round(canonical_sql, 3)

    def stable_sum(predicate="1=1"):
        rows = con.execute(
            f"""
            select f.net_flow_mw {scoped} and {predicate}
            order by f.interconnector_id, f.ts_utc, f.country_from_iso2, f.country_to_iso2
            """
        ).fetchnumpy()["net_flow_mw"]
        return math.fsum(abs(float(v)) for v in rows)

    stable_canonical = stable_sum(
        "f.country_from_iso2 = d.country_a_iso2 and f.country_to_iso2 = d.country_b_iso2"
    )
    stable_double = stable_sum()
    all_edge_rows = con.execute(
        """
        select f.net_flow_mw from fact_cross_border_flow_hourly f
        where f.country_from_iso2 < f.country_to_iso2
        order by f.interconnector_id, f.ts_utc, f.country_from_iso2, f.country_to_iso2
        """
    ).fetchnumpy()["net_flow_mw"]
    stable_all_edge = math.fsum(abs(float(v)) for v in all_edge_rows)
    stable_complete_year = stable_sum(
        "f.country_from_iso2 = d.country_a_iso2 and f.country_to_iso2 = d.country_b_iso2"
        " and substr(f.ts_utc, 1, 4) in ('2024', '2025')"
    )

    pair_count = con.execute(
        f"""
        select count(*) from (
          select f.interconnector_id, f.ts_utc {scoped}
          group by 1,2 having count(*) = 2
        )
        """
    ).fetchone()[0]
    max_pair_residual = con.execute(
        f"""
        select max(abs(a.net_flow_mw + b.net_flow_mw))
        from fact_cross_border_flow_hourly a
        join fact_cross_border_flow_hourly b
          on a.interconnector_id = b.interconnector_id
         and a.ts_utc = b.ts_utc
         and a.country_from_iso2 = b.country_to_iso2
         and a.country_to_iso2 = b.country_from_iso2
        join dim_interconnector d on a.interconnector_id = d.interconnector_id
        where d.in_scope = '1'
          and a.ts_utc >= '2023-04-01T00:00:00Z'
          and a.ts_utc <= '2026-03-31T23:00:00Z'
        """
    ).fetchone()[0]
    assert pair_count == groups
    assert max_pair_residual is not None

    answer = {
        "throughput": round(stable_canonical, 3),
        "interconnector_hours": int(groups),
        "scoped_interconnectors": int(scoped_interconnectors),
        "directed_rows": int(directed_rows),
        "complete_year_interconnector_hours": int(complete_year_groups),
        "direction_pair_max_residual_mw": round(max_pair_residual, 3),
    }
    fingerprints = {
        "scoped_interconnector_count": {
            "correct": int(scoped_interconnectors), "naive": int(all_interconnectors), "tol": 0,
            "context": "in-scope interconnectors"
        },
        "directed_in_scope_rows": {
            "correct": int(directed_rows), "naive": int(all_rows), "tol": 0,
            "context": "directed flow rows"
        },
        "undirected_interconnector_hours": {
            "correct": int(groups), "naive": int(directed_rows), "tol": 0,
            "context": "interconnector-hours"
        },
        "canonical_throughput_mwh": {
            "correct": round(stable_canonical, 4), "naive": round(stable_double, 4), "tol": 0.0001,
            "context": "MWh throughput"
        },
        "halved_direction_throughput_mwh": {
            "correct": round(stable_canonical, 4), "naive": round(stable_double / 2, 4), "tol": 0.0001,
            "context": "canonical versus halved bilateral magnitude MWh"
        },
        "all_edge_throughput_mwh": {
            "correct": round(stable_canonical, 4), "naive": round(stable_all_edge, 4), "tol": 0.0001,
            "context": "MWh throughput"
        },
        "complete_years_throughput_mwh": {
            "correct": round(stable_canonical, 4), "naive": round(stable_complete_year, 4), "tol": 0.0001,
            "context": "MWh throughput"
        },
        "paired_direction_groups": {
            "correct": int(pair_count), "naive": None, "tol": 0,
            "context": "paired flow groups"
        },
        "direction_pair_max_residual_mw": {
            "correct": round(max_pair_residual, 3), "naive": None, "tol": 0.001,
            "context": "MW direction residual"
        },
        "complete_years_interconnector_hours": {
            "correct": int(groups), "naive": int(complete_year_groups), "tol": 0,
            "context": "interconnector-hours"
        },
    }
    for fp in fingerprints.values():
        if fp["naive"] is not None:
            assert abs(float(fp["correct"]) - float(fp["naive"])) > fp["tol"]
    print(json.dumps({"task_id": TASK_ID, "answer": answer,
                      "cross_check": "agree:SQL canonical orientation and independent Python fsum",
                      "fingerprints": fingerprints}, separators=(",", ":")))


if __name__ == "__main__":
    main()
