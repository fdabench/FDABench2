#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, task_05
calc = task_05()
calc["answer"]["annual_handling"] = "Year-end measure"
emit("ny_labor_market.27", calc)
