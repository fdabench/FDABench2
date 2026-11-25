#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import av_r2s_run

av_r2s_run(__file__, 1, 'src', {'archive_start_utc': 0, 'archive_end_utc': 0, 'elapsed_coverage_hours': 0.0001, 'reconciled_observations': 0})
