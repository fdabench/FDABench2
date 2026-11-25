#!/usr/bin/env python3
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import run_gold

CONFIG = {'routine': 'diversion',
 'parameters': {'year': 2025, 'month': 8, 'carrier': 'WN', 'allowance': 360},
 'tolerances': {'escalation_cases': 0.1,
                'excess_delay_minutes': 0.01,
                'service_days_affected': 0.1,
                'destination_teams_affected': 0.1},
 'contexts': {'escalation_cases': 'A thresholded final-arrival workload includes severe diverted '
                                  'arrivals omitted by the ordinary arrival field.',
              'excess_delay_minutes': 'A thresholded final-arrival workload includes severe '
                                      'diverted arrivals omitted by the ordinary arrival field.',
              'service_days_affected': 'A thresholded final-arrival workload includes severe '
                                       'diverted arrivals omitted by the ordinary arrival field.',
              'destination_teams_affected': 'A thresholded final-arrival workload includes severe '
                                            'diverted arrivals omitted by the ordinary arrival '
                                            'field.'}}

if __name__ == "__main__":
    run_gold(__file__, CONFIG)
