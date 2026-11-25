"""Inspect raw generation measures before casting, with row and cell reconciliation."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB=f'{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb'
MEASURES=['net_generation_mwh','elec_fuel_consumption_mmbtu','fuel_consumed_units',
          'fuel_mmbtu_per_unit','total_fuel_consumption_mmbtu','fuel_consumed_for_electricity_units']

def compute():
    with duckdb.connect(DB,read_only=True) as c:
        c.execute('SET threads=1')
        cells=','.join(MEASURES)
        tokens=c.execute(f'''WITH cells AS (SELECT unnest([{cells}]) AS v FROM fact_eia923_generation)
            SELECT v,count(*) FROM cells WHERE v IS NOT NULL AND try_cast(v AS DOUBLE) IS NULL
            GROUP BY v ORDER BY count(*) DESC,v''').fetchall()
        assert len(tokens)==1
        token,occ=tokens[0]
        pred=' OR '.join(f'{col}=?' for col in MEASURES)
        total=c.execute('SELECT count(*) FROM fact_eia923_generation').fetchone()[0]
        rows=c.execute(f'SELECT count(*) FROM fact_eia923_generation WHERE {pred}',[token]*len(MEASURES)).fetchone()[0]
        per_field={col:c.execute(f'SELECT count(*) FROM fact_eia923_generation WHERE {col}=?',[token]).fetchone()[0] for col in MEASURES}
        assert sum(per_field.values())==occ
        cast_first=c.execute(f'''WITH cells AS (SELECT unnest([{cells}]) AS v FROM fact_eia923_generation)
            SELECT count(*) FROM cells WHERE cast(try_cast(v AS DOUBLE) AS VARCHAR)=?''',[token]).fetchone()[0]
        answer={'generation_row_count':total,'exception_rows':rows,
                'exception_share_percent':round(100*rows/total,4),'exception_occurrences':occ,'exception_token':token}
        fp={
            'cast_first':{'field':'exception_occurrences','correct':occ,'naive':cast_first,'tol':0,'context':'Casting removes nonnumeric markers before counting'},
            'cells_as_rows':{'field':'exception_rows','correct':rows,'naive':occ,'tol':0,'context':'Count marked cells instead of affected source rows'},
            'complete_case_denominator':{'field':'exception_share_percent','correct':answer['exception_share_percent'],'naive':round(100*rows/(total-rows),4),'tol':0.0001,'context':'Use only unmarked rows as prevalence denominator'},
        }
        return {'task_id':'us_power_sector.g11r_01','answer':answer,'fingerprints':fp,
                'cross_check':'UNNEST cell count agrees with independent per-measure predicates',
                'data_checks':{'per_measure_occurrences':per_field}}

if __name__=='__main__':
    print(json.dumps(compute(),sort_keys=True,separators=(',',':')))
