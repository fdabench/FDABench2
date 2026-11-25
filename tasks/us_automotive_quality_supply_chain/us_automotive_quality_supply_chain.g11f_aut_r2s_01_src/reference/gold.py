import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_main

if __name__ == "__main__":
    r2s_main('us_automotive_quality_supply_chain.g11f_aut_r2s_01_src', 1, 'src')
