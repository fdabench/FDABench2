#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import emit, rebuild_b07
calc = rebuild_b07()
calc["answer"]["insured_rate_numerator"] = calc["answer"].pop("continued_claims_numerator")
calc["answer"]["rate_denominator"] = calc["answer"].pop("covered_employment_denominator")
calc["answer"]["formula_basis"] = "Continued claims divided by covered employment"
emit("ny_labor_market.b07", calc)
