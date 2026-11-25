from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import emit

if __name__ == "__main__":
    emit(Path(__file__).resolve().parents[1].name)
