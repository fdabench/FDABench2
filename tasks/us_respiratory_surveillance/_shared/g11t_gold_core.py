"""Runtime references for the RSV outreach revision event."""

import json
import re
import subprocess
from pathlib import Path

from sources import src


def rs_rev_02_sources():
    base = "documents/public_health_communication/cdc_acip_recommendations/raw/"
    return {
        "old": base + "acip_rsv_adults_2023.pdf",
        "new": base + "acip_rsv_adults_updated_2024.pdf",
    }


def rs_rev_02_thresholds():
    texts = {}
    for period, relative in rs_rev_02_sources().items():
        data = Path(src(relative, scenario="us_respiratory_surveillance")).read_bytes()
        result = subprocess.run(
            ["pdftotext", "-", "-"], input=data, capture_output=True, check=True
        )
        texts[period] = " ".join(result.stdout.decode("utf-8").split())
    patterns = {
        "old": r"ACIP voted to recommend that adults aged\s*\u2265(\d+) years may receive",
        "new": r"is now recommended for all adults aged\s*\u2265(\d+) years",
    }
    thresholds = {}
    for period, pattern in patterns.items():
        match = re.search(pattern, texts[period])
        if match is None:
            raise ValueError("Missing adult RSV recommendation in " + period + " source")
        thresholds[period] = int(match.group(1))
    if not re.search(
        r"These recommendations replace the June \d{4} shared clinical decision-making recommendation",
        texts["new"],
    ):
        raise ValueError("Missing supersession notice in adult RSV guidance")
    return thresholds


def rs_rev_02_alternatives(task):
    question = task["question"]
    cohort = re.search(
        r"roster has (\d+) people at each whole-year age from (\d+) through (\d+)",
        question,
    )
    minutes = re.search(r"(\d+) minutes(?: of staff time)? per invitation", question)
    if cohort is None or minutes is None:
        raise ValueError("Missing roster or staffing assumptions in the request")
    if "without increased-risk conditions" not in question or "never vaccinated against RSV" not in question:
        raise ValueError("This reference requires the stated low-risk, unvaccinated cohort")
    per_age, first_age, last_age = map(int, cohort.groups())
    ages = range(first_age, last_age + 1)
    total = len(ages) * per_age
    postage = re.search(r"\$(\d+(?:\.\d+)?) postage", question)
    answers = {}
    for period, threshold in rs_rev_02_thresholds().items():
        eligible_ages = [age for age in ages if age >= threshold]
        invitees = len(eligible_ages) * per_age
        values = {
            "youngest_age": min(eligible_ages),
            "invitees": invitees,
            "outside_pool": total - invitees,
            "invited_share_pct": round(100 * invitees / total, 2),
            "staff_minutes": invitees * int(minutes.group(1)),
        }
        if postage is not None:
            values["postage_usd"] = round(invitees * float(postage.group(1)), 2)
        answers[period] = {
            field: values[field] for field in task["deliverable"]["answer_spec"]["fields"]
        }
    return answers


def rs_rev_02_payload(task_path):
    task = json.loads(Path(task_path).read_text())
    alternatives = rs_rev_02_alternatives(task)
    answer = alternatives[task["period"]]
    other = alternatives["new" if task["period"] == "old" else "old"]
    fingerprints = {
        field: {
            "correct": value,
            "naive": other[field],
            "tol": 0.01,
            "context": "Applying the other adult RSV recommendation to the same clinic roster.",
        }
        for field, value in answer.items()
    }
    return {"task_id": task["task_id"], "answer": answer, "fingerprints": fingerprints}
