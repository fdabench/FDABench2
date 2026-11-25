#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, task_10

result = task_10()
result['answer']['detail_record_count'] = result['answer'].pop('child_rows_excluded')
emit('ny_labor_market.g9s_10', result)
