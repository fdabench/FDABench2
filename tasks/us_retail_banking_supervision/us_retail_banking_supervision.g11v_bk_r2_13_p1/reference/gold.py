import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from g11v_gold_core import emit_revision
if __name__=='__main__': emit_revision('P')
