import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import sys

import duckdb


os.chdir(f"{_DATA_ROOT}/ny_labor_market")


def run(year=2024, month=1):
    month_s = f"{month:02d}"
    report_month = f"{year}-{month_s}"
    quarter = (month - 1) // 3 + 1
    con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)
    con.execute("set disabled_optimizers='statistics_propagation'")

    resident_rows = con.execute(
        """select value from fact_laus_monthly
           where area_code='CN3606100000000' and measure_code='05'
             and report_month=? order by series_id""",
        [report_month],
    ).fetchall()
    assert len(resident_rows) == 1 and resident_rows[0][0] is not None
    resident = int(round(float(resident_rows[0][0])))

    raw_rows = con.execute(
        """select l.value from fact_laus_monthly_ny l
           join xw_laus_series_area x on trim(l.series_id)=trim(x.series_id)
           where x.laus_area_code='CN3606100000000'
             and right(trim(l.series_id),3)='005' and l.report_month=?
           order by l.series_id""",
        [report_month],
    ).fetchall()
    assert len(raw_rows) == 1 and raw_rows[0][0] is not None
    raw_resident = int(round(float(raw_rows[0][0])))
    assert resident == raw_resident

    workplace_rows = con.execute(
        """select try_cast(MNTH1EMP as double) from fact_nys_qcew_quarterly
           where AREATYPE='County' and AREA='New York County' and NAICS='00'
             and Owner='Total Private and Government' and YEAR=? and QUARTER=?
           order by AREA, YEAR, QUARTER, NAICS, Owner""",
        [year, str(quarter)],
    ).fetchall()
    assert len(workplace_rows) == 1 and workplace_rows[0][0] is not None
    workplace = int(round(float(workplace_rows[0][0])))

    assert resident != workplace

    laus_rows = con.execute(
        """select count(*) from fact_laus_monthly
           where area_code='CN3606100000000' and measure_code='05'"""
    ).fetchone()[0]
    qcew_rows = con.execute(
        """select count(*) from fact_nys_qcew_quarterly
           where AREATYPE='County' and AREA='New York County' and NAICS='00'
             and Owner='Total Private and Government'"""
    ).fetchone()[0]
    assert laus_rows == 98
    assert qcew_rows == 103

    answer = {
        "resident_employment": resident,
        "workplace_jobs": workplace,
        "concept_note": "Resident employment counts people where they live; workplace jobs count covered positions at county establishments.",
        "gap_jobs_minus_people": workplace - resident,
    }
    fingerprints = {
        "laus_county_measure05_rows": {
            "correct": int(laus_rows), "naive": None, "tol": 0, "context": "LAUS rows"
        },
        "qcew_county_total_rows": {
            "correct": int(qcew_rows), "naive": None, "tol": 0, "context": "QCEW rows"
        },
        "resident_employment_people": {
            "correct": resident, "naive": workplace, "tol": 0, "context": "resident people"
        },
        "workplace_jobs_establishments": {
            "correct": workplace, "naive": resident, "tol": 0, "context": "workplace jobs"
        },
    }
    return {
        "task_id": "ny_labor_market.13",
        "answer": answer,
        "cross_check": "agree:LAUS curated measure-05 and raw series; QCEW MNTH1EMP county total",
        "fingerprints": fingerprints,
    }


if __name__ == "__main__":
    y, m = 2024, 1
    if len(sys.argv) == 3:
        y, m = int(sys.argv[1]), int(sys.argv[2])
    print(json.dumps(run(y, m), sort_keys=True, separators=(",", ":")))
