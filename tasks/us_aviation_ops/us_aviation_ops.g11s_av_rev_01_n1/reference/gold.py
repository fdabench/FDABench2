import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import av_rev_01_pilot2_result

if __name__ == '__main__':
    print(json.dumps(av_rev_01_pilot2_result('n1'), sort_keys=True))
