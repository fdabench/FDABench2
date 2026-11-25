#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import av_r2s_run

av_r2s_run(__file__, 3, 't1', {'morning_pushbacks': 0, 'service_days': 0, 'aircraft_served': 0, 'dispatch_budget_usd': 0.01})
