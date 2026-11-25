#!/usr/bin/env python3
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import run_gold

CONFIG = {'routine': 'visibility',
 'parameters': {'airport': 'KIAH',
                'year': 2024,
                'period': '2024-12',
                'limit_miles': 3,
                'dollars_per_alert': 18},
 'tolerances': {'alert_observations': 0.1,
                'alert_calendar_days': 0.1,
                'mean_alert_visibility_miles': 0.0001,
                'review_budget_usd': 0.01},
 'contexts': {'alert_observations': 'Qualified low-visibility readings increase the thresholded '
                                    'review workload and budget.',
              'alert_calendar_days': 'Qualified low-visibility readings increase the thresholded '
                                     'review workload and budget.',
              'mean_alert_visibility_miles': 'Qualified low-visibility readings increase the '
                                             'thresholded review workload and budget.',
              'review_budget_usd': 'Qualified low-visibility readings increase the thresholded '
                                   'review workload and budget.'}}

if __name__ == "__main__":
    run_gold(__file__, CONFIG)
