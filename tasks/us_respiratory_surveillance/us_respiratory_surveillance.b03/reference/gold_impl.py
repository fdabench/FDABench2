#!/usr/bin/env python3
"""Gold solution for the 2024 ACIP adult RSV eligibility semantic task."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re
import sys

import duckdb
from pypdf import PdfReader


TASK_ID = "us_respiratory_surveillance.b03"
SCENARIO_ROOT = f"{_DATA_ROOT}/us_respiratory_surveillance"
PDF_REL = "documents/public_health_communication/cdc_acip_recommendations/raw/acip_rsv_adults_updated_2024.pdf"

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
os.environ.setdefault("DATA_SPACE", "us_respiratory_surveillance")
from sources import src


def flat(page):
    """Flatten a PDF page while preserving the age/range punctuation."""
    text = page.extract_text() or ""
    return re.sub(r"\s+", " ", text).strip()


def parse_rule(pdf_path):
    reader = PdfReader(pdf_path)
    assert len(reader.pages) >= 6, "ACIP PDF is missing the cited pages"
    page1 = flat(reader.pages[0])
    page6 = flat(reader.pages[5])

    updated = re.search(
        r"recommended for all adults aged\s*[≥>=]\s*(\d+) years\s+and\s+for adults aged\s*(\d+)[–-](\d+) years\s+who are at increased risk for severe RSV disease",
        page1,
        flags=re.I,
    )
    assert updated, "updated 2024 recommendation not found on page 1"
    universal_floor = int(updated.group(1))
    risk_lo, risk_hi = int(updated.group(2)), int(updated.group(3))

    updated_summary = re.search(
        r"all adults aged\s*[≥>=]\s*(\d+) years\s+and adults aged\s*(\d+)[–-](\d+) years\s+who are at increased risk for severe RSV disease",
        page6,
        flags=re.I,
    )
    assert updated_summary, "updated 2024 recommendation not found on page 6"
    summary_tuple = tuple(int(x) for x in updated_summary.groups())
    assert summary_tuple == (universal_floor, risk_lo, risk_hi)

    prior = re.search(
        r"On June\s+21,\s*(20\d{2}).*?adults aged\s*[≥>=]\s*(\d+) years may receive a single dose of RSV vaccine,?\s+using shared clinical decision-making",
        page1,
        flags=re.I,
    )
    assert prior, "superseded 2023 rule not found"
    prior_year = int(prior.group(1))
    prior_floor = int(prior.group(2))

    recommendation_pages = 0
    for page in reader.pages:
        t = flat(page)
        if re.search(
            r"(?:for\s+)?all adults aged\s*[≥>=]\s*75 years.*?adults aged\s*60[–-]74 years\s+(?:who are )?at increased risk",
            t,
            re.I,
        ):
            recommendation_pages += 1

    year_match = re.search(r"Updated Recommendations.*?United States,\s*(20\d{2})", page1, re.I)
    assert year_match, "document year not found"
    recommendation_year = int(year_match.group(1))
    assert recommendation_year == 2024

    assert universal_floor == 75
    assert (risk_lo, risk_hi) == (60, 74)
    assert prior_floor == 60
    assert prior_year == 2023
    assert universal_floor - prior_floor == 15
    assert recommendation_pages == 3
    assert universal_floor != prior_floor

    risk_band = "60_74_INCREASED_RISK_ONLY"
    answer = {
        "universal_age_floor": universal_floor,
        "risk_based_band": risk_band,
    }
    fingerprints = {
        "updated_universal_age_floor": {
            "correct": universal_floor,
            "naive": prior_floor,
            "tol": 0,
            "context": "adult years",
        },
        "updated_risk_band_width": {
            "correct": risk_hi - risk_lo + 1,
            "naive": 0,
            "tol": 0,
            "context": "age-band years",
        },
        "prior_shared_decision_age_floor": {
            "correct": prior_floor,
            "naive": universal_floor,
            "tol": 0,
            "context": "2023 adults",
        },
        "recommendation_pages_with_both_rules": {
            "correct": recommendation_pages,
            "naive": 0,
            "tol": 0,
            "context": "recommendation pages",
        },
        "recommendation_year": {
            "correct": recommendation_year,
            "naive": prior_year,
            "tol": 0,
            "context": "recommendation year",
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    return {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:ACIP abstract and summary-page extraction",
        "fingerprints": fingerprints,
    }


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/us_respiratory_surveillance.duckdb", read_only=True)
    con.close()
    pdf_path = src(PDF_REL)
    result = parse_rule(pdf_path)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
