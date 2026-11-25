#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, task_g9s_13
result = task_g9s_13()
result['answer']['ownership_treatment'] = 'Total-covered view'
emit('ny_labor_market.g9s_13', result)
