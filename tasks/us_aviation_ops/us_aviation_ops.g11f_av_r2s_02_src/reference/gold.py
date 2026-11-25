#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import av_r2s_run

av_r2s_run(__file__, 2, 'src', {'dual_operation_aircraft': 0, 'dual_operation_models': 0, 'median_build_year': 0.01, 'share_of_standard_pct': 0.01})
