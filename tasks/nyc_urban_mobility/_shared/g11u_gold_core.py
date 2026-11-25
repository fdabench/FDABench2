import duckdb, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
from sources import src

def compute(role):
 c=duckdb.connect(src('duckdb/nyc_urban_mobility.duckdb','nyc_urban_mobility'),read_only=True)
 if role=='c':
  p='datasets/trip_event/raw/yellow/yellow_tripdata_2025-01.parquet'; rel=src(p,'nyc_urban_mobility')
  r=c.execute(f"select count(*),count(cbd_congestion_fee),sum(cbd_congestion_fee) from read_parquet('{rel}') where VendorID=2").fetchone(); a={'availability':'populated','trip_rows':int(r[0]),'observed_fee_rows':int(r[1]),'fee_sum_usd':round(float(r[2]),2)}; f={'observed_fee_rows':{'correct':int(r[1]),'naive':0,'tol':0,'context':'coverage'},'fee_sum_usd':{'correct':round(float(r[2]),2),'naive':None,'tol':1e-6,'context':'USD'}}
 elif role=='k':
  p='datasets/trip_event/raw/yellow/yellow_tripdata_2024-12.parquet'; rel=src(p,'nyc_urban_mobility'); r=c.execute(f"select count(*) from read_parquet('{rel}') where VendorID=1").fetchone(); a={'availability':'structurally_unavailable','trip_rows':int(r[0]),'observed_fee_rows':0,'fee_sum_usd':None}; f={'availability':{'correct':'structurally_unavailable','naive':'populated','tol':0,'context':'schema'},'fee_sum_usd':{'correct':None,'naive':0.0,'tol':1e-9,'context':'USD'}}
 else:
  p='datasets/trip_event/raw/yellow/yellow_tripdata_2024-06.parquet'; rel=src(p,'nyc_urban_mobility'); r=c.execute(f"select count(*) from read_parquet('{rel}') where VendorID=2").fetchone(); a={'availability':'structurally_unavailable','trip_rows':int(r[0]),'observed_fee_rows':0,'fee_sum_usd':None}; f={'availability':{'correct':'structurally_unavailable','naive':'populated','tol':0,'context':'schema'},'observed_fee_rows':{'correct':0,'naive':int(r[0]),'tol':0,'context':'coverage'}}
 return a,f


def _q_dictionary_mapping():
    """Resolve the launch review's provider and fee measure from the publisher."""
    import re
    import subprocess
    dictionary = src('documents/regulation/tlc_data_dictionaries/data_dictionary_trip_records_yellow.pdf',
                     'nyc_urban_mobility')
    text = subprocess.check_output(['pdftotext', '-layout', dictionary, '-'], text=True)
    vendor = re.search(r'(\d+)\s*=\s*Curb Mobility, LLC', text)
    fee = re.search(r'^\s*(\w+)\s+Per-trip charge for MTA.s Congestion Relief Zone', text, re.MULTILINE)
    if vendor is None or fee is None:
        raise ValueError('The requested provider or charge is absent from the yellow dictionary')
    return int(vendor.group(1)), fee.group(1)


def _q_columns(connection, path):
    return {row[0] for row in connection.execute(
        'DESCRIBE SELECT * FROM read_parquet(?)', [path]).fetchall()}


def solve_q(suffix):
    """Compute the request and a schema-policy counterfactual on the same rows."""
    partitions = {'c': ('2025-01', None), 'n1': ('2025-01', 1),
                  'n2': ('2025-03', 2), 'k': ('2024-12', 1)}
    month, vendor = partitions[suffix]
    if suffix == 'c':
        vendor, fee_column = _q_dictionary_mapping()
    else:
        fee_column = 'cbd_congestion_fee'
    path = src(f'datasets/trip_event/raw/yellow/yellow_tripdata_{month}.parquet',
               'nyc_urban_mobility')
    other_month = '2025-01' if suffix == 'k' else '2024-12'
    other_path = src(f'datasets/trip_event/raw/yellow/yellow_tripdata_{other_month}.parquet',
                     'nyc_urban_mobility')
    with duckdb.connect() as con:
        columns = _q_columns(con, path)
        other_columns = _q_columns(con, other_path)
        present = fee_column in columns
        other_present = fee_column in other_columns
        quoted_fee = '"' + fee_column.replace('"', '""') + '"'
        fee_expr = quoted_fee if present else 'CAST(NULL AS DECIMAL(18, 2))'
        if other_present:
            other_expr = fee_expr if present else 'CAST(0 AS DECIMAL(18, 2))'
        else:
            other_expr = 'CAST(NULL AS DECIMAL(18, 2))'
        con.execute(
            f'CREATE TEMP TABLE scoped AS SELECT CAST({fee_expr} AS DECIMAL(18, 2)) AS fee, '
            f'CAST({other_expr} AS DECIMAL(18, 2)) AS other_fee '
            'FROM read_parquet(?) WHERE VendorID = ?', [path, vendor])
        projection = 'count(*), count({fee}), sum({fee})'
        if suffix in ('n1', 'n2'):
            projection += ', avg({fee})'
        observed = con.execute('SELECT ' + projection.format(fee='fee') + ' FROM scoped').fetchone()
        counterfactual = con.execute('SELECT ' + projection.format(fee='other_fee') + ' FROM scoped').fetchone()

    def response(values, supported):
        result = {'trip_rows': values[0], 'observed_fee_rows': values[1],
                  'fee_sum_usd': float(values[2]) if values[2] is not None else None}
        if suffix in ('c', 'k'):
            result['availability'] = ('Fee observations available' if supported
                                      else 'Fee observations unavailable')
        else:
            result['fee_mean_usd'] = round(float(values[3]), 6) if values[3] is not None else None
        return result

    answer = response(observed, present)
    other_answer = response(counterfactual, other_present)
    context = ('New-period populated schema imposed on the requested historical rows, '
               'with missing fees filled as zero' if suffix == 'k' else
               'Old-period unavailable schema imposed on the requested new-period rows')
    fingerprints = {
        field: {'correct': value, 'naive': other_answer[field],
                'tol': 0.01 if field == 'fee_sum_usd' else 1e-6 if field == 'fee_mean_usd' else 0,
                'context': context}
        for field, value in answer.items() if value != other_answer[field]
    }
    return {'answer': answer, 'fingerprints': fingerprints}


