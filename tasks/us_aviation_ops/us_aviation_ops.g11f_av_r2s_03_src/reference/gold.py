#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import av_r2s_run

av_r2s_run(__file__, 3, 'src', {'initial_pushback_local': 0, 'final_pushback_local': 0, 'takeoff_local': 0, 'pushback_interval_minutes': 0})
