import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import g11s_bk_r2_13_gold


if __name__ == "__main__":
    print(json.dumps(g11s_bk_r2_13_gold("n1"), sort_keys=True))
