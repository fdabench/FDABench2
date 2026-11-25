import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11x_gold_core import eu_r2_02_i3


if __name__ == "__main__":
    print(json.dumps(eu_r2_02_i3(), sort_keys=True, separators=(",", ":")))
