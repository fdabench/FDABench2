import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11x_gold_core import compute

if __name__ == "__main__":
    print(json.dumps(compute("us_respiratory_surveillance.g11x_rs-r1-07_i3", "30", "Montana"), sort_keys=True, separators=(",", ":")))
