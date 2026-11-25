"""Read-only calculations for the six-task A9f power-sector audit.

Existing shared functions are deliberately untouched. Decimal arithmetic keeps
large ledger totals independent of DuckDB's parallel floating-point reduction.
"""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import json
import duckdb

ROOT = Path(f'{_DATA_ROOT}/us_power_sector')
DB = ROOT / 'output/duckdb/us_power_sector.duckdb'


def connection():
    return duckdb.connect(str(DB), read_only=True)


def rounded(value, places=3):
    return float(Decimal(value).quantize(Decimal(10) ** -places, rounding=ROUND_HALF_UP))


def fingerprint(correct, naive, context, field, tol=0):
    assert correct != naive, (field, context)
    return dict(correct=correct, naive=naive, context=context, field=field, tol=tol)


def emit(task_id, result):
    print(json.dumps(dict(task_id=task_id, **result), sort_keys=True, separators=(',', ':')))


def fuel_close(state, plant, year, month, detail=False):
    """Preserve the established plant-month contract and execute wrong paths too."""
    from rebuild_pw_core import compute_fuel
    from g8r_pw_jit_02_core import compute_source_detail

    if detail:
        full, _, checks = compute_source_detail(state, plant, year, month)
        answer = {k: v for k, v in full.items() if k not in ('plant_id_eia', 'state', 'period')}
    else:
        answer, _, checks = compute_fuel(state, plant, year, month)
    with connection() as c:
        c.execute('''CREATE TEMP VIEW parsed_fuel AS
            SELECT *, try_cast(total_fuel_consumption_mmbtu AS DECIMAL(24,6)) AS heat,
                      try_cast(elec_fuel_consumption_mmbtu AS DECIMAL(24,6)) AS electric,
                      try_cast(fuel_consumed_units AS DECIMAL(24,6)) AS physical
            FROM fact_eia923_fuel_consumption''')
        params = [state, str(plant), year, year, month]
        where = '"Plant State"=? AND plant_id_eia=? AND report_year=? AND year=? AND report_month=?'
        records = c.execute(f'''SELECT energy_source_code, prime_mover_code, heat, electric,
                                      physical FROM parsed_fuel WHERE {where}
                                ORDER BY energy_source_code, prime_mover_code''', params).fetchall()
        history_rows, history_heat = c.execute('''SELECT count(*), sum(heat)
            FROM parsed_fuel WHERE plant_id_eia=?''', [str(plant)]).fetchone()
        year_rows = c.execute('''SELECT count(*) FROM parsed_fuel
            WHERE "Plant State"=? AND plant_id_eia=? AND report_year=?''', [state, str(plant), year]).fetchone()[0]
        national = c.execute('''SELECT sum(heat) FROM parsed_fuel
            WHERE report_year=? AND year=? AND report_month=?''', [year, year, month]).fetchone()[0]
        coalesced_missing = c.execute(f'''SELECT count(*) FILTER (
            WHERE coalesce(heat,0) IS NULL OR coalesce(electric,0) IS NULL)
            FROM parsed_fuel WHERE {where}''', params).fetchone()[0]
        kept_rows = sum(h is not None and e is not None for _, _, h, e, _ in records)
        physical = sum((p for _, _, _, _, p in records if p is not None), Decimal())
        max_per_fuel = c.execute(f'''SELECT sum(h) FROM
            (SELECT max(heat) AS h FROM parsed_fuel WHERE {where} GROUP BY energy_source_code)''', params).fetchone()[0]
    fps = {}

    def add(name, field, wrong, context, tol=0, correct=None):
        value = answer[field] if correct is None else correct
        if value != wrong:
            fps[name] = fingerprint(value, wrong, context, field, tol)

    add('plant_history_rows', 'source_rows', history_rows, 'Count all years for the plant identifier.')
    add('whole_year_rows', 'source_rows', year_rows, 'Omit the requested reporting month.')
    add('plant_history_heat', 'total_fuel_consumption_mmbtu', rounded(history_heat), 'Sum plant history instead of the monthly population.')
    add('coerce_missing', 'sentinel_rows', coalesced_missing, 'Count missing values after coalescing failed numeric parses to zero.')
    add('discard_missing_records', 'source_rows', kept_rows, 'Remove exception rows before counting source coverage.')
    add('physical_units_as_heat', 'total_fuel_consumption_mmbtu', rounded(physical), 'Add fuel quantities without reconciling their heterogeneous physical units.')
    add('deduplicate_fuel', 'total_fuel_consumption_mmbtu', rounded(max_per_fuel), 'Keep the largest prime-mover heat row for each fuel instead of summing.')
    top = answer['top_fuels']
    if top and answer['total_fuel_consumption_mmbtu']:
        correct = top[0]['share']
        add('national_denominator', 'top_fuels.0.share', rounded(Decimal(top[0]['total_fuel_consumption_mmbtu']) / national, 6),
            'Divide the leading local fuel heat by national heat for the reporting month.', 0.000001, correct)
        shown = sum(x['total_fuel_consumption_mmbtu'] for x in top)
        add('displayed_denominator', 'top_fuels.0.share', rounded(Decimal(top[0]['total_fuel_consumption_mmbtu']) / shown, 6),
            'Normalize only the displayed leading fuels.', 0.000001, correct)
    checks['source_records'] = [dict(fuel=f, prime_mover=p, heat=None if h is None else float(h),
        electric=None if e is None else float(e)) for f, p, h, e, _ in records]
    return dict(answer=answer, fingerprints=fps, data_checks=checks)


