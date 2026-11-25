#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
os.environ.setdefault("DATA_SPACE", "steam_public_user_behavior_foundation")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import stm_rev_01_old_period
if __name__ == "__main__":
    print(json.dumps(stm_rev_01_old_period("N2"), sort_keys=True, separators=(",", ":")))
