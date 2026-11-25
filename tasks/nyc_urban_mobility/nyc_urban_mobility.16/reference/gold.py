"""2025 CBD/NYS fee release population by pickup borough and historical schema audit."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_rebuild_support import connection, document, source, money, fingerprint, emit
doc=document("tlc_data_dictionaries/data_dictionary_trip_records_yellow.pdf")
assert "Per-trip charge for MTA" in doc
assert "Total amount collected in trip for NYS congestion surcharge" in doc
con=connection(); paths=sorted(Path(source("datasets/trip_event/raw/yellow")).glob("yellow_tripdata_2025-*.parquet"))
rows=con.execute("""SELECT coalesce(z.borough,'unmatched') borough, count(*) trip_rows, count(t.cbd_congestion_fee) observed_fee_rows,
round(sum(cast(t.cbd_congestion_fee AS DECIMAL(18,4))),2) signed_cbd_usd,
round(sum(cast(t.congestion_surcharge AS DECIMAL(18,4))),2) nys_surcharge_usd,
round(sum(CASE WHEN t.cbd_congestion_fee<0 THEN cast(t.cbd_congestion_fee AS DECIMAL(18,4)) ELSE 0 END),2) negative_adjustments_usd
FROM read_parquet(?) t LEFT JOIN dim_taxi_zone z ON try_cast(t.PULocationID AS BIGINT)=z.locationid
GROUP BY 1 ORDER BY 1""",[[str(p) for p in paths]]).fetchall()
breakdown=[dict(borough=str(b),trip_rows=int(n),observed_fee_rows=int(o),signed_cbd_usd=money(s),nys_surcharge_usd=money(ns),negative_adjustments_usd=money(neg)) for b,n,o,s,ns,neg in rows]
annual=money(sum(x['signed_cbd_usd'] for x in breakdown)); nys=money(sum(x['nys_surcharge_usd'] for x in breakdown)); observed=sum(x['observed_fee_rows'] for x in breakdown); neg=money(sum(x['negative_adjustments_usd'] for x in breakdown))
overlap=int(con.execute("SELECT count(*) FROM read_parquet(?) WHERE cbd_congestion_fee<>0 AND congestion_surcharge<>0",[[str(p) for p in paths]]).fetchone()[0])
history=sorted(Path(source("datasets/trip_event/raw/yellow")).glob("yellow_tripdata_202[34]-*.parquet")); missing_rows=0
for path in history:
 cols={r[0].lower() for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)",[str(path)]).fetchall()}
 if "cbd_congestion_fee" not in cols: missing_rows+=int(con.execute("SELECT count(*) FROM read_parquet(?)",[str(path)]).fetchone()[0])
share_sum=round(sum(float(x['signed_cbd_usd'])/float(annual) for x in breakdown),6)
answer=dict(borough_breakdown=breakdown,annual_signed_usd=annual,annual_nys_surcharge_usd=nys,annual_observed_fee_rows=observed,cbd_nys_overlap_rows=overlap,unobserved_historical_rows=missing_rows,negative_adjustment_share_pct=round(abs(float(neg))/abs(float(annual))*100,6),borough_share_sum=share_sum)
fps={k:fingerprint(v,context='USD' if k.endswith('usd') else 'percent' if k.endswith('pct') else 'rows' if k.endswith('rows') else 'ratio') for k,v in answer.items() if not isinstance(v,list)}
fps['borough_share_sum']=fingerprint(share_sum,0.0,1e-9,'ratio'); fps['unsigned_negative_total']=fingerprint(neg,money(-neg),.01,'USD'); fps['historical_rows_as_observed']=fingerprint(missing_rows,0,0,'rows'); fps['borough_count']=fingerprint(len(breakdown),1,0,'groups'); fps['merged_charge_total']=fingerprint(annual+nys,annual,.01,'USD')
emit('nyc_urban_mobility.16',answer,fps,'agree:borough CBD/NYS aggregation reconciles signed ledger; historical physical absence measured')
