import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit,task_06
result=task_06()
result["answer"]["join_key_rule"]="Qualified cross-list reference"
emit("ofac_sanctions.g9s_06",result)
