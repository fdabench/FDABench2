#!/usr/bin/env python3
"""Compute this task's funding request from the delivered IPEDS data."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import print_kdependent_funding

if __name__ == '__main__':
    print_kdependent_funding(Path(__file__).resolve().parents[1].name)
