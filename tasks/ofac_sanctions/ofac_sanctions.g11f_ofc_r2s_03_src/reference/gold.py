from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_run

r2s_run(__file__, 'enforcement', {'year': 2021, 'respondent': 'Mashreqbank PSC', 'analysis': 'case'})
