import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, task_05_reader_facing
result = task_05_reader_facing()
result["answer"]["mean_epoch_value"] = result["answer"].pop("mean_epoch_seconds")
result["fingerprints"]["mean_epoch_value"] = result["fingerprints"].pop("mean_epoch")
emit("terminal_search_ad_recommendation.g9s_05", result)
