"""Document-backed funding calculations for MTG-REV-02."""

import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

from sources import src


def mtg02_directives():
    paths = (
        "documents/policy/fed/fomc/fomc_minutes_20240731.md",
        "documents/policy/fed/fomc/fomc_minutes_20240918.md",
    )
    directives = []
    for path in paths:
        text = Path(src(path, "us_mortgage")).read_text()
        match = re.search(
            r'"Effective ([A-Z][a-z]+ \d+, \d{4}), the Federal Open Market '
            r'Committee directs the Desk to:\s*>\s*\* Undertake open market '
            r'operations as necessary to maintain the federal funds rate in a '
            r'target range of ([\d/-]+) to ([\d/-]+) percent\.', text
        )
        if match is None:
            raise ValueError(f"Missing operative target-range directive: {path}")
        rates = []
        for token in match.group(2, 3):
            value = sum((Fraction(part) for part in token.split("-")), Fraction())
            rates.append(Decimal(value.numerator) / Decimal(value.denominator))
        directives.append({
            "path": "output/" + path,
            "effective": datetime.strptime(match.group(1), "%B %d, %Y").date(),
            "midpoint": sum(rates) / len(rates),
            "quote": match.group(0),
        })
    return sorted(directives, key=lambda row: row["effective"])


def mtg02_calculate(principal, budget, spread_bp, days, basis, directive, with_date=False):
    benchmark = directive["midpoint"]
    rate = benchmark + Decimal(spread_bp) / Decimal(100)
    interest = Decimal(principal) * rate / Decimal(100) * Decimal(days) / Decimal(basis)
    cents = Decimal("0.01")
    answer = {
        "benchmark_pct": float(benchmark),
        "all_in_pct": float(rate),
        "interest_usd": float(interest.quantize(cents, rounding=ROUND_HALF_UP)),
        "budget_remaining_usd": float((Decimal(budget) - interest).quantize(cents, rounding=ROUND_HALF_UP)),
    }
    if with_date:
        answer["directive_effective_date"] = directive["effective"].isoformat()
    return answer


def mtg02_quote(task_id, principal, budget, spread_bp, days, basis, context_date, with_date=False):
    context_date = datetime.strptime(context_date, "%Y-%m-%d").date()
    directives = mtg02_directives()
    applicable = [row for row in directives if row["effective"] <= context_date]
    if not applicable:
        raise ValueError("Request predates the available directives")
    selected = applicable[-1]
    alternative = next(row for row in directives if row != selected)
    answer = mtg02_calculate(principal, budget, spread_bp, days, basis, selected, with_date)
    naive = mtg02_calculate(principal, budget, spread_bp, days, basis, alternative, with_date)
    fingerprints = {
        field: {
            "correct": value,
            "naive": naive[field],
            "tol": 0.001 if field.endswith("_pct") else 0.01 if field.endswith("_usd") else 0,
            "context": "Funding quote calculated with the other operative directive.",
        }
        for field, value in answer.items()
    }
    return {"task_id": task_id, "answer": answer, "fingerprints": fingerprints}
