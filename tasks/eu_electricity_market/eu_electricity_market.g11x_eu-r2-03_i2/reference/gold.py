import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11x_gold_core import eu_r2_03_i2

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-output")
    args = parser.parse_args()
    print(json.dumps(eu_r2_03_i2(args.artifact_output), sort_keys=True, separators=(",", ":")))
