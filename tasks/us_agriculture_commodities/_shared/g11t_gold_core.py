"""Runtime statutory RFS calculations for AGR-REV-02."""
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from bs4 import BeautifulSoup

from sources import src


def agr_rev_02_task(part):
    path = Path(__file__).resolve().parents[1] / f"us_agriculture_commodities.g11t_agr_rev_02_{part}" / "reference" / "task_full.json"
    return json.loads(path.read_text())


def agr_rev_02_rates():
    path = src("documents/events/ag_policy_events/raw/rfs_set_rule_2023_final.html",
               "us_agriculture_commodities")
    soup = BeautifulSoup(Path(path).read_text(), "html.parser")
    table, = [table for table in soup.find_all("table")
              if table.caption and "Annual Renewable Fuel Standards" in table.caption.get_text(" ", strip=True)]
    headers = [" ".join(cell.get_text(" ", strip=True).split())
               for cell in table.thead.find_all("th")]
    labels = {
        "cellulosic_rins": "Cellulosic biofuel standard (%)",
        "biomass_diesel_rins": "Biomass-based diesel standard (%)",
        "advanced_rins": "Advanced biofuel standard (%)",
        "renewable_rins": "Renewable fuel standard (%)",
    }
    columns = {field: headers.index(label) for field, label in labels.items()}
    years = {date.fromisoformat(agr_rev_02_task(part)["when"]).year
             for part in ("p1", "c")}
    rates = {}
    for row in table.tbody.find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
        if len(cells) != len(headers) or not cells[0].isdigit():
            continue
        year = int(cells[0])
        if year in years:
            rates[year] = {field: Decimal(cells[column]) for field, column in columns.items()}
    if rates.keys() != years:
        raise ValueError("The statutory table is missing a requested annual schedule")
    return rates


def agr_rev_02_alternatives(part):
    task = agr_rev_02_task(part)
    gallons, = re.findall(r"([\d,]+) gallons", task["question"])
    volume = Decimal(gallons.replace(",", ""))
    rates = agr_rev_02_rates()
    answers = []
    for year in sorted(rates):
        answer = {field: int((volume * rate / Decimal(100)).quantize(Decimal(1)))
                  for field, rate in rates[year].items()}
        answer["renewable_standard_pct"] = float(rates[year]["renewable_rins"])
        answers.append(answer)
    return tuple(answers)


def agr_rev_02_result(part):
    old, new = agr_rev_02_alternatives(part)
    task = agr_rev_02_task(part)
    context = agr_rev_02_task("p1") if task["revision_role"] == "K" else task
    context_year = date.fromisoformat(context["when"]).year
    old_year = date.fromisoformat(agr_rev_02_task("p1")["when"]).year
    new_year = date.fromisoformat(agr_rev_02_task("c")["when"]).year
    if context_year not in (old_year, new_year):
        raise ValueError("Delivery context is outside this revision event")
    answer, naive = (old, new) if context_year == old_year else (new, old)
    return {"answer": answer,
            "fingerprints": {
                field: {"correct": value, "naive": naive[field],
                        "tol": 0.001 if field.endswith("_pct") else 1}
                for field, value in answer.items()}}
