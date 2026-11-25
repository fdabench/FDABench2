#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, rebuild_b01
calc = rebuild_b01()
calc["answer"]["timing_basis"] = "Program reporting basis"
emit("ny_labor_market.b01", calc)
