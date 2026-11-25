import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[2] / "_shared"), str(HERE.parents[3] / "_shared")]
from g11t_gold_core import mtg02_quote

if __name__ == "__main__":
    print(json.dumps(mtg02_quote("us_mortgage.g11t_mtg_rev_02_c", 12000000, 80000, 125, 30, 360, "2024-10-10", with_date=True), sort_keys=True, separators=(",", ":")))
