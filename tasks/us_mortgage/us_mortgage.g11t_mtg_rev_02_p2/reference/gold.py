import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[2] / "_shared"), str(HERE.parents[3] / "_shared")]
from g11t_gold_core import mtg02_quote

if __name__ == "__main__":
    print(json.dumps(mtg02_quote("us_mortgage.g11t_mtg_rev_02_p2", 24000000, 220000, 150, 45, 360, "2024-09-16"), sort_keys=True, separators=(",", ":")))
