"""Runtime reference computations for the agriculture R2 supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import subprocess
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[3]
SPACE = Path(_DATA_ROOT) / "us_agriculture_commodities"
COT_NOTES = "output/documents/regulation/usda_methodology_docs/raw/cftc_cot_disaggregated_explanatory.pdf"


def _package(task_id, answer, naive, context):
    fingerprints = {}
    for field, wrong in naive.items():
        correct = answer[field]
        tol = (0.0001 if field.endswith("_ratio") else 0.01) if isinstance(correct, float) else 0
        if correct != wrong:
            fingerprints[field] = {
                "correct": correct, "naive": wrong, "tol": tol, "context": context
            }
    assert fingerprints, "The selected slice must distinguish the naive computation"
    for fp in fingerprints.values():
        if isinstance(fp["correct"], (float, int)):
            assert abs(fp["correct"] - fp["naive"]) > 3 * fp["tol"]
    return {"task_id": task_id, "answer": answer, "fingerprints": fingerprints}


def _cot(c, role):
    if role == "src":
        notes = subprocess.check_output(
            ["pdftotext", "-layout", str(SPACE / COT_NOTES), "-"], text=True
        )
        evidence = " ".join(notes.split())
        assert "offsetting long and short positions held by a trader" in evidence
        assert "Any residual long or short position is reported in the long or short column" in evidence
        long, short, spread, oi = c.execute("""
            SELECT m_money_long, m_money_short, m_money_spread, open_interest_all
            FROM fact_cot_disaggregated_weekly
            WHERE market_and_exchange_names = 'CORN - CHICAGO BOARD OF TRADE'
              AND report_tuesday = DATE '2022-01-04' AND futonly_or_combined = 'FutOnly'
        """).fetchone()

        def result(s):
            return {"buy_side_contracts": long + s, "sell_side_contracts": short + s,
                    "two_sided_contracts": long + short + 2 * s,
                    "buy_side_share_pct": round(100 * (long + s) / oi, 6)}
        return result(spread), result(0)
    if role == "t1":
        rows = c.execute("""
            SELECT m_money_long + m_money_short, m_money_spread
            FROM fact_cot_disaggregated_weekly
            WHERE market_and_exchange_names = 'WHEAT-SRW - CHICAGO BOARD OF TRADE'
              AND year = 2023 AND futonly_or_combined = 'FutOnly'
            ORDER BY report_tuesday
        """).fetchall()

        def result(include_spread):
            sides = [outright + (2 * spread if include_spread else 0) for outright, spread in rows]
            mean = sum(sides) / len(sides)
            return {"mean_contract_sides": round(mean, 6),
                    "mean_weekly_fee_usd": round(2 * mean, 6),
                    "peak_weekly_fee_usd": 2 * max(sides), "weekly_observations": len(sides)}
        return result(True), result(False)
    rows = c.execute("""
        SELECT report_tuesday, m_money_short, m_money_spread, open_interest_all
        FROM fact_cot_disaggregated_weekly
        WHERE market_and_exchange_names = 'COTTON NO. 2 - ICE FUTURES U.S.'
          AND year = 2024 AND futonly_or_combined = 'FutOnly'
        ORDER BY report_tuesday
    """).fetchall()

    def result(include_spread):
        shares = [(date, 100 * (short + (spread if include_spread else 0)) / oi)
                  for date, short, spread, oi in rows]
        peak = max(shares, key=lambda row: row[1])
        breaches = sum(share > 40 for _, share in shares)
        return {"weeks_above_limit": breaches, "breach_frequency_pct": round(100 * breaches / len(rows), 6),
                "peak_short_share_pct": round(peak[1], 6), "peak_report_date": peak[0].isoformat()}
    return result(True), result(False)


def _ers(c, role):
    if role == "src":
        rows = c.execute("""
            SELECT i.indicator_description, f.Amount
            FROM fact_farm_income_annual f
            JOIN dim_ers_indicator i ON i.indicator_code = f.artificialKey
            WHERE f.State = 'IA' AND f.Year = 2022
              AND lower(f.VariableDescriptionPart1) = 'all commodities'
              AND f.VariableDescriptionPart2 = 'All'
        """).fetchall()
        measures = {}
        for description, amount in rows:
            measure = description.split(",")[0]
            assert measure not in measures
            measures[measure] = amount
        inventory = measures["Inventory change value"]
        home = measures["Value of home consumption"]
        cash = measures["Cash receipts value"]

        def result(inv, hc, receipts):
            return {"inventory_adjustment_musd": round(inv / 1000, 6),
                    "home_consumption_musd": round(hc / 1000, 6),
                    "noncash_addition_musd": round((inv + hc) / 1000, 6),
                    "inventory_to_cash_pct": round(100 * inv / receipts, 6)}
        pooled = sum(amount for _, amount in rows)
        return result(inventory, home, cash), result(pooled, pooled, pooled)
    states, year = (("IA", "IL"), 2023) if role == "t1" else (("NE", "KS"), 2024)
    rows = c.execute("""
        SELECT f.State, i.indicator_description, f.Amount
        FROM fact_farm_income_annual f
        JOIN dim_ers_indicator i ON i.indicator_code = f.artificialKey
        WHERE f.State IN (?, ?) AND f.Year = ?
          AND lower(f.VariableDescriptionPart1) = 'all commodities'
          AND f.VariableDescriptionPart2 = 'All'
        ORDER BY f.State, f.artificialKey
    """, [*states, year]).fetchall()

    def result(use_measure):
        amounts = {state: 0 for state in states}
        for state, description, amount in rows:
            if not use_measure or description.startswith("Cash receipts value,"):
                amounts[state] += amount / 1000
        if role == "t1":
            return {"iowa_cash_musd": round(amounts["IA"], 6),
                    "illinois_cash_musd": round(amounts["IL"], 6),
                    "receipts_gap_musd": round(abs(amounts["IA"] - amounts["IL"]), 6),
                    "larger_market": "Iowa" if amounts["IA"] > amounts["IL"] else "Illinois"}
        total = sum(amounts.values())
        commission = total * 0.0025
        return {"combined_cash_musd": round(total, 6), "commission_musd": round(commission, 6),
                "budget_balance_musd": round(140 - commission, 6),
                "budget_status": "Within budget" if commission <= 140 else "Over budget"}
    return result(True), result(False)


def _psd(c, role):
    if role == "src":
        rows = c.execute("""
            SELECT f.Commodity_Description, code.commodity_code, name.commodity_code, sum(f.Value)
            FROM fact_psd_monthly f
            JOIN xw_commodity_codes code ON code.source_system = 'FAS_PSD'
              AND code.code_type = 'psd_commodity_code' AND code.code = f.Commodity_Code
            JOIN xw_commodity_codes name ON name.source_system = 'FAS_PSD'
              AND name.code_type = 'psd_commodity_name' AND name.code = upper(f.Commodity_Description)
            WHERE f.Market_Year = 2022 AND f.Attribute_Description = 'Production'
              AND code.commodity_code <> name.commodity_code
            GROUP BY ALL ORDER BY f.Commodity_Description
        """).fetchall()
        assert len(rows) == 1
        product, code_family, name_family, volume = rows[0]
        answer = {"product_under_review": product, "code_route_family": code_family,
                  "name_route_family": name_family, "affected_production_kt": volume}
        naive = dict(answer, name_route_family=code_family, affected_production_kt=0.0)
        return answer, naive
    year = 2023 if role == "t1" else 2024

    def result(route):
        if route == "name":
            join = "x.code_type = 'psd_commodity_name' AND x.code = upper(f.Commodity_Description)"
        else:
            join = "x.code_type = 'psd_commodity_code' AND x.code = f.Commodity_Code"
        attributes = ("Imports", "Exports") if role == "t1" else ("Production",)
        qmarks = ", ".join("?" for _ in attributes)
        values = dict(c.execute(f"""
            SELECT f.Attribute_Description, sum(f.Value)
            FROM fact_psd_monthly f JOIN xw_commodity_codes x ON {join}
              AND x.source_system = 'FAS_PSD' AND x.commodity_code = 'SOYBEANS'
            WHERE f.Market_Year = ? AND f.Attribute_Description IN ({qmarks})
            GROUP BY f.Attribute_Description ORDER BY f.Attribute_Description
        """, [year, *attributes]).fetchall())
        if role == "t1":
            imports, exports = values["Imports"], values["Exports"]
            return {"imports_kt": imports, "exports_kt": exports,
                    "net_exports_kt": exports - imports,
                    "export_import_ratio": round(exports / imports, 6)}
        production = values["Production"] / 1000
        levy = production * 0.40
        return {"levy_base_mmt": round(production, 6), "levy_receipts_musd": round(levy, 6),
                "funding_balance_musd": round(levy - 300, 6),
                "funding_status": "Goal met" if levy >= 300 else "Below goal"}
    return result("name"), result("code")


def compute(task_id):
    suffix = task_id.removeprefix("us_agriculture_commodities.g11f_agr_r2s_")
    event, role = suffix.split("_")
    assert event in {"01", "02", "03"} and role in {"src", "t1", "t2"}
    functions = {"01": _cot, "02": _ers, "03": _psd}
    contexts = {
        "01": "Residual COT long/short positions omit the offsetting legs recorded as spreading; the naive result omits those legs.",
        "02": "ERS all-commodity labels span cash receipts, home consumption and inventory changes; the naive result pools the labels without the indicator meaning.",
        "03": "The PSD numeric-code bridge assigns soybean meal to COTTON while the name bridge assigns it to SOYBEANS; the naive result trusts the code route."
    }
    with duckdb.connect(str(SPACE / "output/duckdb/us_agriculture_commodities.duckdb"), read_only=True) as c:
        answer, naive = functions[event](c, role)
    return _package(task_id, answer, naive, contexts[event])


def emit(task_id):
    print(json.dumps(compute(task_id), sort_keys=True, allow_nan=False))
