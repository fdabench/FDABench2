import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re

import duckdb


os.chdir(f"{_DATA_ROOT}/terminal_search_ad_recommendation")


def run():
    db_path = "output/duckdb/terminal_search_ad_recommendation.duckdb"
    con = duckdb.connect(db_path, read_only=True)

    readme_path = "output/documents/search_query/amazon_query_product/esci_github_readme.md"
    readme = open(readme_path, encoding="utf-8").read()
    m = re.search(
        r"ESCI relevance judgements\s*\(([^()]+)\)",
        readme,
    )
    assert m, "the ESCI README must expose the four named judgment classes"
    names = [x.strip() for x in m.group(1).split(",")]

    code_counts = con.execute(
        """
        SELECT esci_label, COUNT(*) AS n
        FROM search_query_amazon_query_product
        GROUP BY esci_label
        ORDER BY esci_label
        """
    ).fetchall()
    counts = {code: int(n) for code, n in code_counts}
    total_rows = sum(counts.values())

    relevant_codes = [name[0] for name in names[:3]]
    excluded_code = names[3][0]
    assert set(relevant_codes + [excluded_code]) == set(counts)
    relevant_count = sum(counts[c] for c in relevant_codes)
    excluded_count = counts[excluded_code]
    naive_exact_count = counts[relevant_codes[0]]
    assert relevant_count != naive_exact_count

    raw_counts = con.execute(
        """
        SELECT
          SUM(CASE WHEN esci_label IN ('E','S','C') THEN 1 ELSE 0 END),
          SUM(CASE WHEN esci_label = 'I' THEN 1 ELSE 0 END),
          SUM(CASE WHEN esci_label = 'E' THEN 1 ELSE 0 END),
          COUNT(*)
        FROM search_query_amazon_query_product
        """
    ).fetchone()
    assert tuple(int(x) for x in raw_counts) == (
        relevant_count,
        excluded_count,
        naive_exact_count,
        total_rows,
    )

    answer = {
        'relevant_judgment_rows': relevant_count,
        'excluded_judgment_rows': excluded_count,
        "relevant_labels": sorted(names[:3]),
        "excluded_label": names[3],
    }
    fingerprints = {
        "judgment_rows_total": {
            "correct": total_rows,
            "naive": None,
            "tol": 0,
            "context": "judgment rows",
        },
        "relevant_judgment_rows": {
            "correct": relevant_count,
            "naive": naive_exact_count,
            "tol": 0,
            "context": "relevant rows",
        },
        "excluded_judgment_rows": {
            "correct": excluded_count,
            "naive": None,
            "tol": 0,
            "context": "Irrelevant rows",
        },
        "judgment_class_count": {
            "correct": len(names),
            "naive": 1,
            "tol": 0,
            "context": "judgment classes",
        },
    }

    return {
        "task_id": "terminal_search_ad_recommendation.05",
        "answer": answer,
        "cross_check": "agree:README label list and grouped/raw ESCI counts",
        "fingerprints": fingerprints,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, separators=(",", ":")))
