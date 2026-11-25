#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, rebuild_c06
_r = rebuild_c06()
_M = {"pay_period_containing_months_twelfth_day": "Pay period including the 12th of the month", "quarterly_average_assigned_to_each_month": "Quarterly average assigned to each month", "calendar_month_end_headcount": "Calendar month-end headcount"}
_a = _r.get("answer", _r) if isinstance(_r, dict) else _r
if isinstance(_a, dict) and "timing_basis" in _a: _a["timing_basis"] = _M.get(_a["timing_basis"], _a["timing_basis"])
emit("ny_labor_market.c06", _r)
