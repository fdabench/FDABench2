import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit,task_21
result=task_21()
result["answer"]["scope_rule"]="License scope"
emit("ofac_sanctions.g9s_21",result)
