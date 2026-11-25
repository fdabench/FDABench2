#!/usr/bin/env python3
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import run_gold

CONFIG = {'routine': 'endpoints',
 'parameters': {'year': 2024,
                'metric': 'passengers',
                'minimum': 5000000,
                'minutes_per_endpoint': 30,
                'hourly_rate': 80},
 'tolerances': {'remediation_endpoints': 0.1,
                'analyst_hours': 0.01,
                'remediation_budget_usd': 0.01,
                'reference_coverage_pct': 0.0001},
 'contexts': {'remediation_endpoints': 'Retaining structural destination slots increases '
                                       'remediation workload and halves coverage relative to '
                                       'counting populated endpoint codes.',
              'analyst_hours': 'Retaining structural destination slots increases remediation '
                               'workload and halves coverage relative to counting populated '
                               'endpoint codes.',
              'remediation_budget_usd': 'Retaining structural destination slots increases '
                                        'remediation workload and halves coverage relative to '
                                        'counting populated endpoint codes.',
              'reference_coverage_pct': 'Retaining structural destination slots increases '
                                        'remediation workload and halves coverage relative to '
                                        'counting populated endpoint codes.'}}

if __name__ == "__main__":
    run_gold(__file__, CONFIG)
