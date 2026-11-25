#!/usr/bin/env python3
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import tsa_r2s_01_src

if __name__ == '__main__':
    print(json.dumps({'task_id': 'terminal_search_ad_recommendation.g11f_tsa_r2s_01_src', **tsa_r2s_01_src()}, sort_keys=True, separators=(',', ':')))
