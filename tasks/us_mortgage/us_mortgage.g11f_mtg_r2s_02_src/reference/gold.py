import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_run

if __name__ == "__main__":
    r2s_run("us_mortgage.g11f_mtg_r2s_02_src")
