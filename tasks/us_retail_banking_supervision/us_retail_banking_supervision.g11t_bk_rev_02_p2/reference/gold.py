import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11t_gold_core import bk_rev_02_emit

if __name__ == "__main__":
    bk_rev_02_emit("p2")
