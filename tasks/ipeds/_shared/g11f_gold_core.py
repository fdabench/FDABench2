"""Runtime references for the IPEDS R2 supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import re
import subprocess

import duckdb
import openpyxl


def r2s_workspace():
    return Path(_DATA_ROOT) / "ipeds"


def r2s_pdf(name):
    path = r2s_workspace() / "output/documents/schema_spec" / name
    return " ".join(subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True).split())


def r2s_raw(component, year):
    path = r2s_workspace() / f"output/datasets/raw/{component}/year={year}/part-0.parquet"
    return f"read_parquet('{path}')"


def r2s_number(column):
    return f"try_cast({column} AS DOUBLE)"


def r2s_fingerprints(answer, naive, context):
    return {
        field: {"correct": value, "naive": naive[field],
                "tol": 0.01 if isinstance(value, float) else 0.1,
                "context": context}
        for field, value in answer.items()
        if isinstance(value, (int, float)) and value != naive[field]
    }


def r2s_branches(role):
    text = r2s_pdf("ipeds_2024_25_academic_libraries_package.pdf")
    match = re.search(r"EXCLUDE THE (MAIN OR CENTRAL LIBRARY)\.", text)
    if not match:
        raise ValueError("Library coverage instruction not found")
    central = 1
    connection = duckdb.connect()
    if role == "src":
        branch = connection.execute(
            f"SELECT {r2s_number('LBRANCH')} FROM {r2s_raw('AL', 2022)} WHERE UNITID='166027'"
        ).fetchone()[0]
        def summarize(offset):
            return {"central_outlets": offset, "satellite_outlets": int(branch),
                    "network_outlets": int(branch + offset),
                    "satellite_percentage": round(100 * branch / (branch + offset), 6)}
        answer, naive = summarize(central), summarize(0)
    else:
        state = "TX" if role == "t1" else "CA"
        control = "AND try_cast(h.CONTROL AS INTEGER)=1" if role == "t1" else ""
        query = f"""SELECT {r2s_number('a.LBRANCH')} AS branches
          FROM {r2s_raw('AL', 2024)} a JOIN {r2s_raw('HD', 2024)} h USING (UNITID)
          WHERE h.STABBR='{state}' {control} AND {r2s_number('a.LBRANCH')}>=0"""
        def summarize(offset):
            if role == "t1":
                total = int(connection.execute(f"SELECT sum(branches+{offset}) FROM ({query})").fetchone()[0])
                return {"outlets_to_cover": total, "setup_usd": total * 120,
                        "annual_license_usd": total * 30, "first_year_usd": total * (120 + 30)}
            n, qualifying, average = connection.execute(f"""SELECT count(*),
                count(*) FILTER (WHERE branches+{offset}>=3), avg(branches+{offset})
                FROM ({query})""").fetchone()
            return {"institutions_assessed": n, "qualifying_networks": qualifying,
                    "qualifying_percentage": round(100 * qualifying / n, 6),
                    "mean_outlets": round(average, 6)}
        answer, naive = summarize(central), summarize(0)
    connection.close()
    return answer, naive, "Use the reported branch count as the entire library network, omitting its central outlet."


def r2s_gr_offset():
    path = r2s_workspace() / "output/documents/survey_methodology/07_student_cohorts_and_subgroups.md"
    text = path.read_text()
    match = re.search(r"For 4-year institutions, the current-year GR FTFT DGCS cohort should align to the GR200 cohort in (\w+) future data collection years", text)
    if not match:
        raise ValueError("Four-year cohort alignment instruction not found")
    return {"one": 1, "two": 2, "three": 3}[match.group(1)]


def r2s_gr_rows(year, grtype):
    return f"""SELECT * FROM {r2s_raw('GR', year)}
       WHERE try_cast(GRTYPE AS INTEGER)={grtype} AND try_cast(SECTION AS INTEGER)=1
         AND try_cast(COHORT AS INTEGER)=1 AND try_cast(LINE AS INTEGER)=999"""


def r2s_cohorts(role):
    offset = r2s_gr_offset()
    connection = duckdb.connect()
    if role == "src":
        release = 2023
        endpoint = connection.execute(f"SELECT year FROM {r2s_raw('GR200', release)} WHERE UNITID='166027' AND {r2s_number('BAAC200')}>0").fetchone()[0]
        def summarize(lag):
            year = endpoint - lag
            total, men, women = connection.execute(f"SELECT {r2s_number('GRTOTLT')}, {r2s_number('GRTOTLM')}, {r2s_number('GRTOTLW')} FROM ({r2s_gr_rows(year, 2)}) WHERE UNITID='166027'").fetchone()
            return {"earlier_collection_year": year, "adjusted_cohort": int(total),
                    "cohort_men": int(men), "cohort_women": int(women)}
        answer, naive = summarize(offset), summarize(0)
    else:
        release = 2024
        def summarize(lag):
            joined = f"""FROM {r2s_raw('GR200', release)} e
                JOIN ({r2s_gr_rows(release-lag, 3)}) g USING (UNITID)
                WHERE {r2s_number('e.BAAC200')}>0"""
            if role == "t1":
                total, men, women = connection.execute(f"""SELECT sum({r2s_number('g.GRTOTLT')}),
                    sum({r2s_number('g.GRTOTLM')}), sum({r2s_number('g.GRTOTLW')})
                    {joined} AND {r2s_number('e.BAGR200')}>=80""").fetchone()
                return {"earlier_completers": int(total), "male_completers": int(men),
                        "female_completers": int(women), "female_percentage": round(100 * women / total, 6)}
            unitid, black, total, final = connection.execute(f"""SELECT g.UNITID,
                {r2s_number('g.GRBKAAT')} AS black, {r2s_number('g.GRTOTLT')}, {r2s_number('e.BANC200')}
                {joined} AND {r2s_number('e.BANC200')}>=1000
                ORDER BY black DESC, try_cast(g.UNITID AS BIGINT) ASC LIMIT 1""").fetchone()
            return {"institution_id": unitid, "black_completers": int(black),
                    "black_percentage": round(100 * black / total, 6), "final_completers": int(final)}
        answer, naive = summarize(offset), summarize(0)
    connection.close()
    return answer, naive, "Join GR and GR200 from the same collection year, substituting a later entering cohort's earlier outcomes."


def r2s_completion_codes():
    text = r2s_pdf("ipeds_2024_25_completions_package.pdf")
    instruction = re.search(r"Double Majors - When a student receives a single degree.*?report the degree in one program \((\d+)st major\)", text)
    if not instruction:
        raise ValueError("Degree versus major instruction not found")
    path = r2s_workspace() / "output/documents/schema_spec/data_dictionary/C2024_a_dict.xlsx"
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    labels = {(row[1], row[3]): str(row[2]) for row in workbook["Frequencies"].values if len(row) > 3}
    workbook.close()
    first = labels[("MAJORNUM", "First major")]
    if first != instruction.group(1):
        raise ValueError("Completion package and dictionary disagree")
    return first, labels[("MAJORNUM", "Second major")], labels[("AWLEVEL", "Bachelor's degree")], labels[("CIPCODE", "Grand total")]


def r2s_awards(role):
    first, second, bachelor, total_code = r2s_completion_codes()
    connection = duckdb.connect()
    def rows(year):
        return f"""SELECT UNITID, trim(MAJORNUM) AS major,
            {r2s_number('CTOTALT')} AS awards, {r2s_number('CTOTALM')} AS men,
            {r2s_number('CTOTALW')} AS women FROM {r2s_raw('C_A', year)}
            WHERE try_cast(AWLEVEL AS INTEGER)={int(bachelor)}
              AND try_cast(CIPCODE AS DOUBLE)={float(total_code)}"""
    if role == "src":
        records = connection.execute(f"SELECT major, awards FROM ({rows(2022)}) WHERE UNITID='243744'").fetchall()
        counts = dict(records)
        degrees, secondary = counts[first], counts[second]
        def summarize(base):
            return {"conferred_degrees": int(base), "secondary_specializations": int(secondary),
                    "recorded_specializations": int(degrees + secondary),
                    "secondary_per_hundred_degrees": round(100 * secondary / base, 6)}
        answer, naive = summarize(degrees), summarize(degrees + secondary)
    else:
        state = "TX" if role == "t1" else "CA"
        def summarize(primary_only):
            predicate = f"AND a.major='{first}'" if primary_only else f"AND a.major IN ('{first}','{second}')"
            joined = f"FROM ({rows(2024)}) a JOIN {r2s_raw('HD', 2024)} h USING (UNITID) WHERE h.STABBR='{state}' {predicate}"
            if role == "t1":
                total, men, women = connection.execute(f"SELECT sum(a.awards),sum(a.men),sum(a.women) {joined}").fetchone()
                return {"funded_awards": int(total), "awards_to_men": int(men),
                        "awards_to_women": int(women), "recognition_fund_usd": int(total) * 25}
            unitid, women, total = connection.execute(f"""SELECT a.UNITID, sum(a.women) AS women, sum(a.awards)
                {joined} GROUP BY a.UNITID ORDER BY women DESC, try_cast(a.UNITID AS BIGINT) ASC LIMIT 1""").fetchone()
            return {"leading_institution_id": unitid, "female_awards": int(women),
                    "institution_awards": int(total), "women_percentage": round(100 * women / total, 6)}
        answer, naive = summarize(True), summarize(False)
    connection.close()
    return answer, naive, "Count secondary-major records as additional conferred degrees, pooling both major numbers."


def r2s_compute(task_id):
    match = re.fullmatch(r"ipeds\.g11f_ip_r2s_0([123])_(src|t1|t2)", task_id)
    if not match:
        raise ValueError(task_id)
    event, role = match.groups()
    answer, naive, context = {"1": r2s_branches, "2": r2s_cohorts, "3": r2s_awards}[event](role)
    return {"task_id": task_id, "answer": answer, "naive": naive,
            "fingerprints": r2s_fingerprints(answer, naive, context)}
