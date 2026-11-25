import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11t_gold_core import av_rev_02_result

if __name__ == '__main__':
    print(json.dumps(av_rev_02_result('p2')[0], sort_keys=True))
