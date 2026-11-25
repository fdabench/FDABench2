import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import solve_q


if __name__ == '__main__':
    result = solve_q('c')
    result['answer'].pop('menu', None)
    print(json.dumps(result, sort_keys=True, separators=(',', ':')))
