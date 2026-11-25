#!/usr/bin/env python3
from pathlib import Path
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import run_gold

CONFIG = {'routine': 'registry',
 'parameters': {'year': 2025,
                'month': 4,
                'carrier': 'AA',
                'built_before': 2005,
                'dollars_per_mile': 0.03},
 'tolerances': {'eligible_departures': 0.1,
                'aircraft_in_scope': 0.1,
                'distance_exposure_miles': 0.1,
                'maintenance_reserve_usd': 0.01},
 'contexts': {'eligible_departures': 'Manufacturing-cohort mileage and reserve disappear under an '
                                     'unnormalized tail-to-registry join.',
              'aircraft_in_scope': 'Manufacturing-cohort mileage and reserve disappear under an '
                                   'unnormalized tail-to-registry join.',
              'distance_exposure_miles': 'Manufacturing-cohort mileage and reserve disappear under '
                                         'an unnormalized tail-to-registry join.',
              'maintenance_reserve_usd': 'Manufacturing-cohort mileage and reserve disappear under '
                                         'an unnormalized tail-to-registry join.'}}

if __name__ == "__main__":
    run_gold(__file__, CONFIG)
