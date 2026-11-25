#!/usr/bin/env python3
"""Compute this revision task and its counterfactual from the declared sources."""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("DATA_SPACE", "steam_public_user_behavior_foundation")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import stm_rev_01_pilot2

if __name__ == "__main__":
    print(json.dumps(stm_rev_01_pilot2("N2"), sort_keys=True, separators=(",", ":")))
