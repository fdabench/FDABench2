import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re
from pathlib import Path
import duckdb
from lxml import etree

TASK_ID = "us_retail_banking_supervision.17"
SOURCE_ROOT = f"{_DATA_ROOT}/us_retail_banking_supervision"
CASE_DATE = "2018-01-01"


def compute(case_date, db):
    row = db.execute(
        """select effective_from, xml_path
           from dim_regulation_version
           where cfr_title = '12' and cfr_part = '1002'
             and cast(effective_from as date) <= cast(? as date)
           order by cast(effective_from as date) desc
           limit 1""", [case_date]).fetchone()
    assert row is not None
    effective, xml_path = str(row[0]), row[1]
    xml_file = Path(SOURCE_ROOT) / xml_path
    assert xml_file.exists()
    tree = etree.parse(str(xml_file))
    section_nodes = tree.xpath('//*[local-name()="DIV8" and @TYPE="SECTION"]')
    ids = [node.get("N") for node in section_nodes]
    assert all(ids)
    assert len(ids) == len(set(ids))
    raw = xml_file.read_text(encoding="utf-8")
    regex_ids = re.findall(r'<DIV8[^>]*N="([^"]+)"[^>]*TYPE="SECTION"', raw)
    if not regex_ids:
        regex_ids = re.findall(r'<DIV8[^>]*TYPE="SECTION"[^>]*N="([^"]+)"', raw)
    assert regex_ids == ids
    assert db.execute(
        "select count(*) from dim_regulation_version where cfr_title='12' and cfr_part='1002' and cast(effective_from as date) <= cast(? as date)",
        [case_date],
    ).fetchone()[0] >= 1
    return effective, ids


def main():
    os.chdir(SOURCE_ROOT)
    db = duckdb.connect("output/duckdb/us_retail_banking_supervision.duckdb", read_only=True)
    effective, ids = compute(CASE_DATE, db)
    assert effective == "2018-01-01"
    assert len(ids) == 16
    assert ids == [f"1002.{i}" for i in range(1, 17)]

    latest = db.execute(
        """select effective_from, xml_path from dim_regulation_version
           where cfr_title='12' and cfr_part='1002'
           order by cast(effective_from as date) desc limit 1"""
    ).fetchone()
    latest_tree = etree.parse(str(Path(SOURCE_ROOT) / latest[1]))
    latest_count = len(latest_tree.xpath('//*[local-name()="DIV8" and @TYPE="SECTION"]'))
    assert latest_count == 30 and latest_count != len(ids)
    candidate_count = db.execute(
        """select count(*) from dim_regulation_version
           where cfr_title='12' and cfr_part='1002'
             and cast(effective_from as date) <= cast(? as date)""", [CASE_DATE]
    ).fetchone()[0]
    assert candidate_count == 1
    all_snapshot_count = db.execute(
        "select count(*) from dim_regulation_version where cfr_title='12' and cfr_part='1002'"
    ).fetchone()[0]
    assert all_snapshot_count == 14 and all_snapshot_count != candidate_count

    mapped_pairs = db.execute("select count(*) from xw_cfr_part_reference where present_in_dim_regulation_version").fetchone()[0]
    part_only_rows = db.execute(
        """select count(*) from xw_cfr_part_reference x
           join dim_regulation_version d using (cfr_title, cfr_part)
           where x.present_in_dim_regulation_version"""
    ).fetchone()[0]
    assert mapped_pairs == 78 and part_only_rows == 556 and part_only_rows != mapped_pairs

    duplicate_ids = len(ids) - len(set(ids))
    assert duplicate_ids == 0
    fingerprints = {
        "selected_snapshot_candidates": {"correct": candidate_count, "naive": all_snapshot_count, "tol": 0, "context": "snapshots"},
        "historical_section_rows": {"correct": len(ids), "naive": latest_count, "tol": 0, "context": "sections"},
        "part_only_reference_rows": {"correct": mapped_pairs, "naive": part_only_rows, "tol": 0, "context": "mapped reference rows"},
        "duplicate_section_ids": {"correct": duplicate_ids, "naive": None, "tol": 0, "context": "duplicate section ids"},
    }
    answer = {"section_count": len(ids), "effective_snapshot_date": effective, "section_ids": ids,
              "selected_snapshot_candidates": int(candidate_count),
              "historical_section_rows": len(ids),
              "part_only_reference_rows": int(mapped_pairs),
              "duplicate_section_ids": duplicate_ids}
    print(json.dumps({"task_id": TASK_ID, "answer": answer,
                      "cross_check": "agree:XML-section-inventory-and-independent-regex;as-of-version-selection",
                      "fingerprints": fingerprints}, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
