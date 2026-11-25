from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_run

r2s_run(__file__, 'calendar', {'year': 2025, 'category': 'enforcement', 'analysis': 'distribution', 'low_ceiling': 1})
