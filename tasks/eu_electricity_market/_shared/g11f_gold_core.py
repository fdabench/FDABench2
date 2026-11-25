"""Runtime reference computations for the EU R2 supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import datetime as dt
import json
from pathlib import Path
import subprocess
from html.parser import HTMLParser

import duckdb


ROOT = Path(__file__).resolve().parents[3]
SPACE = Path(_DATA_ROOT) / "eu_electricity_market"
DB = SPACE / "output/duckdb/eu_electricity_market.duckdb"
DOCS = SPACE / "output/documents/methodology/eu_data_methodology/raw"


class _R2SText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _r2s_guide():
    return " ".join(subprocess.check_output(
        ["pdftotext", "-layout", str(DOCS / "eurostat_energy_balance_guide.pdf"), "-"],
        text=True,
    ).split())


def _r2s_balance(con, country, year, product, flows):
    rows = con.execute(
        "SELECT nrg_bal, CAST(value_terajoule AS DECIMAL(20,6)) "
        "FROM regulation_eurostat WHERE country_iso2=? AND year=? "
        "AND siec=? AND unit='GWH' AND nrg_bal IN (SELECT unnest(?))",
        [country, str(year), product, flows],
    ).fetchall()
    if len(rows) != len(flows) or any(v is None for _, v in rows):
        raise ValueError("Missing or duplicate energy-balance observations")
    return {k: float(v) for k, v in rows}


def _r2s_stock(con, role):
    guide = _r2s_guide()
    if "Positive value for stock changes means stock draw" not in guide:
        raise ValueError("Stock convention is not supported by the archived guide")
    change_sign = -1
    if role == "src":
        stock = _r2s_balance(con, "AT", 2023, "G3000", ["STK_CHG"])["STK_CHG"]

        def calculate(sign):
            movement = sign * stock
            closing = 20000 + movement
            return {"closing_inventory_gwh": round(closing, 3),
                    "inventory_movement_gwh": round(movement, 3),
                    "unused_storage_gwh": round(30000 - closing, 3),
                    "inventory_direction": "Increase" if movement > 0 else "Decrease" if movement < 0 else "Unchanged"}
    elif role == "t1":
        stock = _r2s_balance(con, "DE", 2024, "G3000", ["STK_CHG"])["STK_CHG"]

        def calculate(sign):
            purchase = max(-sign * stock, 0)
            return {"restoration_gwh": round(purchase, 3),
                    "order_mwh": round(purchase * 1000, 3),
                    "purchase_budget_eur": round(purchase * 1000 * 40, 2),
                    "procurement_action": "Buy gas" if purchase > 0 else "No purchase"}
    else:
        stocks = {name: _r2s_balance(con, code, 2023, "G3000", ["STK_CHG"])["STK_CHG"]
                  for name, code in [("Netherlands", "NL"), ("Italy", "IT")]}

        def calculate(sign):
            movements = {k: sign * v for k, v in stocks.items()}
            winner = max(movements, key=movements.get)
            return {"larger_addition_market": winner,
                    "netherlands_minus_italy_gwh": round(movements["Netherlands"] - movements["Italy"], 3),
                    "larger_to_smaller_ratio": round(max(movements.values()) / min(movements.values()), 6),
                    "combined_addition_gwh": round(sum(movements.values()), 3)}
    return calculate(change_sign), calculate(-change_sign)


def _r2s_rain(con, role):
    parser = _R2SText()
    parser.feed((DOCS / "openmeteo_historical_api_doc.html").read_text())
    doc = " ".join(" ".join(parser.parts).split())
    if "Total precipitation (rain, showers, snow) sum of the preceding hour." not in doc:
        raise ValueError("Precipitation timing is not supported by the archived guide")
    lag = dt.timedelta(hours=1)
    if role == "src":
        stamp, depth = con.execute(
            "SELECT ts_utc, precipitation FROM openmeteo_de "
            "WHERE ts_utc >= '2023-05-01T01:00:00Z' AND ts_utc <= '2023-06-01T00:00:00Z' "
            "ORDER BY precipitation DESC NULLS LAST, ts_utc LIMIT 1"
        ).fetchone()
        finish = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))

        def calculate(offset):
            start = finish - offset
            return {"wettest_start_utc": start.isoformat().replace("+00:00", "Z"),
                    "wettest_finish_utc": (start + lag).isoformat().replace("+00:00", "Z"),
                    "wettest_depth_mm": round(depth, 3), "operating_date": start.date().isoformat()}
        return calculate(lag), calculate(dt.timedelta())
    if role == "t1":
        def calculate(offset_hours):
            total, interrupted = con.execute(
                "SELECT SUM(precipitation), COUNT(*) FILTER (WHERE precipitation >= 2) "
                "FROM openmeteo_fr WHERE CAST(ts_utc AS TIMESTAMPTZ) - ? * INTERVAL '1 hour' "
                ">= TIMESTAMPTZ '2024-01-17 08:00:00+00' AND "
                "CAST(ts_utc AS TIMESTAMPTZ) - ? * INTERVAL '1 hour' "
                "< TIMESTAMPTZ '2024-01-17 12:00:00+00'",
                [offset_hours, offset_hours],
            ).fetchone()
            return {"shift_precipitation_mm": round(total, 3), "interrupted_hours": interrupted,
                    "standby_cost_eur": interrupted * 250,
                    "maintenance_decision": "Reschedule" if interrupted >= 4 else "Proceed"}
    else:
        def calculate(offset_hours):
            n, mean, low, high = con.execute(
                "SELECT COUNT(*), AVG(t.temperature_2m), MIN(t.temperature_2m), MAX(t.temperature_2m) "
                "FROM openmeteo_nl r JOIN openmeteo_nl t ON "
                "CAST(t.ts_utc AS TIMESTAMPTZ) = CAST(r.ts_utc AS TIMESTAMPTZ) - ? * INTERVAL '1 hour' "
                "WHERE t.ts_utc >= '2024-02-06T18:00:00Z' AND t.ts_utc < '2024-02-07T00:00:00Z' "
                "AND r.precipitation >= 2",
                [offset_hours],
            ).fetchone()
            return {"wet_intervals": n, "mean_start_temperature_c": round(mean, 6),
                    "coldest_start_temperature_c": round(low, 3), "warmest_start_temperature_c": round(high, 3)}
    return calculate(lag.total_seconds() / 3600), calculate(0)


def _r2s_inland(con, role):
    guide = _r2s_guide()
    if "Gross inland consumption = + Gross available energy" not in guide:
        raise ValueError("Gross inland consumption definition is missing")
    if "quantity of energy necessary to satisfy inland consumption (inland fuel deliveries)" not in guide:
        raise ValueError("Inland delivery definition is missing")
    total_definition = guide.split("Total energy supply =", 1)[1].split("For total of all products", 1)[0]
    if "International aviation" not in total_definition:
        raise ValueError("International aviation boundary is missing")
    adjustment = "INTAVI"
    if role == "src":
        values = _r2s_balance(con, "IT", 2023, "TOTAL", ["GIC", adjustment])

        def calculate(adjust):
            gap = values[adjustment] if adjust else 0
            amount = values["GIC"] - gap
            return {"domestic_book_gwh": round(amount, 3), "headline_gap_gwh": round(gap, 3),
                    "domestic_fraction_pct": round(amount / values["GIC"] * 100, 6),
                    "headline_assessment": "Overstates domestic book" if gap > 0 else "Matches domestic book"}
    elif role == "t1":
        values = {code: _r2s_balance(con, code, 2024, "TOTAL", ["GIC", adjustment]) for code in ["FR", "DE"]}

        def calculate(adjust):
            amounts = {code: v["GIC"] - (v[adjustment] if adjust else 0) for code, v in values.items()}
            total = sum(amounts.values())
            french = amounts["FR"] / total * 10000000
            return {"france_allocation_eur": round(french, 2),
                    "germany_allocation_eur": round(10000000 - french, 2),
                    "france_allocation_pct": round(amounts["FR"] / total * 100, 6),
                    "larger_allocation": "France" if amounts["FR"] > amounts["DE"] else "Germany"}
    else:
        values = _r2s_balance(con, "ES", 2024, "TOTAL", ["GIC", adjustment])

        def calculate(adjust):
            base = values["GIC"] - (values[adjustment] if adjust else 0)
            forecast = base * 1.02
            return {"reference_supply_gwh": round(base, 3), "planned_supply_gwh": round(forecast, 3),
                    "ceiling_headroom_gwh": round(1400000 - forecast, 3),
                    "planning_status": "Within ceiling" if forecast <= 1400000 else "Above ceiling"}
    return calculate(True), calculate(False)


def r2s_compute(task_id):
    suffix = task_id.split(".g11f_eu_r2s_", 1)[1]
    event, role = suffix.split("_")
    if role not in {"src", "t1", "t2"}:
        raise ValueError(task_id)
    with duckdb.connect(str(DB), read_only=True) as con:
        con.execute("SET threads=1")
        correct, naive = {"01": _r2s_stock, "02": _r2s_rain, "03": _r2s_inland}[event](con, role)
    fingerprints = {}
    for field, value in correct.items():
        tol = 0.01 if isinstance(value, float) else 0
        if field.endswith(("_ratio", "_pct")) or "mean_" in field:
            tol = 0.000001
        if value != naive[field]:
            fingerprints[field] = {"correct": value, "naive": naive[field], "tol": tol,
                                   "context": {"01": "Opposite interpretation of the stock-change sign",
                                               "02": "Precipitation assigned to the following hour",
                                               "03": "Gross inland consumption used for inland fuel deliveries"}[event]}
    return {"answer": correct, "fingerprints": fingerprints}


def r2s_main(task_id):
    print(json.dumps(r2s_compute(task_id), sort_keys=True, separators=(",", ":")))
