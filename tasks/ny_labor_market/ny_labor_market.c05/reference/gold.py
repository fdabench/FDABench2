#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, rebuild_c05
calc = rebuild_c05()
calc["answer"]["wage_scope"] = "Broader compensation measure"
emit("ny_labor_market.c05", calc)
