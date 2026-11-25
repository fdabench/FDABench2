"""Runtime workbook calculations for AGR-REV-01."""

import xlrd

from sources import src


def agr_rev_01_corn(code, month):
    """Select the corn marketing-year projection by its vintage heading."""
    path = src(f'datasets/outlook/raw/wasde_monthly/wasde{code}.xls',
               'us_agriculture_commodities')
    book = xlrd.open_workbook(path)
    sheet = book.sheet_by_name('Page 12')
    start, = [r for r in range(sheet.nrows)
              if str(sheet.cell_value(r, 0)).strip() == 'CORN']
    col, = [c for c in range(sheet.ncols)
            if sheet.cell_value(start + 1, c) == month
            and str(sheet.cell_value(start, c)).startswith('2025/26')]
    assert 'Million Bushels' in [sheet.cell_value(r, c)
                                for r in range(start, sheet.nrows)
                                for c in range(sheet.ncols)]
    return {str(sheet.cell_value(r, 0)).strip(): float(sheet.cell_value(r, col))
            for r in range(start + 2, sheet.nrows)
            if sheet.cell_type(r, col) == xlrd.XL_CELL_NUMBER
            and str(sheet.cell_value(r, 0)).strip()}


def agr_rev_01_answer(part, rows, production, baseline=None):
    supply = rows['Beginning Stocks'] + production + rows['Imports']
    carryout = supply - rows['Use, Total']
    if part == 'p1':
        return {'production_mbu': production,
                'harvested_area_million_acres': rows['Area Harvested'],
                'yield_bushels_per_acre': rows['Yield per Harvested Acre'],
                'production_change_mbu': production - baseline['Production']}
    if part == 'p2':
        return {'total_supply_mbu': supply, 'total_use_mbu': rows['Use, Total'],
                'ending_stocks_mbu': carryout,
                'stocks_to_use_pct': round(carryout / rows['Use, Total'] * 100, 6)}
    if part == 'c':
        return {'production_mbu': production, 'total_supply_mbu': supply,
                'ending_stocks_mbu': carryout,
                'production_change_mbu': production - baseline['Production'],
                'ending_stocks_change_mbu': carryout - baseline['Ending Stocks']}
    if part == 'k':
        return {'production_mbu': production, 'total_supply_mbu': supply,
                'ending_stocks_mbu': carryout,
                'stocks_to_use_pct': round(carryout / rows['Use, Total'] * 100, 6)}
    if part == 'n1':
        purchase = 100
        return {'purchase_share_of_crop_pct': round(purchase / production * 100, 6),
                'purchase_share_of_exports_pct': round(purchase / rows['Exports'] * 100, 6),
                'exports_share_of_crop_pct': round(rows['Exports'] / production * 100, 6),
                'crop_after_exports_mbu': production - rows['Exports']}
    raise ValueError(part)


def agr_rev_01_result(part):
    vintage = {'p1': ('1225', 'December'), 'p2': ('1225', 'December'),
               'k': ('1225', 'December'), 'c': ('0126', 'January'),
               'n1': ('0226', 'February')}
    code, month = vintage[part]
    rows = agr_rev_01_corn(code, month)
    baseline = (agr_rev_01_corn('1225', 'November') if part == 'p1' else
                agr_rev_01_corn('1225', 'December') if part == 'c' else None)
    answer = agr_rev_01_answer(part, rows, rows['Production'], baseline)
    if part in ('p2', 'c', 'k'):
        assert answer['total_supply_mbu'] == rows['Supply, Total']
        assert answer['ending_stocks_mbu'] == rows['Ending Stocks']
    other = (agr_rev_01_corn('0126', 'January') if part in ('p1', 'p2', 'k')
             else baseline if part == 'c' else agr_rev_01_corn('1225', 'December'))
    naive = agr_rev_01_answer(part, rows, other['Production'], baseline)
    context = (f'{month} WASDE, U.S. corn 2025/26; substitute only '
               + ('January' if part in ('p1', 'p2', 'k') else 'December')
               + ' production, retaining all other requested-vintage inputs.')
    fingerprints = {field: {'correct': value, 'naive': naive[field],
                            'tol': 0.000001 if field.endswith('_pct') else 0.001,
                            'context': context}
                    for field, value in answer.items() if value != naive[field]}
    return {'answer': answer, 'fingerprints': fingerprints}


