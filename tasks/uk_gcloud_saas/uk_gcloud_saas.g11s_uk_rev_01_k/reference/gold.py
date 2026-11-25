import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import print_uk_rev_01_pilot2

if __name__ == "__main__":
    print_uk_rev_01_pilot2(Path(__file__).resolve().parent / "task_full.json")