def generation_archive():
    """EIA-923 Schedule 3: net generation retains station-use deficits."""
    with connection() as c:
        c.execute('''CREATE TEMP VIEW gen AS SELECT *,
            try_cast(net_generation_mwh AS DECIMAL(24,6)) AS mwh
            FROM fact_eia923_generation''')
        n, neg, signed, clipped, magnitude, missing, abs_total = c.execute('''SELECT count(*),
            count(*) FILTER (WHERE mwh<0), sum(mwh),
            sum(CASE WHEN mwh<0 THEN 0 ELSE mwh END),
            -sum(mwh) FILTER (WHERE mwh<0), count(*) FILTER (WHERE mwh IS NULL),
            sum(abs(mwh)) FROM gen''').fetchone()
        grouped_negative = c.execute('''SELECT count(*) FROM
            (SELECT sum(mwh) AS v FROM gen GROUP BY plant_id_eia, report_year, report_month)
            WHERE v<0''').fetchone()[0]
        removed_negative = c.execute('''SELECT count(*) FILTER (WHERE mwh<0)
            FROM gen WHERE mwh>=0''').fetchone()[0]

    answer = dict(generation_rows=n, negative_rows=neg, signed_generation_mwh=rounded(signed),
        zero_clipped_generation_mwh=rounded(clipped), negative_mwh_magnitude=rounded(magnitude),
        generation_rule='retain_signed_values')
    return dict(answer=answer, fingerprints={
        'clipped_total': fingerprint(answer['signed_generation_mwh'], answer['zero_clipped_generation_mwh'],
            'Replace below-zero source observations with zero before summation.', 'signed_generation_mwh', 0.001),
        'absolute_total': fingerprint(answer['signed_generation_mwh'], rounded(abs_total),
            'Strip minus signs instead of preserving station-use deficits.', 'signed_generation_mwh', 0.001),
        'netted_negative_rows': fingerprint(neg, grouped_negative,
            'Count negative plant-month aggregates instead of affected source observations.', 'negative_rows'),
        'removed_negative_rows': fingerprint(neg, removed_negative,
            'Count negative observations only after the cleanup filter.', 'negative_rows')},
        data_checks=dict(missing_rows=missing, definition='EIA-923 instructions, Schedule 3, Part A item 13 and Part B item 8'))


def carbon_release():
    """PUDL interval mass is already in short tons; time weighting is the trap.

    Source: archived PUDL dictionary core_epacems__hourly_emissions columns.
    EPA Plain English Guide section 3.4.4 converts rates, not interval masses.
    """
    with connection() as c:
        n, mass, weighted, hours, partial_mass, partial_rows = c.execute('''WITH x AS (
            SELECT cast(co2_mass_tons AS DECIMAL(24,6)) AS mass,
                   cast(operating_time_hours AS DECIMAL(12,6)) AS hours
            FROM fact_cems_hourly_emissions)
            SELECT count(*), sum(mass), sum(mass*hours), sum(hours),
                   sum(mass) FILTER (WHERE hours>0 AND hours<1),
                   count(*) FILTER (WHERE hours>0 AND hours<1) FROM x''').fetchone()
    answer = dict(cems_rows=n, release_co2_tons=rounded(mass),
        time_weighted_comparison_tons=rounded(weighted), operating_hours=rounded(hours),
        partial_hour_co2_tons=rounded(partial_mass), co2_rule='sum_reported_interval_mass')
    return dict(answer=answer, fingerprints={
        'weight_interval_mass_again': fingerprint(answer['release_co2_tons'], answer['time_weighted_comparison_tons'],
            'Apply a rate-to-mass conversion to a source column that already contains interval mass.', 'release_co2_tons', 0.001),
        'clock_rows_as_operating_hours': fingerprint(answer['operating_hours'], n,
            'Treat each CEMS record as a complete operating hour.', 'operating_hours', 0.001),
        'metric_tonnes_as_short_tons': fingerprint(answer['release_co2_tons'], rounded(mass*Decimal('0.90718474')),
            'Convert US short tons to metric tonnes but publish the result as filing-unit tons.', 'release_co2_tons', 0.001)},
        data_checks=dict(partial_operating_rows=partial_rows,
            definition='PUDL core_epacems__hourly_emissions dictionary: Carbon dioxide emissions in short tons.',
            rate_conversion_scope='EPA Part 75 Plain English Guide section 3.4.4 applies to hourly mass emission rates.'))