def agr_rev_01_n2_result():
    """Runtime January balance answer for the R3 q-pilot N2 task."""
    rows = agr_rev_01_corn('0126', 'January')
    production = rows['Production']
    answer = {
        'production_mbu': production,
        'total_supply_mbu': rows['Beginning Stocks'] + production + rows['Imports'],
        'ending_stocks_mbu': rows['Beginning Stocks'] + production + rows['Imports'] - rows['Use, Total'],
    }
    old_rows = agr_rev_01_corn('0126', 'January')
    old_production = agr_rev_01_corn('1225', 'December')['Production']
    naive = {
        'production_mbu': old_production,
        'total_supply_mbu': old_rows['Beginning Stocks'] + old_production + old_rows['Imports'],
        'ending_stocks_mbu': old_rows['Beginning Stocks'] + old_production + old_rows['Imports'] - old_rows['Use, Total'],
    }
    context = 'January WASDE, U.S. corn 2025/26; substitute December production, retaining all other January balance inputs.'
    return {
        'answer': answer,
        'fingerprints': {
            field: {
                'correct': value,
                'naive': naive[field],
                'tol': 0.001,
                'context': context,
            }
            for field, value in answer.items()
            if value != naive[field]
        },
    }


def agr_rev_01_pilot2_candidates():
    """Read coexisting corn estimates and reconcile the published revision notice."""
    import re

    book = xlrd.open_workbook(src(
        'datasets/outlook/raw/wasde_monthly/wasde0126.xls',
        'us_agriculture_commodities'))
    sheet = book.sheet_by_name('Page 12')
    month = str(sheet.cell_value(0, 0)).split()[0]
    start, = [r for r in range(sheet.nrows)
              if str(sheet.cell_value(r, 0)).strip() == 'CORN']
    columns = [c for c in range(sheet.ncols)
               if str(sheet.cell_value(start, c)).startswith('2025/26')]
    current, = [c for c in columns if sheet.cell_value(start + 1, c) == month]
    previous, = [c for c in columns if c != current]
    assert any(sheet.cell_value(r, c) == 'Million Bushels'
               for r in range(start, sheet.nrows) for c in columns)

    def balance(col):
        return {str(sheet.cell_value(r, 0)).strip(): float(sheet.cell_value(r, col))
                for r in range(start + 2, sheet.nrows)
                if sheet.cell_type(r, col) == xlrd.XL_CELL_NUMBER
                and str(sheet.cell_value(r, 0)).strip()}

    old, new = balance(previous), balance(current)
    notice = book.sheet_by_name('WASDE Text')
    paragraphs = {str(notice.cell_value(r, 0)) for r in range(notice.nrows)
                  if str(notice.cell_value(r, 0)).startswith('COARSE GRAINS:')}
    paragraph, = paragraphs
    revision = re.search(r'Corn production is estimated at .*?, (up|down) ([\d,]+) million', paragraph)
    if revision is None:
        raise ValueError('Corn revision notice is missing its direction or amount')
    change = float(revision[2].replace(',', '')) * (1 if revision[1] == 'up' else -1)
    assert old['Production'] + change == new['Production']
    return old, new


def agr_rev_01_pilot2_answer(part, rows, production, baseline):
    supply = rows['Beginning Stocks'] + production + rows['Imports']
    ending = supply - rows['Use, Total']
    if part == 'c':
        return {'production_mbu': production, 'total_supply_mbu': supply,
                'ending_stocks_mbu': ending,
                'production_change_mbu': production - baseline['Production'],
                'ending_stocks_change_mbu': ending - baseline['Ending Stocks']}
    if part == 'n1':
        purchase = 100
        return {'purchase_share_of_crop_pct': round(purchase / production * 100, 6),
                'purchase_share_of_exports_pct': round(purchase / rows['Exports'] * 100, 6),
                'exports_share_of_crop_pct': round(rows['Exports'] / production * 100, 6),
                'crop_after_exports_mbu': production - rows['Exports']}
    if part in ('n2', 'k'):
        return {'production_mbu': production, 'total_supply_mbu': supply,
                'ending_stocks_mbu': ending,
                'stocks_to_use_pct': round(ending / rows['Use, Total'] * 100, 6)}
    raise ValueError(part)


def agr_rev_01_pilot2_result(part):
    old, new = agr_rev_01_pilot2_candidates()
    rows = old if part == 'k' else new
    old_answer = agr_rev_01_pilot2_answer(part, rows, old['Production'], old)
    new_answer = agr_rev_01_pilot2_answer(part, rows, new['Production'], old)
    answer, naive = ((old_answer, new_answer) if part == 'k'
                     else (new_answer, old_answer))
    if part != 'n1':
        assert answer['total_supply_mbu'] == rows['Supply, Total']
        assert answer['ending_stocks_mbu'] == rows['Ending Stocks']
    return {'answer': answer,
            'fingerprints': {field: {'correct': value, 'naive': naive[field],
                                     'tol': 0.000001 if field.endswith('_pct') else 0.001}
                             for field, value in answer.items() if value != naive[field]}}
