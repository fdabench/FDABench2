import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from g11w_gold_core import task08
import json
print(json.dumps({'task_id':'terminal_search_ad_recommendation.g11r_08',**task08()}))
