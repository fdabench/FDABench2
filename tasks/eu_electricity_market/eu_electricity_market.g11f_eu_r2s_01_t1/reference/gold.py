from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_main

if __name__ == "__main__":
    r2s_main(Path(__file__).resolve().parents[1].name)
