#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, task_06_reader_facing
emit("terminal_search_ad_recommendation.g9s_06", task_06_reader_facing())
