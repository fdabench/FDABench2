"""Runtime reference computations for the PW R2 supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import json
import re
import statistics
import subprocess

import duckdb


def r2s_workspace():
    return Path(_DATA_ROOT) / "us_power_sector"


def r2s_instructions():
    path = r2s_workspace() / "output/documents/regulation/eia_form_instructions/raw/eia923_instructions_2024.pdf"
    return subprocess.check_output(["pdftotext", "-layout", str(path), "-"], text=True)


def r2s_number(value):
    return float(round(value, 6))


def r2s_receipts(connection, state, year, contracts=False):
    if contracts:
        query = '''SELECT "Contract Expiration Date", SUPPLIER, QUANTITY
                   FROM fact_eia923_fuel_receipts
                   WHERE "Plant State" = ? AND report_year = ? AND report_month = 12
                     AND energy_source_code = 'SUB' AND "Purchase Type" IN ('C', 'NC')
                   ORDER BY ALL'''
        return [(int(expiry), supplier, Decimal(quantity))
                for expiry, supplier, quantity in connection.execute(query, [state, year]).fetchall()]
    query = '''SELECT SUPPLIER, QUANTITY, "Average Heat Content", FUEL_COST
               FROM fact_eia923_fuel_receipts
               WHERE "Plant State" = ? AND report_year = ? AND energy_source_code = 'SUB'
               ORDER BY ALL'''
    return [(supplier, Decimal(quantity), Decimal(heat), Decimal(cost))
            for supplier, quantity, heat, cost in connection.execute(query, [state, year]).fetchall()]


def r2s_cost(connection, role):
    state, year = {"src": ("GA", 2022), "t1": ("AL", 2023), "t2": ("MO", 2024)}[role]
    if role == "src":
        evidence = r2s_instructions()
        unit = re.search(r"delivered cost of the fuel in (\w+) per million Btu", evidence).group(1)
        scale = {"cents": Decimal("0.01"), "dollars": Decimal(1)}[unit]
    else:
        scale = Decimal("0.01")
    rows = r2s_receipts(connection, state, year)

    def calculate(price_scale):
        heat_total = sum(q * h for _, q, h, _ in rows)
        spend = sum(q * h * p * price_scale for _, q, h, p in rows)
        if role == "src":
            suppliers = defaultdict(lambda: [Decimal(0), Decimal(0)])
            for supplier, quantity, heat, price in rows:
                suppliers[supplier][0] += quantity
                suppliers[supplier][1] += quantity * heat * price * price_scale
            total_quantity = sum(q for _, q, _, _ in rows)
            leader = min(suppliers, key=lambda s: (-suppliers[s][1] / suppliers[s][0], s))
            average = spend / total_quantity
            return {"average_dollars_per_ton": r2s_number(average),
                    "highest_cost_supplier": leader,
                    "supplier_premium_dollars_per_ton": r2s_number(suppliers[leader][1] / suppliers[leader][0] - average),
                    "supplier_volume_share_pct": r2s_number(suppliers[leader][0] / total_quantity * 100)}
        if role == "t1":
            rebate = spend * Decimal("0.02")
            return {"delivered_spend_dollars": r2s_number(spend),
                    "rebate_dollars": r2s_number(rebate),
                    "net_budget_dollars": r2s_number(spend - rebate),
                    "received_heat_mmbtu": r2s_number(heat_total)}
        expensive = [(q * h, p * price_scale) for _, q, h, p in rows if p * price_scale > 2]
        heat = sum(h for h, _ in expensive)
        share = heat / heat_total * 100
        return {"above_budget_heat_mmbtu": r2s_number(heat),
                "above_budget_heat_share_pct": r2s_number(share),
                "above_budget_price_dollars_per_mmbtu": r2s_number(sum(h * p for h, p in expensive) / heat),
                "planning_status": "Above the planning limit" if share > 40 else "Within the planning limit"}

    return calculate(scale), calculate(Decimal(1))


def r2s_expiry_month(code):
    month, short_year = divmod(code, 100)
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid expiration month: {code}")
    return (2000 + short_year) * 12 + month - 1


def r2s_contracts(connection, role):
    state, year = {"src": ("MI", 2022), "t1": ("MN", 2024), "t2": ("MO", 2023)}[role]
    if role == "src":
        evidence = r2s_instructions()
        layout = re.search(r"Contract Expiration Date \((\w+)\)", evidence).group(1)
        if layout != "MMYY":
            raise ValueError(f"Unsupported documented expiration layout: {layout}")
    rows = r2s_receipts(connection, state, year, contracts=True)
    total = sum(q for _, _, q in rows)
    origin = year * 12 + 11

    def calculate(naive):
        if role == "src":
            codes = sorted({code for code, _, _ in rows}, key=(lambda code: code) if naive else r2s_expiry_month)
            first = r2s_expiry_month(codes[0]) - origin
            last = r2s_expiry_month(codes[-1]) - origin
            return {"shortest_remaining_months": first, "longest_remaining_months": last,
                    "renewal_span_months": last - first, "distinct_expiration_months": len(codes)}
        if role == "t1":
            cutoff = 2025 * 12 + 2
            selected = [(code, supplier, q) for code, supplier, q in rows
                        if (code <= 325 if naive else r2s_expiry_month(code) <= cutoff)]
            volume = sum(q for _, _, q in selected)
            share = volume / total * 100
            return {"renewal_volume_tons": r2s_number(volume), "renewal_receipt_count": len(selected),
                    "renewal_volume_share_pct": r2s_number(share),
                    "workload_status": "Above the planning limit" if share > 30 else "Within the planning limit"}
        future = [(code, supplier, q) for code, supplier, q in rows if r2s_expiry_month(code) > origin]
        next_code = min((code for code, _, _ in future), key=(lambda code: code) if naive else r2s_expiry_month)
        selected = [(supplier, q) for code, supplier, q in future if code == next_code]
        next_year, next_month = divmod(r2s_expiry_month(next_code), 12)
        volume = sum(q for _, q in selected)
        return {"next_renewal_month": f"{next_year:04d}-{next_month + 1:02d}",
                "scheduled_volume_tons": r2s_number(volume),
                "scheduled_supplier_count": len({supplier for supplier, _ in selected}),
                "scheduled_volume_share_pct": r2s_number(volume / total * 100)}

    return calculate(False), calculate(True)


def r2s_nuclear(connection, role):
    year, state = {"src": (2021, "IL"), "t1": (2023, "PA"), "t2": (2024, None)}[role]
    query = '''SELECT plant_id_eia, "Nuclear Unit Id", SUM(TRY_CAST(net_generation_mwh AS DOUBLE))
               FROM fact_eia923_generation
               WHERE energy_source_code = 'NUC' AND report_year = ?'''
    parameters = [year]
    if state:
        query += ' AND "Plant State" = ?'
        parameters.append(state)
    query += ' GROUP BY plant_id_eia, "Nuclear Unit Id" HAVING SUM(TRY_CAST(net_generation_mwh AS DOUBLE)) IS NOT NULL ORDER BY ALL'
    rows = connection.execute(query, parameters).fetchall()
    stations = defaultdict(list)
    for plant, unit, generation in rows:
        if not unit or unit == ".":
            raise ValueError("Missing nuclear unit identity")
        stations[plant].append(generation)
    plant_totals = [sum(units) for units in stations.values()]
    if role == "src":
        multiple = [units for units in stations.values() if len(units) > 1]
        answer = {"multi_reactor_station_count": len(multiple),
                  "reactors_at_multi_reactor_stations": sum(len(units) for units in multiple),
                  "largest_station_reactor_count": max(map(len, stations.values())),
                  "multi_reactor_generation_share_pct": r2s_number(sum(map(sum, multiple)) / sum(plant_totals) * 100)}
        collapsed = [[sum(units)] for units in stations.values()]
        naive_multiple = [units for units in collapsed if len(units) > 1]
        naive = {"multi_reactor_station_count": len(naive_multiple),
                 "reactors_at_multi_reactor_stations": sum(map(len, naive_multiple)),
                 "largest_station_reactor_count": max(map(len, collapsed)),
                 "multi_reactor_generation_share_pct": r2s_number(sum(map(sum, naive_multiple)) / sum(plant_totals) * 100)}
        return answer, naive

    def calculate(values):
        if role == "t1":
            return {"mean_station_generation_mwh": r2s_number(statistics.mean(values)),
                    "median_station_generation_mwh": r2s_number(statistics.median(values)),
                    "lowest_station_generation_mwh": r2s_number(min(values)),
                    "highest_station_generation_mwh": r2s_number(max(values))}
        eligible = [value for value in values if value > 8_000_000]
        return {"qualifying_station_count": len(eligible),
                "qualifying_generation_twh": r2s_number(sum(eligible) / 1_000_000),
                "qualifying_fleet_share_pct": r2s_number(sum(eligible) / sum(values) * 100),
                "qualifying_mean_generation_twh": r2s_number(statistics.mean(eligible) / 1_000_000)}

    return calculate(plant_totals), calculate([generation for _, _, generation in rows])


def r2s_solve(task_id):
    match = re.fullmatch(r"us_power_sector\.g11f_pw_r2s_0([123])_(src|t1|t2)", task_id)
    if not match:
        raise ValueError(task_id)
    family, role = match.groups()
    with duckdb.connect(str(r2s_workspace() / "output/duckdb/us_power_sector.duckdb"), read_only=True) as connection:
        connection.execute("SET threads = 1")
        answer, naive = {"1": r2s_cost, "2": r2s_contracts, "3": r2s_nuclear}[family](connection, role)
    return {"task_id": task_id, "answer": answer, "naive": naive}


def r2s_main(task_id):
    print(json.dumps(r2s_solve(task_id), sort_keys=True, separators=(",", ":")))
