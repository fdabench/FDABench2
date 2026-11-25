#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import json
import duckdb
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import catalog_title_quote

CONFIG = {"routine":"titles", "parameters":{"catalog_program":"NPWMD","start":"2026-04-01","end":"2026-04-26","dollars_per_character":0.4,"budget":30}, "tolerances":{"title_characters":0.1,"quoted_fee_usd":0.01,"budget_balance_usd":0.01,"budget_decision":0}, "context":"Repeated lifecycle entries for NPWMD catalog licenses inflate title-character charges and reverse the funding decision for activity in 2026-04-01 to 2026-04-26 (exclusive)."}

def run_task_gold():
    task_path=Path(__file__).resolve()
    task=json.loads((task_path.parents[1]/"task.json").read_text())
    root=Path(f"{_DATA_ROOT}/ofac_sanctions")
    with duckdb.connect(str(root/"output/duckdb/ofac_sanctions.duckdb"), read_only=True) as con:
        answer=catalog_title_quote(con,root,CONFIG["parameters"])
        naive=catalog_title_quote(con,root,CONFIG["parameters"],naive=True)
    answer["budget_decision"]="Allowance covers quote" if answer["budget_balance_usd"] >= 0 else "Quote exceeds allowance"
    naive["budget_decision"]="Allowance covers quote" if naive["budget_balance_usd"] >= 0 else "Quote exceeds allowance"
    fingerprints={field:{"correct":value,"naive":naive[field],"tol":CONFIG["tolerances"][field],"context":CONFIG["context"]} for field,value in answer.items()}
    print(json.dumps({"task_id":task["task_id"],"answer":answer,"fingerprints":fingerprints},sort_keys=True,separators=(",",":"),allow_nan=False))

if __name__ == "__main__":
    run_task_gold()
