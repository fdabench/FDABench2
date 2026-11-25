"""Runtime references for the three batch understanding supplements."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path

import duckdb
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[3]
SPACE = Path(_DATA_ROOT) / "uk_gcloud_saas"
SALES_NOTE = "output/documents/spending/gcloud_sales_pre2019/notes/gcloud_sales_landing_2018.html"
LAUNCH_NOTE = "output/documents/framework/gcloud_framework_docs/notes/gcloud_14_go_live.html"


def r2s_money(value):
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def r2s_document(path):
    return BeautifulSoup((SPACE / path).read_text(), "html.parser").get_text(" ", strip=True)


def r2s_sales(c, role):
    text = r2s_document(SALES_NOTE)
    match = re.search(r"Total up to .*?\((excluding|including) VAT\)", text)
    if match is None:
        raise ValueError("Sales publication no longer establishes its VAT basis")
    year = {"src": 2016, "t1": 2017, "t2": 2018}[role]
    total, months = c.execute(
        "SELECT sum(CAST(evidenced_spend AS DECIMAL(24,6))), "
        "count(DISTINCT return_month_iso) FROM gcloud_sales_pre2019 "
        "WHERE year(return_month_start) = ?", [year]
    ).fetchone()
    rate = Decimal("0.20")
    net = total if match[1] == "excluding" else total / (1 + rate)
    naive_net = total / (1 + rate)

    def calculate(base):
        if role == "src":
            tax = base * rate
            budget = Decimal("150000000")
            return {
                "tax_reserve_gbp": r2s_money(tax),
                "quarterly_provision_gbp": r2s_money(tax / 4),
                "monthly_provision_gbp": r2s_money(tax / months),
                "reserve_decision": "Increase reserve" if tax > budget else "Reserve sufficient",
            }
        gross = base * (1 + rate)
        if role == "t1":
            budget = Decimal("1100000000")
            return {
                "cash_required_gbp": r2s_money(gross),
                "funding_gap_gbp": r2s_money(max(gross - budget, Decimal(0))),
                "budget_used_pct": r2s_money(gross / budget * 100),
                "funding_decision": "Additional funding needed" if gross > budget else "Budget sufficient",
            }
        budget = Decimal("300000000")
        monthly = gross / months
        full = int((budget / monthly).to_integral_value(rounding=ROUND_FLOOR))
        return {
            "monthly_cash_run_rate_gbp": r2s_money(monthly),
            "months_affordable": r2s_money(budget / monthly),
            "complete_months_affordable": full,
            "cash_after_complete_months_gbp": r2s_money(budget - full * monthly),
        }

    return calculate(net), calculate(naive_net), "The sales amount is mistaken for a VAT-inclusive cash amount."


def r2s_awards(c, role):
    year = {"src": 2019, "t1": 2020, "t2": 2021}[role]
    rows = c.execute(
        "SELECT notice_id, slice_key, buyer_name, CAST(award_value_gbp AS DECIMAL(24,6)) "
        "FROM fact_procurement_award WHERE year(published_date) = ? "
        "ORDER BY notice_id, slice_key", [year]
    ).fetchall()
    notices = {}
    for notice, _, buyer, value in rows:
        if notice in notices and notices[notice] != (buyer, value):
            raise ValueError("Repeated notice has conflicting buyer or award value")
        notices[notice] = (buyer, value)

    def calculate(population):
        values = [value for _, value in population if value is not None]
        total = sum(values, Decimal(0))
        if role == "src":
            return {
                "records_received": len(rows),
                "separate_awards": len(population),
                "import_disclosed_value_gbp": r2s_money(total),
                "value_clarification_queue": sum(value is None for _, value in population),
            }
        if role == "t1":
            large = [value for value in values if value > Decimal("10000000")]
            return {
                "large_awards": len(large),
                "large_award_share_pct": r2s_money(Decimal(len(large)) / len(population) * 100),
                "mean_large_award_gbp": r2s_money(sum(large) / len(large)),
                "largest_award_gbp": r2s_money(max(large)),
            }
        buyers = {}
        for buyer, value in population:
            subtotal, count = buyers.get(buyer, (Decimal(0), 0))
            buyers[buyer] = (subtotal + (value or Decimal(0)), count + 1)
        leader, (value, count) = min(buyers.items(), key=lambda item: (-item[1][0], item[0]))
        return {
            "leading_buyer": leader,
            "leading_buyer_value_gbp": r2s_money(value),
            "leading_buyer_share_pct": r2s_money(value / total * 100),
            "leading_buyer_awards": count,
        }

    return (
        calculate(list(notices.values())),
        calculate([(buyer, value) for _, _, buyer, value in rows]),
        "Quarterly extraction rows are mistaken for separate award notices.",
    )


def r2s_launch(c, role):
    text = r2s_document(LAUNCH_NOTE)
    match = re.search(r"Published (\d{1,2} [A-Za-z]+ \d{4})", text)
    if match is None or "is now live for customers to buy from" not in text:
        raise ValueError("Launch notice no longer establishes customer availability")
    launch = datetime.strptime(match[1], "%d %B %Y").date()
    nominal = date.fromisoformat(c.execute(
        "SELECT start_date FROM dim_framework WHERE framework_id = ?", ["g-cloud-14"]
    ).fetchone()[0])

    def calculate(start):
        if role == "src":
            booked = date(2024, 11, 4)
            first = max(booked, start)
            return {
                "first_workshop_day": first.isoformat(),
                "booking_delay_days": (first - booked).days,
                "last_workshop_day": (first + timedelta(days=7 * (3 - 1))).isoformat(),
                "booking_decision": "Move booking" if first > booked else "Keep booking",
            }
        if role == "t1":
            count, buyers, active = c.execute(
                "SELECT count(DISTINCT notice_id), count(DISTINCT buyer_name), "
                "count(DISTINCT published_date) FROM fact_procurement_award "
                "WHERE published_date >= ? AND published_date < ?",
                [start, start + timedelta(days=30)],
            ).fetchone()
            return {
                "published_notices": count,
                "participating_buyers": buyers,
                "publication_days": active,
                "notices_per_calendar_day": r2s_money(Decimal(count) / 30),
            }
        first, last, count = c.execute(
            "SELECT min(published_date), max(published_date), count(DISTINCT notice_id) "
            "FROM fact_procurement_award WHERE buyer_name = ? "
            "AND published_date >= ? AND published_date <= ?",
            ["UK SHARED BUSINESS SERVICES LIMITED", start, date(2024, 12, 31)],
        ).fetchone()
        return {
            "first_publication_day": first.isoformat(),
            "wait_to_first_publication_days": (first - start).days,
            "last_publication_day": last.isoformat(),
            "buyer_notices_to_year_end": count,
        }

    return calculate(launch), calculate(nominal), "The framework dimension start is mistaken for customer go-live."


def r2s_run(task_id):
    suffix = task_id.split("_r2s_", 1)[1]
    number, role = suffix.split("_")
    functions = {"01": r2s_sales, "02": r2s_awards, "03": r2s_launch}
    if role not in {"src", "t1", "t2"}:
        raise ValueError(role)
    with duckdb.connect(str(SPACE / "output/duckdb/uk_gcloud_saas.duckdb"), read_only=True) as c:
        c.execute("SET threads=1")
        answer, naive, context = functions[number](c, role)
    fingerprints = {
        field: {"correct": value, "naive": naive[field],
                "tol": 0.01 if isinstance(value, float) else 0, "context": context}
        for field, value in answer.items() if value != naive[field]
    }
    return {"task_id": task_id, "answer": answer, "fingerprints": fingerprints}


def r2s_main(task_id):
    print(json.dumps(r2s_run(task_id), sort_keys=True, separators=(",", ":")))
