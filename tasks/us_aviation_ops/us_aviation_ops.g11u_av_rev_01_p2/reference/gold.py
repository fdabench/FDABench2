import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11u_gold_core import av_rev_01_p2_result

if __name__ == '__main__':
    print(json.dumps(av_rev_01_p2_result('p2'), sort_keys=True))
