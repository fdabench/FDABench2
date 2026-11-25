#!/usr/bin/env python3
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_compute

if __name__ == "__main__":
    print(json.dumps(r2s_compute(Path(__file__).resolve().parents[1].name), sort_keys=True, separators=(",", ":")))
