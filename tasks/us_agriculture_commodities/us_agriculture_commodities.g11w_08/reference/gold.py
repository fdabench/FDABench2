import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g11w_gold_core import emit,task_08
emit('us_agriculture_commodities.g11w_08',task_08())
