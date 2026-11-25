import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit,task_04
result=task_04()
result["answer"]["counting_rule"]="Party-level view"
emit("ofac_sanctions.g9s_04",result)
