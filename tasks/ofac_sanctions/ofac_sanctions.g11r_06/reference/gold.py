import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g11w_gold_core import emit, r1_alias_script
result=r1_alias_script("Cyrillic")
result["answer"]["counting_rule"]="Party-level view"
emit("ofac_sanctions.g11r_06",result)
