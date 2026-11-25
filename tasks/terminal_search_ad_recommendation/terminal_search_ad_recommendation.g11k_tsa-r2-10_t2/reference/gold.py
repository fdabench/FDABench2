#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import emit, tsa_r2_10_t2

emit('terminal_search_ad_recommendation.g11k_tsa-r2-10_t2', tsa_r2_10_t2())
