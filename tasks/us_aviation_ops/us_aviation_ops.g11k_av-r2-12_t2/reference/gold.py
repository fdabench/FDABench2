#!/usr/bin/env python3
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import run_gold

CONFIG = {'routine': 'landing',
 'parameters': {'year': 2025, 'month': 2, 'airport': 'JFK'},
 'tolerances': {'late_landings': 0.1,
                'airborne_overrun_minutes': 0.01,
                'carriers_affected': 0.1,
                'operating_days_affected': 0.1},
 'contexts': {'late_landings': 'Subtracting taxi-in time changes the positive landing-overrun '
                               'population and accumulated airborne lateness.',
              'airborne_overrun_minutes': 'Subtracting taxi-in time changes the positive '
                                          'landing-overrun population and accumulated airborne '
                                          'lateness.',
              'carriers_affected': 'Subtracting taxi-in time changes the positive landing-overrun '
                                   'population and accumulated airborne lateness.',
              'operating_days_affected': 'Subtracting taxi-in time changes the positive '
                                         'landing-overrun population and accumulated airborne '
                                         'lateness.'}}

if __name__ == "__main__":
    run_gold(__file__, CONFIG)
