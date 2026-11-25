import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import datetime
import json
import os
import re
import xml.etree.ElementTree as ET

import duckdb


os.chdir(f"{_DATA_ROOT}/us_retail_banking_supervision")
DB = "output/duckdb/us_retail_banking_supervision.duckdb"
con = duckdb.connect(DB, read_only=True)


def section_ids(xml_path):
    """Read numbered SECTION nodes from one eCFR snapshot."""
    root = ET.parse(xml_path).getroot()
    return sorted(
        [e.attrib["N"] for e in root.iter()
         if e.tag == "DIV8" and e.attrib.get("TYPE") == "SECTION"],
        key=lambda s: (int(s.split(".")[1]), s),
    )


def regex_section_ids(xml_path):
    """Independent text scan used only as a cross-check."""
    text = open(xml_path, encoding="utf-8").read()
    pat = r'<DIV8(?=[^>]*\bTYPE="SECTION")(?=[^>]*\bN="([^"]+)")[^>]*>'
    return sorted(
        re.findall(pat, text), key=lambda s: (int(s.split(".")[1]), s)
    )


rows = con.execute(
    """
    SELECT effective_from, xml_path
    FROM dim_regulation_version
    WHERE cfr_title = '12' AND cfr_part = '1002'
    ORDER BY effective_from, xml_path
    """
).fetchall()
assert len(rows) == 14

case_date = datetime.date(2018, 12, 31)
eligible = [(d, p) for d, p in rows
            if datetime.date.fromisoformat(d) <= case_date]
assert len(eligible) == 1
selected_date, selected_rel_path = eligible[-1]
selected_path = os.path.join(os.getcwd(), selected_rel_path)
selected_ids = section_ids(selected_path)
selected_ids_regex = regex_section_ids(selected_path)
assert selected_date == "2018-01-01"
assert len(selected_ids) == 16
assert len(set(selected_ids)) == 16
assert selected_ids == selected_ids_regex

latest_date, latest_rel_path = rows[-1]
latest_ids = section_ids(os.path.join(os.getcwd(), latest_rel_path))
assert latest_date == "2026-04-22"
assert len(latest_ids) == 30
assert len(latest_ids) != len(selected_ids)

post_rows = [(d, p) for d, p in rows if d >= "2023-08-29"]
assert post_rows
post_date, post_rel_path = post_rows[0]
post_ids = section_ids(os.path.join(os.getcwd(), post_rel_path))
assert post_date == "2023-08-29" and len(post_ids) == 30
assert len(post_ids) != len(selected_ids)

candidate_count = len(eligible)
all_snapshot_count = len(rows)
assert candidate_count == 1 and all_snapshot_count == 14

effective_reference_rows = con.execute(
    """
    SELECT count(*)
    FROM xw_cfr_part_reference r
    JOIN dim_regulation_version v
      ON r.cfr_title = v.cfr_title AND r.cfr_part = v.cfr_part
     AND v.effective_from = ?
    WHERE r.cfr_title = '12' AND r.cfr_part = '1002'
    """, [selected_date]
).fetchone()[0]
part_only_reference_rows = con.execute(
    """
    SELECT count(*)
    FROM xw_cfr_part_reference r
    JOIN dim_regulation_version v
      ON r.cfr_title = v.cfr_title AND r.cfr_part = v.cfr_part
    WHERE r.cfr_title = '12' AND r.cfr_part = '1002'
    """
).fetchone()[0]
assert effective_reference_rows == 16
assert part_only_reference_rows == 224
assert effective_reference_rows != part_only_reference_rows

answer = {
    "effective_snapshot_date": selected_date,
    "section_count": len(selected_ids),
    "section_ids": selected_ids,
    "eligible_snapshot_count": candidate_count,
    "historical_snapshot_year": int(selected_date[:4]),
    "effective_reference_rows": effective_reference_rows,
}
fingerprints = {
    "eligible_snapshot_count": {
        "correct": candidate_count, "naive": all_snapshot_count,
        "tol": 0, "context": "snapshots"
    },
    "historical_snapshot_year": {
        "correct": int(selected_date[:4]), "naive": int(latest_date[:4]),
        "tol": 0, "context": "year"
    },
    "historical_section_count": {
        "correct": len(selected_ids), "naive": len(latest_ids),
        "tol": 0, "context": "sections"
    },
    "historical_distinct_section_count": {
        "correct": len(set(selected_ids)), "naive": len(set(latest_ids)),
        "tol": 0, "context": "section IDs"
    },
    "post_drift_section_count": {
        "correct": len(post_ids), "naive": len(selected_ids),
        "tol": 0, "context": "sections"
    },
    "effective_reference_rows": {
        "correct": effective_reference_rows, "naive": part_only_reference_rows,
        "tol": 0, "context": "rows"
    },
}
assert all(f["correct"] != f["naive"] for f in fingerprints.values())

print(json.dumps({
    "task_id": "us_retail_banking_supervision.10",
    "answer": answer,
    "cross_check": "agree:ElementTree and independent XML section scan",
    "fingerprints": fingerprints,
}, separators=(",", ":")))