def emit_q(suffix):
    import json
    print(json.dumps(solve_q(suffix), sort_keys=True, separators=(',', ':')))


def _s_time_pay_schedules():
    import datetime
    import re
    import subprocess
    from decimal import Decimal

    schedules = []
    for notice in ('23_02', '24_02'):
        path = src(f'documents/regulation/tlc_industry_notices/industry_notice_{notice}_english.pdf',
                   'nyc_urban_mobility')
        text = subprocess.check_output(['pdftotext', '-layout', path, '-'], text=True)
        effective = re.search(r'Beginning\s+([A-Z][a-z]+ \d+, \d{4})', text)
        rate = re.search(r'Non-WAV per minute:\s*\$([\d.]+)', text)
        if effective is None or rate is None:
            raise ValueError('Missing effective date or time rate in the TLC pay notice')
        schedules.append((datetime.datetime.strptime(effective[1], '%B %d, %Y').date(),
                          Decimal(rate[1])))
    return sorted(schedules)


def solve_s(suffix):
    """Price the same passenger time under each documented payroll schedule."""
    import datetime
    import re
    import subprocess
    from decimal import Decimal, ROUND_HALF_UP

    requests = {'c': ('2024-03-15', 'Uber'), 'n1': ('2024-04-15', 'Lyft'),
                'n2': ('2024-05-15', 'Uber'), 'k': ('2024-02-15', 'Uber')}
    request_date, provider = requests[suffix]
    as_of = datetime.date.fromisoformat(request_date)
    end = as_of.replace(day=1)
    start = (end - datetime.timedelta(days=1)).replace(day=1)
    schedules = _s_time_pay_schedules()
    eligible = [item for item in schedules if item[0] <= as_of]
    active = max(eligible)
    other = next(item for item in schedules if item != active)
    dictionary = src('documents/regulation/tlc_data_dictionaries/data_dictionary_trip_records_hvfhs.pdf',
                     'nyc_urban_mobility')
    text = subprocess.check_output(['pdftotext', '-layout', dictionary, '-'], text=True)
    operator = re.search(r'(HV\d+):\s*' + re.escape(provider) + r'\b', text)
    if operator is None or not re.search(r'trip_time\s+Total time in seconds', text):
        raise ValueError('The publisher dictionary does not support the operator or duration mapping')
    trips = src(f'datasets/trip_event/raw/fhvhv/fhvhv_tripdata_{start:%Y-%m}.parquet',
                'nyc_urban_mobility')
    zones = src('datasets/geography_zone/raw/zones/taxi_zone_lookup.csv', 'nyc_urban_mobility')
    with duckdb.connect() as connection:
        totals = connection.execute('''
            WITH city AS (
                SELECT LocationID FROM read_csv_auto(?)
                WHERE Borough IN ('Bronx', 'Brooklyn', 'Manhattan', 'Queens', 'Staten Island')
            )
            SELECT count(*), sum(trip_time)
            FROM read_parquet(?)
            WHERE hvfhs_license_num = ? AND pickup_datetime >= ? AND pickup_datetime < ?
              AND PULocationID IN (SELECT LocationID FROM city)
              AND DOLocationID IN (SELECT LocationID FROM city)
              AND shared_match_flag = 'N' AND wav_match_flag = 'N'
        ''', [zones, trips, operator[1], start, end]).fetchone()
    count, seconds = totals
    if not count or seconds is None:
        raise ValueError('The requested payroll workload is empty')
    minutes = Decimal(seconds) / Decimal(60)

    def rounded(value):
        return float(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    def response(rate):
        allowance = minutes * rate
        return {'trip_count': count, 'passenger_minutes': rounded(minutes),
                'time_allowance_usd': rounded(allowance),
                'mean_time_allowance_usd': rounded(allowance / count)}

    answer = response(active[1])
    other_answer = response(other[1])
    fingerprints = {
        field: {'correct': value, 'naive': other_answer[field], 'tol': 0.01,
                'context': 'The other documented pay schedule applied to the same passenger time'}
        for field, value in answer.items() if value != other_answer[field]
    }
    return {'answer': answer, 'fingerprints': fingerprints}


def emit_s(suffix):
    import json
    print(json.dumps(solve_s(suffix), sort_keys=True, separators=(',', ':')))

def emit_u(suffix):
    import json
    result = solve_s('k' if suffix == 'p1' else 'k')
    if suffix == 'p2':
        result = _solve_u_lyft()
    print(json.dumps(result, sort_keys=True, separators=(',', ':')))

def _solve_u_lyft():
    import duckdb
    from decimal import Decimal, ROUND_HALF_UP
    trips=src('datasets/trip_event/raw/fhvhv/fhvhv_tripdata_2024-01.parquet','nyc_urban_mobility'); zones=src('datasets/geography_zone/raw/zones/taxi_zone_lookup.csv','nyc_urban_mobility')
    with duckdb.connect() as c:
        n,s=c.execute("""WITH city AS (SELECT LocationID FROM read_csv_auto(?) WHERE Borough IN ('Bronx','Brooklyn','Manhattan','Queens','Staten Island')) SELECT count(*),sum(trip_time) FROM read_parquet(?) WHERE hvfhs_license_num='HV0005' AND pickup_datetime>=TIMESTAMP '2024-01-01' AND pickup_datetime<TIMESTAMP '2024-02-01' AND PULocationID IN (SELECT LocationID FROM city) AND DOLocationID IN (SELECT LocationID FROM city) AND shared_match_flag='N' AND wav_match_flag='N'""",[zones,trips]).fetchone()
    m=Decimal(str(s))/Decimal(60); q=lambda x: float(x.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)); a={'trip_count':n,'passenger_minutes':q(m),'time_allowance_usd':q(m*Decimal('0.564')),'mean_time_allowance_usd':q(m*Decimal('0.564')/Decimal(n))}; o={'time_allowance_usd':q(m*Decimal('0.583')),'mean_time_allowance_usd':q(m*Decimal('0.583')/Decimal(n))}; return {'answer':a,'fingerprints':{k:{'correct':a[k],'naive':o[k],'tol':0.01,'context':'superseding schedule applied to the same passenger time'} for k in o}}

