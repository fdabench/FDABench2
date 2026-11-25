import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11u_gold_core import emit_u
if __name__ == "__main__": emit_u("p1")
