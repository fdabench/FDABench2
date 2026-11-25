#!/usr/bin/env python3
"""Gold extraction for the 2024–25 ACIP influenza timing recommendation."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re
import sys

import duckdb
from pypdf import PdfReader

TASK_ID = "us_respiratory_surveillance.c02"
SCENARIO_ROOT = f"{_DATA_ROOT}/us_respiratory_surveillance"
PDF_REL = "documents/public_health_communication/cdc_acip_recommendations/raw/acip_flu_2024_25.pdf"

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
os.environ.setdefault("DATA_SPACE", "us_respiratory_surveillance")
from sources import src


def flat(page):
    return re.sub(r"\s+", " ", page.extract_text() or "").strip()


def parse_timing(pdf_path):
    reader = PdfReader(pdf_path)
    assert len(reader.pages) >= 7, "ACIP report is missing cited recommendation pages"

    page4 = flat(reader.pages[5])
    page5 = flat(reader.pages[6])
    timing_page = page4

    target_re = re.compile(
        r"For most persons who need only 1 dose of influenza vaccine for the season,"
        r" vaccination should ideally be offered during September or October\.",
        re.I,
    )
    late_re = re.compile(
        r"vaccination should continue after October and throughout the influenza season"
        r" as long as influenza viruses are circulating and unexpired vaccine is available\.",
        re.I,
    )
    target_match = target_re.search(timing_page)
    late_match = late_re.search(timing_page)
    assert target_match and late_match, "2024–25 timing recommendation text missing"

    cited = " ".join((page4, page5))
    target_match2 = target_re.search(cited)
    late_match2 = late_re.search(cited)
    assert target_match2 and late_match2
    assert target_match.group(0).lower() == target_match2.group(0).lower()
    assert late_match.group(0).lower() == late_match2.group(0).lower()

    target_months = re.findall(r"\b(September|October)\b", target_match.group(0), re.I)
    assert [m.lower() for m in target_months] == ["september", "october"]
    naive_months = target_months[:1]
    preferred_end_month = {"january": 1, "february": 2, "march": 3, "april": 4,
                           "may": 5, "june": 6, "july": 7, "august": 8,
                           "september": 9, "october": 10, "november": 11,
                           "december": 12}[target_months[-1].lower()]
    naive_end_month = {"january": 1, "february": 2, "march": 3, "april": 4,
                       "may": 5, "june": 6, "july": 7, "august": 8,
                       "september": 9, "october": 10, "november": 11,
                       "december": 12}[naive_months[-1].lower()]

    target_clause = target_match.group(0)
    late_clause = late_match.group(0)
    late_words = len(re.findall(r"\b[\w’-]+\b", late_clause))
    late_chars = len(late_clause)
    timing_section_word_count = len(re.findall(r"\b[\w’-]+\b", timing_page))
    assert len(target_months) == 2
    assert preferred_end_month == 10
    assert late_words == 22
    assert late_chars == 158
    assert timing_section_word_count == 808
    assert late_words > 10 and late_chars > 100

    return {
        "target_timing": "SEPTEMBER_OR_OCTOBER",
        "late_timing": "CONTINUE_AFTER_OCTOBER_WHILE_VIRUS_CIRCULATING",
    }, {
        "preferred_window_months": {"context": "vaccination months", "correct": len(target_months), "naive": len(naive_months), "tol": 0},
        "preferred_window_end_month": {"context": "vaccination month", "correct": preferred_end_month, "naive": naive_end_month, "tol": 0},
        "late_guidance_word_count": {"context": "guidance words", "correct": late_words, "naive": 0, "tol": 0},
        "late_guidance_character_count": {"context": "guidance characters", "correct": late_chars, "naive": 0, "tol": 0},
        "timing_section_word_count": {"context": "recommendation words", "correct": timing_section_word_count, "naive": 0, "tol": 0},
    }


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/us_respiratory_surveillance.duckdb", read_only=True)
    con.close()
    answer, fingerprints = parse_timing(src(PDF_REL))
    assert answer["target_timing"] == "SEPTEMBER_OR_OCTOBER"
    assert answer["late_timing"] == "CONTINUE_AFTER_OCTOBER_WHILE_VIRUS_CIRCULATING"
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:printed-page extraction and cited-page concatenation",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
