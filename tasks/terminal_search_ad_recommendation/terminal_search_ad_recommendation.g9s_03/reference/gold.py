#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, task_03
result = task_03()
result["answer"]["time_semantics"] = "Categorized time labels"
result["answer"]["article_time_coverage_gap"] = result["answer"].pop("article_rows_without_time")
result["fingerprints"]["time_semantics"]["correct"] = "Categorized time labels"
result["fingerprints"]["time_semantics"]["naive"] = "Timestamp data"
result["fingerprints"]["article_time_coverage_gap"] = result["fingerprints"].pop("article_time_coverage")
emit("terminal_search_ad_recommendation.g9s_03", result)
