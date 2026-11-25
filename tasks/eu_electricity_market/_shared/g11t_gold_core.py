"""Document-grounded calculations for the French settlement timing revision."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path


def settlement_notice_revision02():
    root = Path(_DATA_ROOT) / "eu_electricity_market"
    evidence = "output/documents/regulation/national/cre/3c1be81af7c0.pdf"
    text = subprocess.check_output(
        ["pdftotext", "-layout", str(root / evidence), "-"], text=True
    )
    pattern = (
        r"The imbalance settlement period will change from (\d+)\s+"
        r"minutes to (\d+) minutes on (\d+ January \d{4}), in accordance "
        r"with Article 53\(1\) of the EB regulation\."
    )
    match = re.search(pattern, " ".join(text.split()))
    if match is None:
        raise ValueError("The CRE settlement timetable could not be located.")
    return {
        "old_minutes": int(match[1]),
        "new_minutes": int(match[2]),
        "effective_date": datetime.strptime(match[3], "%d %B %Y").date(),
        "quote": match[0],
        "path": evidence,
    }


def compute_settlement_revision02(task_dir):
    task = json.loads((Path(task_dir) / "reference" / "task_full.json").read_text())
    question = task["question"]
    dates = re.findall(r"\b\d{1,2} [A-Z][a-z]+ \d{4}\b", question)
    context_date = datetime.strptime(dates[-1], "%d %B %Y").date()
    portfolios = int(re.search(r"(\d+) BRP portfolios", question)[1])
    review_minutes = int(re.search(r"a (\d+)-minute review", question)[1])
    shortfall_mw = int(re.search(r"(\d+) MW shortfall", question)[1])
    notice = settlement_notice_revision02()

    def calculate(interval_minutes):
        interval = timedelta(minutes=interval_minutes)
        day = timedelta(days=1)
        if day % interval:
            raise ValueError("The settlement interval does not divide a UTC day.")
        reviews = portfolios * (day // interval)
        return {
            "interval_minutes": interval_minutes,
            "daily_reviews": reviews,
            "analyst_hours": reviews * timedelta(minutes=review_minutes) / timedelta(hours=1),
            "shortfall_mwh": shortfall_mw * interval / timedelta(hours=1),
        }

    old = calculate(notice["old_minutes"])
    new = calculate(notice["new_minutes"])
    period = "new" if context_date >= notice["effective_date"] else "old"
    if task["period"] != period:
        raise ValueError("The task period disagrees with CRE's effective date.")
    answer, other = (old, new) if period == "old" else (new, old)
    tolerances = {field: 0.001 for field in answer}
    fingerprints = {
        field: {"correct": value, "naive": other[field], "tol": tolerances[field]}
        for field, value in answer.items()
    }
    return {
        "answer": answer,
        "fingerprints": fingerprints,
        "old_rule_values": old,
        "new_rule_values": new,
        "tolerances": tolerances,
        "evidence": notice,
        "context_date": context_date.isoformat(),
    }
