#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, rebuild_c02
calc = rebuild_c02()
calc["answer"]["rate_gap_pp"] = calc["answer"].pop("weighting_gap_pp")
calc["fingerprints"]["rate_gap_pp"] = calc["fingerprints"].pop("weighting_gap_pp")
emit("ny_labor_market.c02", calc)