def emit_u(suffix):
    import json
    if suffix == 'p1':
        result = solve_s('k')
    else:
        result = _solve_u_lyft()
    print(json.dumps(result, sort_keys=True, separators=(',', ':')))

def _solve_u_lyft():
    import duckdb
    from decimal import Decimal, ROUND_HALF_UP
    trips=src('datasets/trip_event/raw/fhvhv/fhvhv_tripdata_2024-01.parquet','nyc_urban_mobility'); zones=src('datasets/geography_zone/raw/zones/taxi_zone_lookup.csv','nyc_urban_mobility')
    with duckdb.connect() as c:
        n,s=c.execute("""WITH city AS (SELECT LocationID FROM read_csv_auto(?) WHERE Borough IN ('Bronx','Brooklyn','Manhattan','Queens','Staten Island')) SELECT count(*),sum(trip_time) FROM read_parquet(?) WHERE hvfhs_license_num='HV0005' AND pickup_datetime>=TIMESTAMP '2024-01-01' AND pickup_datetime<TIMESTAMP '2024-02-01' AND PULocationID IN (SELECT LocationID FROM city) AND DOLocationID IN (SELECT LocationID FROM city) AND shared_match_flag='N' AND wav_match_flag='N'""",[zones,trips]).fetchone()
    m=Decimal(str(s))/Decimal(60); q=lambda x: float(x.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)); a={'trip_count':n,'passenger_minutes':q(m),'time_allowance_usd':q(m*Decimal('0.564')),'mean_time_allowance_usd':q(m*Decimal('0.564')/Decimal(n))}; o={'time_allowance_usd':q(m*Decimal('0.583')),'mean_time_allowance_usd':q(m*Decimal('0.583')/Decimal(n))}; return {'answer':a,'fingerprints':{k:{'correct':a[k],'naive':o[k],'tol':0.01,'context':'superseding schedule applied to the same passenger time'} for k in o}}
