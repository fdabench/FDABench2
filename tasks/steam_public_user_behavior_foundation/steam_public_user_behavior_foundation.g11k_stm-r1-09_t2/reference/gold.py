#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import emit, compute
emit('steam_public_user_behavior_foundation.g11k_stm-r1-09_t2', *compute('g11k_stm-r1-09_t2'))
