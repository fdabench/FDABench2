#!/usr/bin/env python3
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import run_gold

CONFIG = {'routine': 'identifiers',
 'parameters': {'document_type': 'Identification Number',
                'dollars_per_key': 12,
                'capacity': 1000},
 'tolerances': {'subscription_keys': 0.1,
                'covered_entities': 0.1,
                'annual_fee_usd': 0.01,
                'remaining_capacity': 0.1},
 'context': 'Numeric storage collapses Identification Number identifiers, '
            'changing distinct subscription keys, entity coverage, annual fees '
            'and remaining plan capacity.'}

if __name__ == '__main__':
    run_gold(__file__, CONFIG)
