"""Runtime-only parameterized gold core for the NYC A3-full synthesis tasks."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import glob
import os
from pathlib import Path

import duckdb

SCENARIO = f"{_DATA_ROOT}/nyc_urban_mobility"
DB = os.path.join(SCENARIO, "output/duckdb/nyc_urban_mobility.duckdb")
YELLOW = "output/datasets/trip_event/raw/yellow/*.parquet"
GREEN = "output/datasets/trip_event/raw/green/*.parquet"
FHVHS = "output/datasets/trip_event/raw/fhvhv/*.parquet"
MTA = "output/datasets/transit_baseline/raw/mta_subway/*.csv"


def _weather_source(period):
    cols = "{" + ",".join(f"'c{i}':'VARCHAR'" for i in range(125)) + "}"
    return (f"read_csv('output/datasets/weather/raw/lcd/*/{period}.csv', "
            f"columns={cols}, header=true, delim=',', quote='\"', strict_mode=false)")


def _rel(path):
    return "read_parquet(" + repr(path) + ")"


def _partition(kind, period):
    folder = {"yellow": "yellow", "green": "green", "fhv": "fhv", "fhvhv": "fhvhv", "mta": "../transit_baseline/raw/mta_subway"}[kind]
    stem = {"yellow": "yellow_tripdata", "green": "green_tripdata", "fhv": "fhv_tripdata", "fhvhv": "fhvhv_tripdata", "mta": ""}[kind]
    if kind == "mta":
        return f"output/datasets/transit_baseline/raw/mta_subway/{period}.csv"
    return f"output/datasets/trip_event/raw/{folder}/{stem}_{period}.parquet"


def _month(period):
    return str(period)


def _bridge(con):
    return con.execute(
        """WITH b AS (
             SELECT try_cast(locationid AS BIGINT) zone_id,
                    station_id, try_cast(distance_mi AS DOUBLE) distance_mi
             FROM bridge_zone_station
           )
           SELECT z.locationid zone_id, b.station_id, b.distance_mi,
                  CASE WHEN b.zone_id IS NULL THEN 'unmatched' ELSE 'matched' END match_status
           FROM dim_taxi_zone z LEFT JOIN b ON z.locationid=b.zone_id
           ORDER BY z.locationid"""
    ).fetchall()


def _compute_r3(con, period, contract):
    """Runtime contracts for backfill3 NYC events (R1-10..R1-13)."""
    def zone_join(kind, month):
        rel = _rel(_partition(kind, month)); col = "PUlocationID" if kind == "fhv" else "PULocationID"
        return rel, col
    if contract.startswith("r3_10_"):
        def cm(month):
            out=[]
            for label,kind in (("FHV","fhv"),("HVFHS","fhvhv")):
                rel,col=zone_join(kind,month)
                q=f"SELECT count(*),count(*) FILTER(WHERE z.locationid IS NULL),count(*) FILTER(WHERE z.borough='Manhattan') FROM {rel} t LEFT JOIN dim_taxi_zone z ON try_cast(t.{col} AS BIGINT)=z.locationid"
                n,u,m=con.execute(q).fetchone(); out.append({'class_label':label,'trip_rows':int(n),'pickup_zone_unmatched_rows':int(u),'Manhattan_pickups':int(m)})
            return out
        if contract.endswith("exposure"):
            rows=[]
            for mo in [f"2025-{i:02d}" for i in range(1,13)]:
                g=cm(mo); rows.append({'month':mo,'classes':g,'all_class_rows':sum(x['trip_rows'] for x in g),'all_class_unmatched_pickups':sum(x['pickup_zone_unmatched_rows'] for x in g),'all_class_Manhattan_pickups':sum(x['Manhattan_pickups'] for x in g)})
            a={'months':rows,'class_labels':['FHV','HVFHS'],'denominator_rule':'all_classes_per_trip'}; f={'all_class_rows':{'correct':sum(x['all_class_rows'] for x in rows),'naive':sum(x['classes'][0]['trip_rows'] for x in rows),'tol':0,'context':'FHV plus HVFHS rows'},'class_count':{'correct':2,'naive':1,'tol':0,'context':'published classes'}}
        elif contract.endswith("near"):
            g=cm(str(period)); total=sum(x['trip_rows'] for x in g); a={'period':str(period),'classes':g,'all_class_rows':total,'class_share':[{'class_label':x['class_label'],'share':round(x['trip_rows']/total,6) if total else 0.0} for x in g],'denominator_rule':'combined_fhv_hvfhs_rows'}; f={'all_class_rows':{'correct':total,'naive':g[0]['trip_rows'],'tol':0,'context':'combined denominator'},'class_count':{'correct':2,'naive':1,'tol':0,'context':'classes'}}
        else:
            rows=[]
            for label,kind in (("FHV","fhv"),("HVFHS","fhvhs")):
                rel,col=zone_join(kind if kind!='fhvhs' else 'fhvhv',str(period)); q=f"SELECT coalesce(z.borough,'unknown'),count(*),count(*) FILTER(WHERE z.borough='Manhattan'),count(*) FILTER(WHERE z.locationid IS NULL) FROM {rel} t LEFT JOIN dim_taxi_zone z ON try_cast(t.{col} AS BIGINT)=z.locationid GROUP BY 1 ORDER BY 1"
                rows += [{'class_label':label,'pickup_borough':str(b),'trip_rows':int(n),'Manhattan_pickups':int(m),'unknown_borough_rows':int(u)} for b,n,m,u in con.execute(q).fetchall()]
            total=sum(x['trip_rows'] for x in rows); a={'period':str(period),'by_class_borough':[dict(x,share=round(x['trip_rows']/total,6) if total else 0.0) for x in rows],'all_class_rows':total,'denominator_rule':'all_fhv_classes_unknown_included'}; f={'all_class_rows':{'correct':total,'naive':sum(x['trip_rows'] for x in rows if x['class_label']=='FHV'),'tol':0,'context':'combined denominator'},'unknown_borough_rows':{'correct':sum(x['unknown_borough_rows'] for x in rows),'naive':0,'tol':0,'context':'left join coverage'}}
        return a,f
    if contract.startswith("r3_11_"):
        def groups(month, borough=False):
            rel=_rel(_partition('yellow',month))
            if borough: q=f"SELECT coalesce(z.zone,'unmatched'),coalesce(z.borough,'unknown'),count(*) FILTER(WHERE t.Airport_fee>0),coalesce(sum(t.Airport_fee) FILTER(WHERE t.Airport_fee>0),0),count(*) FILTER(WHERE z.locationid IS NULL) FROM {rel} t LEFT JOIN dim_taxi_zone z ON try_cast(t.PULocationID AS BIGINT)=z.locationid GROUP BY 1,2 ORDER BY 1,2"; return [{'airport_zone':str(z),'borough':str(b),'positive_fee_rows':int(n),'fee_sum':round(float(s),2),'unmatched_pickup_rows':int(u)} for z,b,n,s,u in con.execute(q).fetchall()]
            q=f"SELECT CASE WHEN z.zone='JFK Airport' THEN 'JFK Airport' WHEN z.zone='LaGuardia Airport' THEN 'LaGuardia Airport' ELSE 'other_or_unmatched' END,count(*) FILTER(WHERE t.Airport_fee>0),coalesce(sum(t.Airport_fee) FILTER(WHERE t.Airport_fee>0),0),count(*) FROM {rel} t LEFT JOIN dim_taxi_zone z ON try_cast(t.PULocationID AS BIGINT)=z.locationid GROUP BY 1 ORDER BY 1"; return [{'pickup_scope':str(s),'positive_fee_rows':int(n),'fee_sum':round(float(fs),2),'total_rows':int(t)} for s,n,fs,t in con.execute(q).fetchall()]
        if contract.endswith('exposure'):
            ms=[]
            for mo in ('2024-01','2025-03'):
                rel=_rel(_partition('yellow',mo)); ms.append({'month':mo,'groups':groups(mo),'total_rows':int(con.execute(f'SELECT count(*) FROM {rel}').fetchone()[0])})
            ins=sum(x['positive_fee_rows'] for y in ms for x in y['groups'] if x['pickup_scope'] in ('JFK Airport','LaGuardia Airport')); allp=sum(x['positive_fee_rows'] for y in ms for x in y['groups']); a={'months':ms,'scope_rule':'jfk_laguardia_positive_fee'}; f={'in_scope_fee_rows':{'correct':ins,'naive':allp,'tol':0,'context':'airport pickup scope'},'out_of_scope_fee_rows':{'correct':allp-ins,'naive':0,'tol':0,'context':'other or unmatched pickups'}}
        elif contract.endswith('near'):
            g=groups(str(period)); d={x['pickup_scope']:x for x in g}; pos=sum(x['positive_fee_rows'] for x in g); ins=sum(d.get(k,{}).get('positive_fee_rows',0) for k in ('JFK Airport','LaGuardia Airport')); ins_sum=sum(d.get(k,{}).get('fee_sum',0) for k in ('JFK Airport','LaGuardia Airport')); a={'total_rows':sum(x['total_rows'] for x in g),'positive_fee_rows':pos,'JFK_positive_fee_rows':d.get('JFK Airport',{}).get('positive_fee_rows',0),'LaGuardia_positive_fee_rows':d.get('LaGuardia Airport',{}).get('positive_fee_rows',0),'in_scope_rows':ins,'out_of_scope_rows':pos-ins,'in_scope_fee_sum':round(ins_sum,2),'out_of_scope_fee_sum':round(sum(x['fee_sum'] for x in g)-ins_sum,2),'scope_verdict':'lga_jfk_pickup_only'}; f={'in_scope_rows':{'correct':ins,'naive':pos,'tol':0,'context':'JFK and LaGuardia only'},'in_scope_fee_sum':{'correct':round(ins_sum,2),'naive':round(sum(x['fee_sum'] for x in g),2),'tol':1e-9,'context':'USD'}}
        else:
            g=groups(str(period),True); total=sum(x['positive_fee_rows'] for x in g); scoped=[x for x in g if x['airport_zone'] in ('JFK Airport','LaGuardia Airport')]; a={'by_airport_borough':g,'scoped_total':sum(x['positive_fee_rows'] for x in scoped),'scoped_fee_sum':round(sum(x['fee_sum'] for x in scoped),2),'denominator_rule':'positive_fee_jfk_laguardia'}; f={'scoped_total':{'correct':a['scoped_total'],'naive':total,'tol':0,'context':'airport scope'},'unmatched_pickup_rows':{'correct':sum(x['unmatched_pickup_rows'] for x in g),'naive':total,'tol':0,'context':'left join'}}
        return a,f
    if contract.startswith("r3_12_"):
        labels={1:'Creative Mobile Technologies',2:'Curb Mobility',6:'Myle Technologies',7:'Helix'}
        def vr(month, borough=False):
            rel=_rel(_partition('yellow',month))
            if borough: q=f"SELECT try_cast(t.VendorID AS INTEGER),coalesce(z.borough,'unknown'),count(*),count(*) FILTER(WHERE z.borough='Manhattan') FROM {rel} t LEFT JOIN dim_taxi_zone z ON try_cast(t.PULocationID AS BIGINT)=z.locationid GROUP BY 1,2 ORDER BY 1,2"; return con.execute(q).fetchall()
            q=f"SELECT try_cast(t.VendorID AS INTEGER),count(*),count(*) FILTER(WHERE z.borough='Manhattan') FROM {rel} t LEFT JOIN dim_taxi_zone z ON try_cast(t.PULocationID AS BIGINT)=z.locationid GROUP BY 1 ORDER BY 1"; return con.execute(q).fetchall()
        if contract.endswith('exposure'):
            rows=vr(str(period)); total=sum(int(n) for _,n,_ in rows); a={'providers':[{'vendor_id':int(v) if v is not None else None,'provider_name':labels.get(int(v),'unmapped') if v is not None else 'missing','trip_rows':int(n),'Manhattan_pickups':int(m),'annual_share':round(int(n)/total,6) if total else 0.0} for v,n,m in rows],'total_rows':total,'mapping_rule':'retain every observed vendor code'}; f={'total_rows':{'correct':total,'naive':sum(int(n) for v,n,m in rows if v in (1,2)),'tol':0,'context':'all VendorID values'},'provider_count':{'correct':len(rows),'naive':2,'tol':0,'context':'mapped groups'}}
        elif contract.endswith('near'):
            rows=vr(str(period)); total=sum(int(n) for _,n,_ in rows); a={'providers':[{'vendor_id':int(v) if v is not None else None,'provider_name':labels.get(int(v),'unmapped') if v is not None else 'missing','trip_rows':int(n),'Manhattan_pickups':int(m),'share_of_total':round(int(n)/total,6) if total else 0.0,'vendor_ids_seen':[int(v)] if v is not None else [],'unmapped_vendor_rows':int(n) if v not in labels else 0} for v,n,m in rows],'mapping_verdict':'four_named_vendors'}; f={'total_rows':{'correct':total,'naive':sum(int(n) for v,n,m in rows if v in (1,2)),'tol':0,'context':'all providers'},'unmapped_vendor_rows':{'correct':sum(int(n) for v,n,m in rows if v not in labels),'naive':total,'tol':0,'context':'unmapped IDs'}}
        else:
            rows=vr(str(period),True); total=sum(int(n) for _,_,n,_ in rows); a={'by_provider_borough':[{'vendor_id':int(v) if v is not None else None,'provider_name':labels.get(int(v),'unmapped') if v is not None else 'missing','borough':str(b),'trip_rows':int(n),'Manhattan_pickups':int(m),'non_manhattan_pickups':int(n-m),'provider_share':round(int(n)/total,6) if total else 0.0} for v,b,n,m in rows],'total_rows':total,'mapping_rule':'map_known_retain_other'}; f={'total_rows':{'correct':total,'naive':sum(int(n) for v,b,n,m in rows if v in (1,2)),'tol':0,'context':'all providers'},'provider_groups':{'correct':len({v for v,_,_,_ in rows}),'naive':2,'tol':0,'context':'VendorID mapping'}}
        return a,f
    if contract.startswith("r3_13_"):
        def ar(month, grouped=False):
            rel=_rel(_partition('fhv',month))
            if grouped: q=f"SELECT CASE WHEN t.dispatching_base_num IS NULL OR t.Affiliated_base_number IS NULL THEN 'missing' WHEN t.dispatching_base_num=t.Affiliated_base_number THEN 'same' ELSE 'different' END,coalesce(t.dispatching_base_num,'missing'),count(*),count(*) FILTER(WHERE d.base_number IS NOT NULL OR a.base_number IS NOT NULL),count(*) FILTER(WHERE d.base_number IS NULL AND a.base_number IS NULL) FROM {rel} t LEFT JOIN dim_tlc_base d ON t.dispatching_base_num=d.base_number LEFT JOIN dim_tlc_base a ON t.Affiliated_base_number=a.base_number GROUP BY 1,2 ORDER BY 1,2"; return con.execute(q).fetchall()
            q=f"SELECT count(*),count(*) FILTER(WHERE t.dispatching_base_num=t.Affiliated_base_number),count(*) FILTER(WHERE t.dispatching_base_num<>t.Affiliated_base_number),count(*) FILTER(WHERE t.Affiliated_base_number IS NULL),count(*) FILTER(WHERE d.base_number IS NULL),count(*) FILTER(WHERE a.base_number IS NULL) FROM {rel} t LEFT JOIN dim_tlc_base d ON t.dispatching_base_num=d.base_number LEFT JOIN dim_tlc_base a ON t.Affiliated_base_number=a.base_number"; return con.execute(q).fetchone()
        if contract.endswith('exposure'):
            total,same,diff,missing,du,au=[int(x) for x in ar(str(period))]; a={'trip_rows':total,'same_base_rows':same,'different_base_rows':diff,'missing_affiliation_rows':missing,'dispatch_base_dim_unmatched':du,'affiliated_base_dim_unmatched':au,'join_rule':'left_join_both_retain_trips'}; f={'same_base_rows':{'correct':same,'naive':0,'tol':0,'context':'valid same-base trips'},'trip_rows':{'correct':total,'naive':diff,'tol':0,'context':'trip denominator'}}
        elif contract.endswith('near'):
            total,same,diff,missing,du,au=[int(x) for x in ar(str(period))]; a={'total_rows':total,'same_base_rows':same,'different_base_rows':diff,'missing_affiliation_rows':missing,'dispatch_base_dim_unmatched':du,'affiliated_base_dim_unmatched':au,'retained_after_left_join':total,'join_verdict':'left_join_retain_all'}; f={'retained_after_left_join':{'correct':total,'naive':total-du,'tol':0,'context':'left join retention'},'same_base_rows':{'correct':same,'naive':0,'tol':0,'context':'same-base rows'}}
        else:
            rows=ar(str(period),True); rs=[{'relationship':str(r),'dispatching_base_num':str(b),'trip_rows':int(n),'dimension_match_rows':int(m),'dimension_unmatched_rows':int(u)} for r,b,n,m,u in rows]; total=sum(x['trip_rows'] for x in rs); a={'by_relationship_dispatch_base':rs,'total_rows':total,'same_base_in_denominator':True}; f={'total_rows':{'correct':total,'naive':sum(x['trip_rows'] for x in rs if x['relationship']=='different'),'tol':0,'context':'trip denominator'},'dimension_unmatched_rows':{'correct':sum(x['dimension_unmatched_rows'] for x in rs),'naive':0,'tol':0,'context':'left joins'}}
        return a,f
    raise ValueError(contract)


def _compute_r4(con, period, contract):
    """Runtime contracts for backfill4 NYC events (R1-14..R1-17)."""
    def rel(kind, mo):
        return _rel(_partition(kind, str(mo)))
    def airport(alias):
        return f"{alias}.zone IN ('JFK Airport','LaGuardia Airport','Newark Airport')"

    if contract.startswith('r4_14_'):
        months = ['2024-01','2025-03'] if contract.endswith('exposure') else [str(period)]
        def endpoint_rows(mo, operator=None):
            where = f" WHERE t.hvfhs_license_num={operator!r}" if operator else ''
            q = f"""SELECT count(*) total,
                count(*) FILTER (WHERE t.airport_fee>0) positive,
                count(*) FILTER (WHERE {airport('p')}) pickup,
                count(*) FILTER (WHERE {airport('d')}) dropoff,
                count(*) FILTER (WHERE t.airport_fee>0 AND {airport('p')} AND NOT {airport('d')}) pickup_only,
                count(*) FILTER (WHERE t.airport_fee>0 AND {airport('d')} AND NOT {airport('p')}) dropoff_only,
                count(*) FILTER (WHERE t.airport_fee>0 AND {airport('p')} AND {airport('d')}) both_n,
                count(*) FILTER (WHERE t.airport_fee>0 AND ({airport('p')} OR {airport('d')})) scoped,
                coalesce(sum(t.airport_fee) FILTER (WHERE t.airport_fee>0 AND ({airport('p')} OR {airport('d')})),0) fee_sum
              FROM {rel('fhvhv',mo)} t
              LEFT JOIN dim_taxi_zone p ON try_cast(t.PULocationID AS BIGINT)=p.locationid
              LEFT JOIN dim_taxi_zone d ON try_cast(t.DOLocationID AS BIGINT)=d.locationid{where}"""
            return con.execute(q).fetchone()
        if contract.endswith('exposure'):
            rows=[]
            for mo in months:
                vals=endpoint_rows(mo); rows.append({'period':mo,'total_rows':int(vals[0]),'positive_fee_rows':int(vals[1]),'pickup_airport_rows':int(vals[2]),'dropoff_airport_rows':int(vals[3]),'pickup_only_rows':int(vals[4]),'dropoff_only_rows':int(vals[5]),'both_rows':int(vals[6]),'scoped_rows':int(vals[7]),'scoped_fee_sum':round(float(vals[8]),2)})
            a={'months':rows,'scope_rule':'positive_fee_named_airport'}; fps={'scoped_rows':{'correct':sum(x['scoped_rows'] for x in rows),'naive':sum(x['positive_fee_rows'] for x in rows),'tol':0,'context':'OR airport scope'},'scoped_fee_sum':{'correct':round(sum(x['scoped_fee_sum'] for x in rows),2),'naive':round(sum(x['positive_fee_rows'] for x in rows)*2.5,2),'tol':1e-6,'context':'USD'}}; return a,fps
        vals=endpoint_rows(str(period), 'HV0003' if contract.endswith('near') else None)
        if contract.endswith('near'):
            a={'period':str(period),'operator':'HV0003','total_rows':int(vals[0]),'positive_fee_rows':int(vals[1]),'pickup_airport_rows':int(vals[2]),'dropoff_airport_rows':int(vals[3]),'pickup_only_rows':int(vals[4]),'dropoff_only_rows':int(vals[5]),'both_rows':int(vals[6]),'scoped_rows':int(vals[7]),'scoped_fee_sum':round(float(vals[8]),2),'out_of_scope_rows':int(vals[1]-vals[7]),'scope_verdict':'pickup_or_dropoff'}; fps={'scoped_rows':{'correct':int(vals[7]),'naive':int(vals[1]),'tol':0,'context':'OR scope'},'scope_verdict':{'correct':'pickup_or_dropoff','naive':'pickup_only','tol':0,'context':'direction'}}; return a,fps
        q=f"""SELECT coalesce(o.operator_name,'unmatched_operator') operator_name,
          CASE WHEN {airport('p')} AND {airport('d')} THEN 'both' WHEN {airport('p')} THEN 'pickup_only' WHEN {airport('d')} THEN 'dropoff_only' ELSE 'neither' END endpoint_class,
          count(*) trip_rows,count(*) FILTER (WHERE t.airport_fee>0) positive_fee_rows,coalesce(sum(t.airport_fee),0) fee_sum,count(*) FILTER (WHERE p.borough='Manhattan') Manhattan_pickups,
          count(*) FILTER (WHERE p.locationid IS NULL OR d.locationid IS NULL) unmatched_endpoint_rows
          FROM {rel('fhvhv',str(period))} t LEFT JOIN dim_hvfhs_operator o ON t.hvfhs_license_num=o.hvfhs_license_num LEFT JOIN dim_taxi_zone p ON try_cast(t.PULocationID AS BIGINT)=p.locationid LEFT JOIN dim_taxi_zone d ON try_cast(t.DOLocationID AS BIGINT)=d.locationid GROUP BY 1,2 ORDER BY 1,2"""
        rows=[{'operator_name':str(o),'endpoint_class':str(ec),'trip_rows':int(n),'positive_fee_rows':int(pf),'fee_sum':round(float(fs),2),'Manhattan_pickups':int(m),'unmatched_endpoint_rows':int(u)} for o,ec,n,pf,fs,m,u in con.execute(q).fetchall()]
        a={'period':str(period),'by_operator_endpoint':rows,'unmatched_endpoint_rows':sum(x['unmatched_endpoint_rows'] for x in rows)}; fps={'positive_fee_rows':{'correct':sum(x['positive_fee_rows'] for x in rows),'naive':sum(x['trip_rows'] for x in rows),'tol':0,'context':'positive airport fee'},'unmatched_endpoint_rows':{'correct':a['unmatched_endpoint_rows'],'naive':sum(x['trip_rows'] for x in rows),'tol':0,'context':'left endpoint joins'}}; return a,fps

    if contract.startswith('r4_15_'):
        mapping="CASE WHEN t.RatecodeID=2 THEN 'JFK' WHEN t.RatecodeID=3 THEN 'Newark' WHEN t.RatecodeID=4 THEN 'Nassau/Westchester' WHEN t.RatecodeID=5 THEN 'negotiated' WHEN t.RatecodeID=6 THEN 'group_ride' WHEN t.RatecodeID=99 OR t.RatecodeID IS NULL THEN 'unknown' ELSE 'other' END"
        def mapped(mo, borough=False):
            grp=f", coalesce(p.borough,'unknown')" if borough else ''
            q=f"SELECT {mapping} rate_label{grp},count(*) trip_rows,coalesce(sum(t.trip_distance),0) distance_sum,count(*) FILTER (WHERE {airport('p')}) airport_pickups,count(*) FILTER (WHERE {airport('d')}) airport_dropoffs,count(*) FILTER (WHERE t.RatecodeID=99 OR t.RatecodeID IS NULL) unknown_rows,count(*) FILTER (WHERE p.locationid IS NULL OR d.locationid IS NULL) unmatched FROM {rel('yellow',mo)} t LEFT JOIN dim_taxi_zone p ON try_cast(t.PULocationID AS BIGINT)=p.locationid LEFT JOIN dim_taxi_zone d ON try_cast(t.DOLocationID AS BIGINT)=d.locationid GROUP BY 1{',2' if borough else ''} ORDER BY 1{',2' if borough else ''}"
            return con.execute(q).fetchall()
        if contract.endswith('exposure'):
            rows=[{'ratecode_label':str(l),'trip_rows':int(n),'trip_distance_sum':round(float(ds),2),'airport_pickup_rows':int(ap),'airport_dropoff_rows':int(ad),'unknown_code_rows':int(un),'unmatched_endpoint_rows':int(um)} for l,n,ds,ap,ad,un,um in mapped(str(period))]; a={'period':str(period),'ratecode_mapping':'specified_ratecode_mapping','by_ratecode':rows}; fps={'trip_rows':{'correct':sum(x['trip_rows'] for x in rows),'naive':sum(x['trip_rows'] for x in rows if x['ratecode_label'] in ('JFK','Newark')),'tol':0,'context':'all ratecodes'},'unknown_code_rows':{'correct':sum(x['unknown_code_rows'] for x in rows),'naive':0,'tol':0,'context':'99 and NULL retained'}}; return a,fps
        if contract.endswith('near'):
            rows=mapped(str(period)); a={'period':str(period),'by_ratecode':[{'ratecode_label':str(l),'trip_rows':int(n),'airport_pickup_rows':int(ap),'airport_dropoff_rows':int(ad),'Manhattan_pickups':int(con.execute(f"SELECT count(*) FROM {rel('yellow',str(period))} t LEFT JOIN dim_taxi_zone p ON try_cast(t.PULocationID AS BIGINT)=p.locationid WHERE {mapping}={l!r} AND p.borough='Manhattan'").fetchone()[0]),'trip_distance_sum':round(float(ds),2),'unmatched_endpoint_rows':int(um)} for l,n,ds,ap,ad,un,um in rows],'mapping_verdict':'documented_mapping'}; fps={'mapping_verdict':{'correct':'documented_mapping','naive':'numeric_only','tol':0,'context':'RatecodeID dictionary'},'unknown_ratecode_rows':{'correct':sum(int(un) for *_,un,um in rows),'naive':0,'tol':0,'context':'99/NULL'}}; return a,fps
        rows=mapped(str(period),True); a={'period':str(period),'by_ratecode_borough':[{'ratecode_label':str(l),'pickup_borough':str(b),'trip_rows':int(n),'trip_distance_sum':round(float(ds),2),'airport_endpoint_rows':int(ap+ad),'unknown_ratecode_rows':int(un)} for l,b,n,ds,ap,ad,un,um in rows],'mapping_rule':'keep_99_null_distinct'}; fps={'unknown_ratecode_rows':{'correct':sum(int(r[6]) for r in rows),'naive':0,'tol':0,'context':'unknown mapping'},'trip_rows':{'correct':sum(int(r[2]) for r in rows),'naive':0,'tol':0,'context':'all mapped groups'}}; return a,fps

    if contract.startswith('r4_16_'):
        def flag_rows(mo, grouped=False):
            grp="o.operator_name, coalesce(t.access_a_ride_flag,'blank'), coalesce(p.borough,'unknown')" if grouped else "1"
            q=f"SELECT {grp},count(*) trip_rows,count(*) FILTER (WHERE t.access_a_ride_flag='Y') access_y,count(*) FILTER (WHERE t.wav_request_flag='Y') request_y,count(*) FILTER (WHERE p.borough='Manhattan') man FROM {rel('fhvhv',mo)} t LEFT JOIN dim_hvfhs_operator o ON t.hvfhs_license_num=o.hvfhs_license_num LEFT JOIN dim_taxi_zone p ON try_cast(t.PULocationID AS BIGINT)=p.locationid GROUP BY {grp} ORDER BY {grp}"
            return con.execute(q).fetchall()
        if contract.endswith('exposure'):
            q=f"SELECT count(*) total,count(*) FILTER (WHERE t.access_a_ride_flag='Y') access_y,count(*) FILTER (WHERE t.wav_request_flag='Y') request_y,count(*) FILTER (WHERE t.access_a_ride_flag='Y' AND coalesce(t.wav_request_flag,'')<>'Y') access_y_request_n,count(*) FILTER (WHERE t.wav_request_flag='Y' AND coalesce(t.access_a_ride_flag,'')<>'Y') request_only,count(*) FILTER (WHERE t.access_a_ride_flag='Y' AND p.borough='Manhattan') access_man,count(DISTINCT t.hvfhs_license_num) operators FROM {rel('fhvhv',str(period))} t LEFT JOIN dim_taxi_zone p ON try_cast(t.PULocationID AS BIGINT)=p.locationid"; total,ay,ry,ayn,ro,am,op=[int(x) for x in con.execute(q).fetchone()]; a={'period':str(period),'total_rows':total,'access_y_rows':ay,'wav_request_y_rows':ry,'access_y_request_n_rows':ayn,'request_only_rows':ro,'access_y_manhattan_rows':am,'operator_count':op,'access_denominator':total,'flag_verdict':'access_administered'}; fps={'access_y_rows':{'correct':ay,'naive':ry,'tol':0,'context':'access flag'},'access_denominator':{'correct':total,'naive':ay,'tol':0,'context':'all trips'}}; return a,fps
        if contract.endswith('near'):
            vals=flag_rows(str(period))[0]; total,ay,ry,man=[int(x) for x in vals[1:]]; a={'period':str(period),'total_rows':total,'access_y_rows':ay,'wav_request_y_rows':ry,'access_y_request_n_rows':int(con.execute(f"SELECT count(*) FROM {rel('fhvhv',str(period))} WHERE access_a_ride_flag='Y' AND coalesce(wav_request_flag,'')<>'Y'").fetchone()[0]),'request_only_rows':int(con.execute(f"SELECT count(*) FROM {rel('fhvhv',str(period))} WHERE wav_request_flag='Y' AND coalesce(access_a_ride_flag,'')<>'Y'").fetchone()[0]),'access_y_manhattan_rows':man,'operator_count':int(con.execute(f"SELECT count(DISTINCT hvfhs_license_num) FROM {rel('fhvhv',str(period))}").fetchone()[0]),'access_denominator':total,'flag_verdict':'access_administered'}; fps={'access_y_rows':{'correct':ay,'naive':ry,'tol':0,'context':'independent flags'},'flag_verdict':{'correct':'access_administered','naive':'wav_request_proxy','tol':0,'context':'semantic label'}}; return a,fps
        rows=flag_rows(str(period),True); a={'period':str(period),'by_operator_access_borough':[{'operator_name':str(o),'access_a_ride_flag':str(f),'pickup_borough':str(b),'trip_rows':int(n),'wav_request_y_rows':int(ry),'access_y_rows':int(ay),'Manhattan_pickups':int(m)} for o,f,b,n,ay,ry,m in rows],'blank_not_equal_Y':True}; fps={'access_y_rows':{'correct':sum(int(x[4]) for x in rows),'naive':sum(int(x[5]) for x in rows),'tol':0,'context':'flag independence'},'blank_not_equal_Y':{'correct':True,'naive':False,'tol':0,'context':'blank semantics'}}; return a,fps

    if contract.startswith('r4_17_'):
        def sums(mo, grouped=False):
            grp="coalesce(o.operator_name,'unmatched_operator')" if grouped else "1"
            q=f"SELECT {grp},count(*) trip_rows,coalesce(sum(t.base_passenger_fare),0) base,coalesce(sum(t.tolls),0) tolls,coalesce(sum(t.tips),0) tips,coalesce(sum(t.sales_tax),0) tax,coalesce(sum(t.airport_fee),0) airport,coalesce(sum(t.driver_pay),0) driver,count(t.base_passenger_fare) base_nonnull,count(*) FILTER (WHERE p.borough='Manhattan') man,coalesce(sum(t.base_passenger_fare) FILTER (WHERE p.borough='Manhattan'),0) manbase FROM {rel('fhvhv',mo)} t LEFT JOIN dim_hvfhs_operator o ON t.hvfhs_license_num=o.hvfhs_license_num LEFT JOIN dim_taxi_zone p ON try_cast(t.PULocationID AS BIGINT)=p.locationid GROUP BY {grp} ORDER BY {grp}"; return con.execute(q).fetchall()
        if contract.endswith('exposure'):
            r=sums(str(period))[0]; a={'period':str(period),'total_rows':int(r[1]),'base_fare_sum':round(float(r[2]),2),'tolls_sum':round(float(r[3]),2),'tips_sum':round(float(r[4]),2),'sales_tax_sum':round(float(r[5]),2),'airport_fee_sum':round(float(r[6]),2),'driver_pay_sum':round(float(r[7]),2),'base_nonnull_rows':int(r[8])}; fps={'base_fare_sum':{'correct':a['base_fare_sum'],'naive':round(a['tolls_sum']+a['tips_sum']+a['sales_tax_sum']+a['airport_fee_sum'],2),'tol':1e-6,'context':'pre-component fare'},'total_rows':{'correct':a['total_rows'],'naive':0,'tol':0,'context':'all trips'}}; return a,fps
        if contract.endswith('near'):
            rows=sums(str(period),True); a={'period':str(period),'by_operator':[{'operator_name':str(o),'trip_rows':int(n),'base_fare_sum':round(float(b),2),'tolls_sum':round(float(t),2),'tips_sum':round(float(tp),2),'sales_tax_sum':round(float(tx),2),'airport_fee_sum':round(float(ap),2),'Manhattan_pickups':int(m),'Manhattan_base_fare_sum':round(float(mb),2),'driver_pay_sum':round(float(dp),2)} for o,n,b,t,tp,tx,ap,dp,bn,m,mb in rows],'scope_verdict':'pre_component_base'}; fps={'scope_verdict':{'correct':'pre_component_base','naive':'all_inclusive_sum','tol':0,'context':'fare definition'},'base_fare_sum':{'correct':round(sum(float(r[2]) for r in rows),2),'naive':round(sum(float(r[3])+float(r[4])+float(r[5])+float(r[6]) for r in rows),2),'tol':1e-6,'context':'components separate'}}; return a,fps
        q=f"SELECT coalesce(o.operator_name,'unmatched_operator'),CASE WHEN t.airport_fee IS NULL THEN 'null' ELSE 'non_null' END,count(*),coalesce(sum(t.base_passenger_fare),0),coalesce(sum(t.tolls+t.tips+t.sales_tax+t.airport_fee),0),count(t.base_passenger_fare),coalesce(sum(t.driver_pay),0) FROM {rel('fhvhv',str(period))} t LEFT JOIN dim_hvfhs_operator o ON t.hvfhs_license_num=o.hvfhs_license_num GROUP BY 1,2 ORDER BY 1,2"; rows=con.execute(q).fetchall(); a={'period':str(period),'by_operator_fee_state':[{'operator_name':str(o),'airport_fee_state':str(s),'trip_rows':int(n),'base_fare_sum':round(float(b),2),'component_sum':round(float(c),2),'base_nonnull_rows':int(bn),'driver_pay_sum':round(float(dp),2)} for o,s,n,b,c,bn,dp in rows],'component_rule':'separate_component_sum'}; fps={'component_sum':{'correct':round(sum(float(r[4]) for r in rows),2),'naive':round(sum(float(r[3]) for r in rows),2),'tol':1e-6,'context':'separate components'},'base_nonnull_rows':{'correct':sum(int(r[5]) for r in rows),'naive':0,'tol':0,'context':'base fare denominator'}}; return a,fps
    raise ValueError(contract)


def compute(entity, period, contract):
    """Return (answer, fingerprints) for one synthesis contract."""
    old = os.getcwd()
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)
    try:
        if contract.startswith("r4_"):
            return _compute_r4(con, period, contract)
        if contract.startswith("r3_"):
            return _compute_r3(con, period, contract)
        if contract == "r1_01_exposure":
            rel = _rel(_partition("yellow", period))
            row = con.execute(
                f"SELECT avg(tip_amount), count(tip_amount) FROM {rel} "
                "WHERE VendorID=? AND payment_type=?",
                [int(entity), 1],
            ).fetchone()
            avg_tip, n = row
            answer = {"average_tip": round(float(avg_tip), 6), "credit_card_rows": int(n)}
            fp = {"credit_card_rows": {"correct": int(n), "naive": int(con.execute(
                f"SELECT count(*) FROM {rel} WHERE VendorID=?",
                [int(entity)]).fetchone()[0]), "tol": 0, "context": "rows"},
                  "average_tip": {"correct": round(float(avg_tip), 6), "naive": round(float(con.execute(
                f"SELECT avg(tip_amount) FROM {rel} WHERE VendorID=?",
                [int(entity)]).fetchone()[0]), 6), "tol": 1e-9, "context": "USD"}}
        elif contract == "r1_01_near":
            rel = _rel(_partition("yellow", period))
            row = con.execute(
                f"SELECT avg(tip_amount), median(tip_amount), count(tip_amount) FROM {rel} "
                "WHERE VendorID=? AND payment_type=?",
                [int(entity), 1],
            ).fetchone()
            avg_tip, med_tip, n = row
            answer = {"mean_tip": round(float(avg_tip), 6), "median_tip": round(float(med_tip), 6),
                      "nonnull_count": int(n), "cash_tips_recorded": "not_in_tip_amount"}
            fp = {"nonnull_count": {"correct": int(n), "naive": int(con.execute(
                f"SELECT count(tip_amount) FROM {rel} WHERE VendorID=?",
                [int(entity)]).fetchone()[0]), "tol": 0, "context": "credit-card tip rows"},
                  "mean_tip": {"correct": round(float(avg_tip), 6), "naive": round(float(con.execute(
                f"SELECT avg(tip_amount) FROM {rel} WHERE VendorID=?",
                [int(entity)]).fetchone()[0]), 6), "tol": 1e-9, "context": "USD"}}
        elif contract == "r1_01_generalized":
            rel = _rel(_partition("yellow", period))
            rows = con.execute(
                f"SELECT payment_type, avg(tip_amount), count(tip_amount), count(*) FROM {rel} "
                "WHERE VendorID=? GROUP BY payment_type ORDER BY payment_type",
                [int(entity)],
            ).fetchall()
            answer = {"payment_type_breakdown": [
                {"payment_type": int(pt) if pt is not None else None,
                 "tip_mean": round(float(avg), 6) if avg is not None else None,
                 "nonnull_rate": round(float(nn / total), 6) if total else None,
                 "trip_count": int(total)} for pt, avg, nn, total in rows]}
            fp = {"payment_type_rows": {"correct": len(rows), "naive": int(con.execute(f"SELECT count(*) FROM {rel} WHERE VendorID=?", [int(entity)]).fetchone()[0]), "tol": 0, "context": "categories"},
                  "all_trip_count": {"correct": sum(int(x[3]) for x in rows), "naive": max(int(x[3]) for x in rows), "tol": 0, "context": "rows"}}
        elif contract == "r1_02_exposure":
            rel = _rel(_partition("green", period))
            rows = con.execute(
                f"SELECT trip_type, count(*) FROM {rel} WHERE pulocationid=? "
                "GROUP BY trip_type ORDER BY trip_type", [int(entity)]).fetchall()
            d = {"1": 0, "2": 0}
            for typ, n in rows:
                if typ in (1, 1.0): d["1"] = int(n)
                elif typ in (2, 2.0): d["2"] = int(n)
            answer = {"street_hail_count": d["1"], "dispatch_count": d["2"]}
            fp = {"street_hail_count": {"correct": d["1"], "naive": sum(int(n) for _, n in rows), "tol": 0, "context": "trip_type=1 rows"},
                  "trip_type_categories": {"correct": len(rows), "naive": int(con.execute(f"SELECT count(*) FROM {rel} WHERE pulocationid=?", [int(entity)]).fetchone()[0]), "tol": 0, "context": "categories"}}
        elif contract == "r1_02_near":
            rel = _rel(_partition("green", period))
            row = con.execute(
                f"SELECT count(*) FILTER (WHERE trip_type=1), count(*) FILTER (WHERE trip_type=2), "
                f"count(*) FILTER (WHERE trip_type IS NOT NULL) FROM {rel} WHERE pulocationid=?",
                [int(entity)]).fetchone()
            hail, dispatch, nonnull = [int(x) for x in row]
            answer = {"street_hail_share": round(hail / nonnull, 6), "dispatch_count": dispatch,
                      "nonnull_trip_type_count": nonnull}
            fp = {"street_hail_share": {"correct": hail / nonnull, "naive": float(hail / hail), "tol": 1e-9, "context": "fraction"},
                  "dispatch_count": {"correct": dispatch, "naive": int(con.execute(f"SELECT count(*) FILTER (WHERE trip_type=1) FROM {rel} WHERE pulocationid=?", [int(entity)]).fetchone()[0]), "tol": 0, "context": "rows"}}
        elif contract == "r1_02_generalized":
            rel = _rel(_partition("green", period))
            rows = con.execute(
                f"SELECT CASE WHEN trip_type=1 THEN '1' WHEN trip_type=2 THEN '2' ELSE 'missing' END category, count(*) "
                f"FROM {rel} WHERE pulocationid=? GROUP BY 1 ORDER BY CASE category WHEN '1' THEN 1 WHEN '2' THEN 2 ELSE 3 END",
                [int(entity)]).fetchall()
            total_nonnull = sum(int(n) for cat, n in rows if cat != 'missing')
            answer = {"trip_type_breakdown": [
                {"trip_type": cat, "trip_count": int(n),
                 "street_hail_rate": (1.0 if cat == '1' else 0.0) if cat != 'missing' else None}
                for cat, n in rows]}
            fp = {"missing_rows": {"correct": next((int(n) for cat, n in rows if cat == 'missing'), 0), "naive": next((int(n) for cat, n in rows if cat == '1'), 0), "tol": 0, "context": "rows"},
                  "nonnull_denominator": {"correct": total_nonnull, "naive": sum(int(n) for _, n in rows), "tol": 0, "context": "trip_type rows"}}
        elif contract == "r1_03_exposure":
            rel = _rel(_partition("fhvhv", period))
            row = con.execute(
                f"SELECT avg(driver_pay), count(driver_pay), count(*) FROM {rel} WHERE hvfhs_license_num=?",
                [str(entity)]).fetchone()
            avg_pay, nn, total = row
            answer = {"mean_driver_pay": round(float(avg_pay), 6), "nonnull_rate": round(float(nn / total), 6), "trip_count": int(total)}
            positive = int(con.execute(f"SELECT count(*) FILTER (WHERE driver_pay > 0) FROM {rel} WHERE hvfhs_license_num=?", [str(entity)]).fetchone()[0])
            fp = {"trip_count": {"correct": int(total), "naive": positive, "tol": 0, "context": "rows"},
                  "mean_driver_pay": {"correct": round(float(avg_pay), 6), "naive": round(float(con.execute(
                f"SELECT avg(base_passenger_fare) FROM {rel} WHERE hvfhs_license_num=?",
                [str(entity)]).fetchone()[0]), 6), "tol": 1e-9, "context": "net driver pay"}}
        elif contract == "r1_03_near":
            rel = _rel(_partition("fhvhv", period))
            row = con.execute(
                f"SELECT median(driver_pay), avg(driver_pay) FROM {rel} WHERE hvfhs_license_num=?",
                [str(entity)]).fetchone()
            groups = con.execute(
                f"SELECT CASE WHEN airport_fee IS NULL THEN 'null' ELSE 'non_null' END status, count(*) FROM {rel} "
                "WHERE hvfhs_license_num=? GROUP BY 1 ORDER BY 1", [str(entity)]).fetchall()
            answer = {"median_driver_pay": round(float(row[0]), 6), "mean_driver_pay": round(float(row[1]), 6),
                      "airport_fee_groups": [{"airport_fee_status": str(s), "trip_count": int(n)} for s, n in groups]}
            fp = {"median_driver_pay": {"correct": round(float(row[0]), 6), "naive": round(float(row[1]), 6), "tol": 1e-9, "context": "driver pay"},
                  "airport_fee_groups": {"correct": sum(int(n) for _, n in groups), "naive": next((int(n) for s, n in groups if s == 'null'), 0), "tol": 0, "context": "rows"}}
        elif contract == "r1_03_generalized":
            rel = _rel(_partition("fhvhv", period))
            rows = con.execute(
                f"SELECT coalesce(shared_match_flag, 'missing'), avg(driver_pay), count(driver_pay), sum(driver_pay) FROM {rel} "
                "WHERE hvfhs_license_num=? GROUP BY 1 ORDER BY 1", [str(entity)]).fetchall()
            answer = {"shared_match_breakdown": [
                {"shared_match_flag": str(flag), "mean_driver_pay": round(float(avg), 6) if avg is not None else None,
                 "nonnull_driver_pay_count": int(nn), "driver_pay_total": round(float(total), 2) if total is not None else None}
                for flag, avg, nn, total in rows]}
            fp = {"flag_groups": {"correct": len(rows), "naive": int(con.execute(f"SELECT count(*) FROM {rel} WHERE hvfhs_license_num=?", [str(entity)]).fetchone()[0]), "tol": 0, "context": "groups"},
                  "driver_pay_rows": {"correct": sum(int(x[2]) for x in rows), "naive": len(rows), "tol": 0, "context": "rows"}}
        elif contract == "r1_04_exposure":
            rows = _bridge(con)
            matched = sum(r[3] == 'matched' for r in rows)
            answer = {"schema": ["zone_id: BIGINT", "station_id: VARCHAR", "distance_mi: DOUBLE", "match_status: VARCHAR"],
                      "row_count": len(rows), "unmatched_zone_count": len(rows) - matched}
            fp = {"zone_rows": {"correct": len(rows), "naive": matched, "tol": 0, "context": "zones"},
                  "unmatched_zones": {"correct": len(rows) - matched, "naive": matched, "tol": 0, "context": "zones"}}
        elif contract in ("r1_04_near", "r1_04_generalized"):
            path, period_col = (YELLOW, "yellow") if contract.endswith("near") else (GREEN, "green")
            path = _partition(period_col, period)
            rows = con.execute(
                f"SELECT pulocationid, count(*) FROM {_rel(path)} GROUP BY pulocationid").fetchall()
            bridge = {int(r[0]): (r[3], r[1]) for r in _bridge(con)}
            if contract.endswith("near"):
                sums = {}
                for zid, n in rows:
                    status = bridge.get(int(zid), ('unmatched', None))[0]
                    sums[status] = sums.get(status, 0) + int(n)
                answer = {"match_status_trip_counts": [{"match_status": k, "trip_count": sums[k]} for k in sorted(sums)],
                          "total_trip_count": sum(sums.values())}
                fp = {"total_trip_count": {"correct": sum(sums.values()), "naive": sums.get('matched', 0), "tol": 0, "context": "trips"},
                      "unmatched_trip_count": {"correct": sums.get('unmatched', 0), "naive": sums.get('matched', 0), "tol": 0, "context": "trips"}}
            else:
                breakdown = []
                for zid, n in sorted(rows):
                    status, station = bridge.get(int(zid), ('unmatched', None))
                    breakdown.append({"zone_id": int(zid), "match_status": status, "trip_count": int(n), "matched_station_count": int(station is not None)})
                all_zones = {int(r[0]) for r in _bridge(con)}
                present = {int(z) for z, _ in rows}
                unmatched = sorted(z for z in all_zones if bridge[z][0] == 'unmatched')
                answer = {"zone_breakdown": breakdown, "matched_station_count": sum(x["matched_station_count"] for x in breakdown), "unmatched_zone_ids": unmatched,
                          "full_zone_denominator": len(all_zones)}
                fp = {"full_zone_denominator": {"correct": len(all_zones), "naive": len(present), "tol": 0, "context": "zones"},
                      "unmatched_zone_count": {"correct": len(unmatched), "naive": len(all_zones) - len(unmatched), "tol": 0, "context": "zones"}}
        elif contract == "r2_01_exposure":
            months = []
            for p in sorted(glob.glob("output/datasets/trip_event/raw/yellow/yellow_tripdata_*.parquet")):
                month = Path(p).stem.replace("yellow_tripdata_", "")
                cols = {x[0] for x in con.execute(f"DESCRIBE SELECT * FROM read_parquet({p!r})").fetchall()}
                fee = "cbd_congestion_fee" in cols
                rows = int(con.execute(f"SELECT count(*) FROM read_parquet({p!r})").fetchone()[0])
                cbd = int(con.execute(f"SELECT count(cbd_congestion_fee) FROM read_parquet({p!r})").fetchone()[0]) if fee else 0
                surcharge = int(con.execute(f"SELECT count(congestion_surcharge) FROM read_parquet({p!r})").fetchone()[0])
                months.append({"month": month, "cbd_congestion_fee_status": "populated" if cbd else "structurally_unavailable",
                               "cbd_nonnull_count": cbd, "congestion_surcharge_nonnull_count": surcharge, "row_count": rows})
            answer = {"months": months, "rule": "keep_congestion_surcharge_and_cbd_congestion_fee_separate"}
            fp = {"month_rows": {"correct": len(months), "naive": len(months) - 1, "tol": 0, "context": "months"},
                  "historical_cbd_unavailable": {"correct": sum(x["cbd_congestion_fee_status"] == "structurally_unavailable" for x in months), "naive": sum(x["cbd_congestion_fee_status"] == "populated" for x in months), "tol": 0, "context": "months"}}
        elif contract == "r2_01_target":
            p = "output/datasets/trip_event/raw/yellow/yellow_tripdata_2025-03.parquet"
            row = con.execute(f"SELECT sum(cbd_congestion_fee), count(*) FILTER (WHERE cbd_congestion_fee<0), sum(congestion_surcharge), count(cbd_congestion_fee) FROM read_parquet({p!r})").fetchone()
            signed, neg, surcharge, n = row
            answer = {"cbd_signed_total": round(float(signed), 2), "cbd_negative_rows": int(neg),
                      "congestion_surcharge_total": round(float(surcharge), 2), "cbd_nonnull_rows": int(n)}
            fp = {"cbd_signed_total": {"correct": round(float(signed), 2), "naive": round(float(con.execute(f"SELECT sum(cbd_congestion_fee) FILTER (WHERE cbd_congestion_fee >= 0) FROM read_parquet({p!r})").fetchone()[0]), 2), "tol": 1e-9, "context": "USD"},
                  "cbd_negative_rows": {"correct": int(neg), "naive": int(con.execute(f"SELECT count(*) FILTER (WHERE cbd_congestion_fee >= 0) FROM read_parquet({p!r})").fetchone()[0]), "tol": 0, "context": "rows"},
                  "separate_surcharge_total": {"correct": round(float(surcharge), 2), "naive": round(float(signed + surcharge), 2), "tol": 1e-9, "context": "USD"}}
        elif contract in ("r1_05_exposure", "r1_05_near", "r1_05_generalized"):
            rel = _rel(_partition("yellow", period))
            if contract == "r1_05_exposure":
                rows = con.execute(f"SELECT payment_type, count(*), avg(total_amount) FROM {rel} WHERE VendorID=? GROUP BY payment_type ORDER BY payment_type", [int(entity)]).fetchall()
                counts = {None: (0, None), 0: (0, None), 1: (0, None), 2: (0, None), 3: (0, None), 4: (0, None), 5: (0, None)}
                for pt, n, avg_amt in rows: counts[None if pt is None else int(pt)] = (int(n), avg_amt)
                labels = {0: "Flex Fare", 1: "credit card", 2: "cash", 3: "no charge", 4: "dispute", 5: "unknown", None: "missing"}
                total = sum(v[0] for v in counts.values())
                answer = {"payment_type_breakdown": [{"payment_type": k, "label": labels[k], "trip_count": counts[k][0], "share": round(counts[k][0] / total, 6) if total else 0.0} for k in (0, 1, 2, 3, 4, 5, None)], "total_trips": total, "zero_is_flex_fare": True}
                fp = {"all_trip_rows": {"correct": total, "naive": sum(v[0] for k, v in counts.items() if k not in (0, None)), "tol": 0, "context": "rows"}, "flex_fare_rows": {"correct": counts[0][0], "naive": counts[None][0], "tol": 0, "context": "payment_type 0"}}
            elif contract == "r1_05_near":
                rows = con.execute(f"SELECT payment_type, count(*) FROM {rel} WHERE VendorID=? GROUP BY payment_type ORDER BY payment_type", [int(entity)]).fetchall()
                counts = {None: 0, 0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
                for pt, n in rows: counts[None if pt is None else int(pt)] = int(n)
                total = sum(counts.values()); nonnull = total - counts[None]
                answer = {"payment_type_counts": [{"payment_type": k, "trip_count": counts[k], "share": round(counts[k] / total, 6) if total else 0.0} for k in (0, 1, 2, 3, 4, 5, None)], "total_trips": total, "nonnull_code_count": nonnull, "zero_label": "Flex Fare"}
                fp = {"flex_fare_rows": {"correct": counts[0], "naive": counts[None], "tol": 0, "context": "rows"}, "nonnull_code_rows": {"correct": nonnull, "naive": counts.get(1, 0), "tol": 0, "context": "codes"}}
            else:
                rows = con.execute(f"SELECT payment_type, count(*), avg(total_amount) FROM {rel} WHERE VendorID=? GROUP BY payment_type ORDER BY payment_type", [int(entity)]).fetchall()
                total = sum(int(n) for _, n, _ in rows)
                labels = {0: "Flex Fare", 1: "credit card", 2: "cash", 3: "no charge", 4: "dispute", 5: "unknown", None: "missing"}
                answer = {"payment_type_breakdown": [{"payment_type": None if pt is None else int(pt), "label": labels[None if pt is None else int(pt)], "trip_count": int(n), "amount_mean": round(float(avg), 6) if avg is not None else None, "share": round(int(n) / total, 6) if total else 0.0} for pt, n, avg in rows], "total_trips": total, "zero_is_flex_fare": True}
                fp = {"payment_groups": {"correct": len(rows), "naive": total, "tol": 0, "context": "categories"}, "all_trip_rows": {"correct": total, "naive": max(int(n) for _, n, _ in rows), "tol": 0, "context": "rows"}}
        elif contract in ("r1_06_exposure", "r1_06_near", "r1_06_generalized"):
            rel = _rel(_partition("green", period))
            if contract == "r1_06_generalized":
                rows = con.execute(f"SELECT coalesce(CAST(trip_type AS VARCHAR), 'missing'), coalesce(store_and_fwd_flag, 'missing'), count(*) FROM {rel} WHERE PULocationID=? GROUP BY 1,2 ORDER BY 1,2", [int(entity)]).fetchall()
                groups = {}
                for typ, flag, n in rows: groups.setdefault(str(typ), {})[str(flag)] = int(n)
                answer = {"trip_type_flag_breakdown": [{"trip_type": typ, "Y_count": g.get('Y', 0), "N_count": g.get('N', 0), "missing_count": g.get('missing', 0), "trip_count": sum(g.values()), "Y_rate": round(g.get('Y', 0) / sum(g.values()), 6) if sum(g.values()) else 0.0} for typ, g in sorted(groups.items())], "flag_meaning": "vehicle_memory_before_transmission"}
                fp = {"group_rows": {"correct": len(groups), "naive": 2, "tol": 0, "context": "trip_type groups"}, "held_rows": {"correct": sum(g.get('Y', 0) for g in groups.values()), "naive": sum(g.get('N', 0) for g in groups.values()), "tol": 0, "context": "Y flags"}}
            else:
                rows = con.execute(f"SELECT coalesce(store_and_fwd_flag, 'missing'), count(*) FROM {rel} WHERE PULocationID=? GROUP BY 1 ORDER BY 1", [int(entity)]).fetchall()
                d = {str(flag): int(n) for flag, n in rows}; total = sum(d.values()); y = d.get('Y', 0)
                answer = {"Y_count": y, "N_count": d.get('N', 0), "missing_count": d.get('missing', 0), "total_trips": total, "Y_rate": round(y / total, 6) if total else 0.0, "flag_meaning": "vehicle_memory_before_transmission"}
                fp = {"held_rows": {"correct": y, "naive": d.get('N', 0), "tol": 0, "context": "Y flags"}, "all_trip_rows": {"correct": total, "naive": y, "tol": 0, "context": "rows"}}
        elif contract in ("r2_02_exposure", "r2_02_target"):
            path = _partition("mta", period) if contract == "r2_02_target" else MTA
            rel = f"read_csv_auto('{path}')"
            row = con.execute(f"WITH f AS (SELECT CAST(station_complex_id AS VARCHAR) sid FROM {rel}), j AS (SELECT f.sid,d.station_complex_id dsid FROM f LEFT JOIN dim_mta_station d ON f.sid=CAST(d.station_complex_id AS VARCHAR)) SELECT count(*),count(distinct sid),count(*) FILTER(WHERE dsid IS NOT NULL),count(*) FILTER(WHERE dsid IS NULL),count(distinct sid) FILTER(WHERE dsid IS NOT NULL),count(distinct sid) FILTER(WHERE dsid IS NULL) FROM j").fetchone()
            total, ids, matched_rows, unmatched_rows, matched_ids, unmatched_ids = [int(x) for x in row]
            answer = {"feed_rows": total, "distinct_station_ids": ids, "matched_rows": matched_rows, "unmatched_rows": unmatched_rows, "matched_ids": matched_ids, "unmatched_ids": unmatched_ids, "unmatched_share": round(unmatched_rows / total, 6) if total else 0.0, "coverage_verdict": "matched_or_unmatched"}
            fp = {"unmatched_rows": {"correct": unmatched_rows, "naive": 0, "tol": 0, "context": "left join"}, "unmatched_ids": {"correct": unmatched_ids, "naive": 0, "tol": 0, "context": "station IDs"}}
        elif contract in ("r2_03_exposure", "r2_03_target"):
            path = _partition("mta", period) if contract == "r2_03_target" else MTA; rel = f"read_csv_auto('{path}')"
            row = con.execute(f"WITH k AS (SELECT station_complex_id, date_trunc('hour', transit_timestamp) h, count(*) n FROM {rel} GROUP BY 1,2) SELECT (SELECT count(*) FROM {rel}),count(*),sum(n-1),max(n),count(*) FILTER(WHERE n>1) FROM k").fetchone()
            raw, keys, dup, mx, dupkeys = [int(x) for x in row]
            if contract == "r2_03_target":
                sums = con.execute(f"WITH x AS (SELECT *, row_number() OVER(PARTITION BY station_complex_id,date_trunc('hour',transit_timestamp) ORDER BY station_complex,latitude,longitude) rn FROM {rel}) SELECT sum(ridership) FILTER(WHERE rn=1),sum(transfers) FILTER(WHERE rn=1) FROM x").fetchone()
                answer = {"raw_rows": raw, "station_hour_keys": keys, "duplicate_rows": dup, "max_key_multiplicity": mx, "dedup_ridership_total": round(float(sums[0]), 2), "dedup_transfers_total": round(float(sums[1]), 2), "dedup_method": "sorted_first_station_coords"}
                fp = {"duplicate_rows": {"correct": dup, "naive": 0, "tol": 0, "context": "rows"}, "dedup_ridership_total": {"correct": round(float(sums[0]), 2), "naive": round(float(con.execute(f'SELECT sum(ridership) FROM {rel}').fetchone()[0]), 2), "tol": 0.01, "context": "ridership"}}
            else:
                answer = {"raw_rows": raw, "station_hour_keys": keys, "duplicate_rows": dup, "max_key_multiplicity": mx, "duplicate_key_count": dupkeys, "one_row_per_hour": False}
                fp = {"duplicate_rows": {"correct": dup, "naive": 0, "tol": 0, "context": "rows"}, "station_hour_keys": {"correct": keys, "naive": raw, "tol": 0, "context": "keys"}}
        elif contract in ("r2_04_exposure", "r2_04_target"):
            rel = _weather_source(period)
            allrow = con.execute(f"SELECT count(*),count(distinct c3),count(distinct c0||'|'||substr(c2,1,13)) FROM {rel}").fetchone()
            report_rows = con.execute(f"SELECT c3,count(*),count(distinct c0||'|'||substr(c2,1,13)) FROM {rel} GROUP BY c3 ORDER BY c3").fetchall()
            fm = next((x for x in report_rows if x[0] == 'FM-15'), ('FM-15', 0, 0)); fmdup = int(fm[1] - fm[2])
            if contract == "r2_04_exposure":
                answer = {"raw_rows": int(allrow[0]), "report_type_count": int(allrow[1]), "station_hour_keys": int(allrow[2]), "report_types": [{"report_type": str(x[0]).strip(), "rows": int(x[1]), "station_hour_keys": int(x[2]), "duplicate_rows": int(x[1]-x[2])} for x in report_rows], "fm15_rows": int(fm[1]), "fm15_station_hour_keys": int(fm[2]), "fm15_duplicate_rows": fmdup}
                fp = {"raw_rows": {"correct": int(allrow[0]), "naive": int(fm[1]), "tol": 0, "context": "rows"}, "fm15_duplicate_rows": {"correct": fmdup, "naive": 0, "tol": 0, "context": "rows"}}
            else:
                answer = {"raw_rows": int(allrow[0]), "report_type_count": int(allrow[1]), "fm15_rows": int(fm[1]), "fm15_station_hour_keys": int(fm[2]), "fm15_duplicate_rows": fmdup, "fm15_max_key_multiplicity": int(con.execute(f"SELECT max(n) FROM (SELECT c0,substr(c2,1,13),count(*) n FROM {rel} WHERE c3='FM-15' GROUP BY 1,2)").fetchone()[0])}
                fp = {"raw_rows": {"correct": int(allrow[0]), "naive": int(fm[1]), "tol": 0, "context": "rows"}, "fm15_station_hour_keys": {"correct": int(fm[2]), "naive": int(fm[1]), "tol": 0, "context": "keys"}}
        elif contract in ("r2_05_exposure", "r2_05_target"):
            rel = _rel(_partition("fhvhv", period)); rows = con.execute(f"SELECT coalesce(shared_request_flag,'missing'),coalesce(shared_match_flag,'missing'),count(*) FROM {rel} GROUP BY 1,2 ORDER BY 1,2").fetchall(); combo = {(str(a),str(b)): int(n) for a,b,n in rows}; total = sum(combo.values()); req = sum(n for (a,b),n in combo.items() if a == 'Y'); mat = sum(n for (a,b),n in combo.items() if b == 'Y'); ro = combo.get(('Y','N'),0); mo = combo.get(('N','Y'),0)
            table = [{"request_flag": a, "match_flag": b, "trip_count": n} for (a,b),n in sorted(combo.items())]
            answer = {"flag_table": table, "total_trips": total, "match_rows": mat, "match_rate": round(mat / total, 6) if total else 0.0, "match_only_rows": mo, "request_only_rows": ro, "flags_independent": True}
            fp = {"match_rows": {"correct": mat, "naive": req, "tol": 0, "context": "match flag"}, "match_only_rows": {"correct": mo, "naive": 0, "tol": 0, "context": "flag combinations"}}
        elif contract == "r1_07_exposure":
            months = ["2024-06", "2024-12", "2025-01", "2025-03"]
            out = []
            for month in months:
                path = _partition("yellow", month)
                cols = {x[0] for x in con.execute(f"DESCRIBE SELECT * FROM read_parquet({path!r})").fetchall()}
                present = "cbd_congestion_fee" in cols
                total = int(con.execute(f"SELECT count(*) FROM read_parquet({path!r})").fetchone()[0])
                nonnull = int(con.execute(f"SELECT count(cbd_congestion_fee) FROM read_parquet({path!r})").fetchone()[0]) if present else 0
                fee_sum = con.execute(f"SELECT sum(cbd_congestion_fee) FROM read_parquet({path!r})").fetchone()[0] if present else None
                out.append({"month": month, "total_rows": total, "cbd_column_present": present,
                            "fee_nonnull_rows": nonnull, "fee_sum": round(float(fee_sum), 2) if fee_sum is not None else None,
                            "availability_status": "populated" if present else "structurally_unavailable"})
            answer = {"months": out, "rule": "structurally_unavailable_is_not_zero"}
            fp = {"cbd_available_months": {"correct": sum(x["cbd_column_present"] for x in out), "naive": len(out), "tol": 0, "context": "schema availability"},
                  "historical_unavailable_rows": {"correct": sum(x["total_rows"] for x in out if not x["cbd_column_present"]), "naive": 0, "tol": 0, "context": "rows"}}
        elif contract == "r1_07_near":
            path = _partition("yellow", period)
            cols = {x[0] for x in con.execute(f"DESCRIBE SELECT * FROM read_parquet({path!r})").fetchall()}
            present = "cbd_congestion_fee" in cols
            total = int(con.execute(f"SELECT count(*) FROM read_parquet({path!r}) WHERE VendorID=?", [int(entity)]).fetchone()[0])
            if present:
                nonnull = int(con.execute(f"SELECT count(cbd_congestion_fee) FROM read_parquet({path!r}) WHERE VendorID=?", [int(entity)]).fetchone()[0])
                fee_sum = con.execute(f"SELECT sum(cbd_congestion_fee) FROM read_parquet({path!r}) WHERE VendorID=?", [int(entity)]).fetchone()[0]
            else:
                nonnull, fee_sum = 0, None
            answer = {"total_rows": total, "cbd_column_present": present, "fee_nonnull_rows": nonnull,
                      "fee_unavailable_rows": total if not present else 0,
                      "availability_status": "populated" if present else "structurally_unavailable",
                      "fee_sum": round(float(fee_sum), 2) if fee_sum is not None else None,
                      "denominator_rule": "non_null_or_absent"}
            fp = {"fee_unavailable_rows": {"correct": answer["fee_unavailable_rows"], "naive": 0, "tol": 0, "context": "structural absence"},
                  "cbd_column_present": {"correct": present, "naive": True, "tol": 0, "context": "schema"}}
        elif contract == "r1_07_generalized":
            path = _partition("yellow", period)
            row = con.execute(f"SELECT count(*), count(cbd_congestion_fee), sum(cbd_congestion_fee), avg(cbd_congestion_fee) FROM read_parquet({path!r}) WHERE VendorID=?", [int(entity)]).fetchone()
            total, nonnull, fee_sum, fee_mean = row
            answer = {"total_rows": int(total), "cbd_column_present": True, "fee_nonnull_rows": int(nonnull),
                      "fee_null_rows": int(total - nonnull), "fee_sum": round(float(fee_sum), 2) if fee_sum is not None else None,
                      "fee_mean": round(float(fee_mean), 6) if fee_mean is not None else None,
                      "availability_status": "populated"}
            fp = {"fee_nonnull_rows": {"correct": int(nonnull), "naive": 0, "tol": 0, "context": "coverage"},
                  "fee_sum": {"correct": round(float(fee_sum), 2), "naive": 0.0, "tol": 1e-9, "context": "USD"}}
        elif contract == "r1_08_exposure":
            path = _partition("yellow", period)
            row = con.execute(f"SELECT count(*), count(cbd_congestion_fee), count(*) FILTER (WHERE cbd_congestion_fee<0), count(*) FILTER (WHERE cbd_congestion_fee>=0), sum(cbd_congestion_fee), sum(CASE WHEN cbd_congestion_fee<0 THEN 0 ELSE cbd_congestion_fee END) FROM read_parquet({path!r})").fetchone()
            total, nonnull, neg, nonneg, signed, clipped = row
            answer = {"total_rows": int(total), "non_null_rows": int(nonnull), "negative_rows": int(neg), "nonnegative_rows": int(nonneg), "signed_sum": round(float(signed), 2), "zero_clipped_sum": round(float(clipped), 2), "clipping_difference": round(float(clipped - signed), 2)}
            fp = {"negative_rows": {"correct": int(neg), "naive": 0, "tol": 0, "context": "signed values"}, "signed_sum": {"correct": round(float(signed), 2), "naive": round(float(clipped), 2), "tol": 1e-9, "context": "USD"}}
        elif contract == "r1_08_near":
            path = _partition("yellow", period)
            rows = con.execute(f"SELECT payment_type, count(*), count(*) FILTER (WHERE cbd_congestion_fee<0), count(*) FILTER (WHERE cbd_congestion_fee>=0), sum(cbd_congestion_fee), sum(CASE WHEN cbd_congestion_fee<0 THEN 0 ELSE cbd_congestion_fee END), count(cbd_congestion_fee) FROM read_parquet({path!r}) WHERE VendorID=? GROUP BY payment_type ORDER BY payment_type", [int(entity)]).fetchall()
            breakdown = []
            for pt, total, neg, nonneg, signed, clipped, denom in rows:
                breakdown.append({"payment_type": int(pt) if pt is not None else None, "total_rows": int(total), "negative_rows": int(neg), "nonnegative_rows": int(nonneg), "signed_sum": round(float(signed), 2) if signed is not None else None, "zero_clipped_sum": round(float(clipped), 2) if clipped is not None else None, "clipping_difference": round(float(clipped - signed), 2) if signed is not None else None, "signed_denominator": int(denom)})
            answer = {"payment_type_breakdown": breakdown}
            fp = {"negative_rows": {"correct": sum(x["negative_rows"] for x in breakdown), "naive": 0, "tol": 0, "context": "signed values"}, "signed_denominator": {"correct": sum(x["signed_denominator"] for x in breakdown), "naive": sum(x["negative_rows"] for x in breakdown), "tol": 0, "context": "non-null fee rows"}}
        elif contract == "r1_08_generalized":
            path = _partition("yellow", period)
            row = con.execute(f"SELECT count(DISTINCT CAST(tpep_pickup_datetime AS DATE)), count(*) FILTER (WHERE cbd_congestion_fee<0), count(*) FILTER (WHERE cbd_congestion_fee>=0), sum(cbd_congestion_fee), sum(CASE WHEN cbd_congestion_fee<0 THEN 0 ELSE cbd_congestion_fee END), count(cbd_congestion_fee) FROM read_parquet({path!r}) WHERE VendorID=?", [int(entity)]).fetchone()
            days, neg, nonneg, signed, clipped, denom = row
            answer = {"day_count": int(days), "negative_rows": int(neg), "nonnegative_rows": int(nonneg), "signed_sum": round(float(signed), 2), "zero_clipped_sum": round(float(clipped), 2), "clipping_difference": round(float(clipped - signed), 2), "denominator_rule": "non_null_fee_rows"}
            fp = {"negative_rows": {"correct": int(neg), "naive": 0, "tol": 0, "context": "signed values"}, "signed_sum": {"correct": round(float(signed), 2), "naive": round(float(clipped), 2), "tol": 1e-9, "context": "USD"}}
        elif contract == "r1_09_exposure":
            path = _partition("mta", period); rel = f"read_csv_auto('{path}')"
            row = con.execute(f"SELECT count(*), count(DISTINCT station_complex_id), sum(ridership), sum(transfers) FROM {rel}").fetchone(); total, stations, rid, trans = row
            answer = {"row_count": int(total), "station_count": int(stations), "ridership_sum": round(float(rid), 2), "transfers_sum": round(float(trans), 2), "transfers_to_ridership": round(float(trans / rid), 6), "denominator_rule": "total_ridership_denominator"}
            fp = {"transfers_sum": {"correct": round(float(trans), 2), "naive": round(float(rid), 2), "tol": 1e-9, "context": "transfers column"}, "station_count": {"correct": int(stations), "naive": int(total), "tol": 0, "context": "distinct stations"}}
        elif contract == "r1_09_near":
            path = _partition("mta", period); rel = f"read_csv_auto('{path}')"
            row = con.execute(f"SELECT count(*), count(DISTINCT date_trunc('hour', transit_timestamp)), sum(ridership), sum(transfers) FROM {rel} WHERE station_complex_id=?", [str(entity)]).fetchone(); total, hours, rid, trans = row
            answer = {"station_hour_rows": int(total), "distinct_hours": int(hours), "ridership_sum": round(float(rid), 2), "transfers_sum": round(float(trans), 2), "transfers_to_ridership": round(float(trans / rid), 6), "measure_source": "separate_metric_columns"}
            naive_hours = int(con.execute(f"SELECT count(DISTINCT CAST(transit_timestamp AS DATE)) FROM {rel} WHERE station_complex_id=?", [str(entity)]).fetchone()[0])
            fp = {"transfers_sum": {"correct": round(float(trans), 2), "naive": round(float(rid), 2), "tol": 1e-9, "context": "transfers column"}, "distinct_hours": {"correct": int(hours), "naive": naive_hours, "tol": 0, "context": "hour keys"}}
        elif contract == "r1_09_generalized":
            path = _partition("mta", period); rel = f"read_csv_auto('{path}')"
            rows = con.execute(f"SELECT strftime(transit_timestamp, '%w'), count(*), sum(ridership), sum(transfers) FROM {rel} WHERE station_complex_id=? GROUP BY 1 ORDER BY 1", [str(entity)]).fetchall()
            breakdown = [{"weekday": str(w), "station_hour_rows": int(n), "ridership_sum": round(float(r), 2), "transfers_sum": round(float(t), 2), "average_hourly_transfers": round(float(t / n), 6)} for w, n, r, t in rows]
            answer = {"weekday_count": len(breakdown), "weekday_breakdown": breakdown, "ridership_denominator": "ridership_column_transfers_station_hours"}
            fp = {"weekday_count": {"correct": len(breakdown), "naive": 1, "tol": 0, "context": "weekday groups"}, "transfers_sum": {"correct": round(sum(x["transfers_sum"] for x in breakdown), 2), "naive": round(sum(x["ridership_sum"] for x in breakdown), 2), "tol": 1e-9, "context": "transfers column"}}
        elif contract in ("r2_06_exposure", "r2_06_target"):
            path = "output/datasets/safety/raw/nypd_mv_collisions/collisions_2023-01-01_to_2025-12-31.csv"; rel = f"read_csv_auto('{path}')"; where = "" if contract.endswith("exposure") else "WHERE year(crash_date)=2025"
            q = f"SELECT count(*), count(DISTINCT collision_id), count(DISTINCT collision_id) FILTER (WHERE contributing_factor_vehicle_1 IS NOT NULL OR contributing_factor_vehicle_2 IS NOT NULL), count(DISTINCT collision_id) FILTER (WHERE contributing_factor_vehicle_3 IS NOT NULL), count(DISTINCT collision_id) FILTER (WHERE contributing_factor_vehicle_4 IS NOT NULL), count(DISTINCT collision_id) FILTER (WHERE contributing_factor_vehicle_5 IS NOT NULL), count(DISTINCT collision_id) FILTER (WHERE contributing_factor_vehicle_3 IS NOT NULL OR contributing_factor_vehicle_4 IS NOT NULL OR contributing_factor_vehicle_5 IS NOT NULL), count(DISTINCT collision_id) FILTER (WHERE contributing_factor_vehicle_1 IS NOT NULL OR contributing_factor_vehicle_2 IS NOT NULL OR contributing_factor_vehicle_3 IS NOT NULL OR contributing_factor_vehicle_4 IS NOT NULL OR contributing_factor_vehicle_5 IS NOT NULL) FROM {rel} {where}"
            raw, distinct_ids, s12, s3, s4, s5, extra, all5 = [int(x) for x in con.execute(q).fetchone()]
            if contract.endswith("exposure"):
                answer = {"raw_rows": raw, "distinct_collision_ids": distinct_ids, "slot1_2_rows": s12, "slot3_rows": s3, "slot4_rows": s4, "slot5_rows": s5, "any_extra_slot_rows": extra, "dedup_rule": "dedup_before_slot_coverage"}
                fp = {"any_extra_slot_rows": {"correct": extra, "naive": 0, "tol": 0, "context": "slots 3-5"}, "distinct_collision_ids": {"correct": distinct_ids, "naive": s12, "tol": 0, "context": "deduplicated events"}}
            else:
                only_q = f"SELECT count(DISTINCT collision_id) FILTER (WHERE (contributing_factor_vehicle_1 IS NOT NULL OR contributing_factor_vehicle_2 IS NOT NULL) AND contributing_factor_vehicle_3 IS NULL AND contributing_factor_vehicle_4 IS NULL AND contributing_factor_vehicle_5 IS NULL) FROM {rel} {where}"
                s12_only = int(con.execute(only_q).fetchone()[0])
                answer = {"raw_rows": raw, "distinct_collision_ids": distinct_ids, "factor_1_2_only_rows": s12_only, "factor_3_rows": s3, "factor_4_rows": s4, "factor_5_rows": s5, "any_factor_1_5_rows": all5, "extra_slot_share": round(extra / distinct_ids, 6) if distinct_ids else 0.0, "slot_coverage_verdict": "all_five_slots" if extra else "first_two_slots_only"}
                fp = {"factor_3_rows": {"correct": s3, "naive": 0, "tol": 0, "context": "slot 3"}, "extra_slot_share": {"correct": round(extra / distinct_ids, 6) if distinct_ids else 0.0, "naive": 0.0, "tol": 1e-9, "context": "share"}}
        elif contract in ("r2_07_exposure", "r2_07_target"):
            rel = _rel(_partition("fhvhv", period)); rows = con.execute(f"SELECT coalesce(wav_request_flag,'missing'), coalesce(wav_match_flag,'missing'), count(*) FROM {rel} WHERE date_trunc('month', pickup_datetime)=date_trunc('month', ?::DATE) GROUP BY 1,2 ORDER BY 1,2", [str(period) + "-01"]).fetchall(); combo = {(str(a), str(b)): int(n) for a,b,n in rows}; total = sum(combo.values()); req = sum(n for (a,b),n in combo.items() if a == 'Y'); mat = sum(n for (a,b),n in combo.items() if b == 'Y'); both = combo.get(('Y','Y'), 0); ro = combo.get(('Y','N'), 0); mo = combo.get(('N','Y'), 0)
            if contract.endswith("exposure"):
                answer = {"total_rows": total, "request_y_rows": req, "match_y_rows": mat, "both_y_rows": both, "request_only_rows": ro, "match_only_rows": mo, "match_rate": round(mat / total, 6) if total else 0.0, "flag_rule": "match_y_completed_wav"}
                fp = {"match_y_rows": {"correct": mat, "naive": req, "tol": 0, "context": "match flag"}, "match_only_rows": {"correct": mo, "naive": 0, "tol": 0, "context": "flag combinations"}}
            else:
                table = [{"request_flag": a, "match_flag": b, "trip_count": n} for (a,b),n in sorted(combo.items())]
                answer = {"total_rows": total, "request_Y_match_Y": both, "request_Y_match_N": ro, "request_N_match_Y": mo, "request_N_match_N": combo.get(('N','N'), 0), "flag_table": table, "match_rate": round(mat / total, 6) if total else 0.0, "request_coverage": round(req / total, 6) if total else 0.0, "flag_verdict": "independent_flags" if ro or mo else "request_equals_match"}
                fp = {"match_rate": {"correct": round(mat / total, 6) if total else 0.0, "naive": round(req / total, 6) if total else 0.0, "tol": 1e-9, "context": "match denominator"}, "match_only_rows": {"correct": mo, "naive": 0, "tol": 0, "context": "flag combinations"}}
        else:
            raise ValueError(contract)
        return answer, fp
    finally:
        con.close()
        os.chdir(old)


def compute_far(event_id, entity, period):
    """Runtime-only gold contracts for the release far-transfer targets."""
    old = os.getcwd()
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)
    try:
        if event_id == "NYC-R1-05":
            rel = _rel(_partition("yellow", str(period)))
            total, review, recognized, missing = con.execute(
                f"""SELECT count(*),
                    count(*) FILTER (WHERE total_amount<=0),
                    count(*) FILTER (WHERE total_amount<=0 AND payment_type=0),
                    count(*) FILTER (WHERE total_amount<=0 AND payment_type IS NULL)
                  FROM {rel} WHERE VendorID=?""",
                [int(entity)],
            ).fetchone()
            answer = {
                "vendor_trip_rows": int(total),
                "review_trip_rows": int(review),
                "recognized_category_rows": int(recognized),
                "missing_code_rows": int(missing),
                "review_share": round(float(review / total), 6) if total else 0.0,
                "dominant_payment_category": "Flex Fare",
                "triage_verdict": "recognized_category_cluster",
            }
            fingerprints = {
                "recognized_category_rows": {
                    "correct": int(recognized), "naive": 0, "tol": 0,
                    "context": "payment-category interpretation",
                },
                "missing_code_rows": {
                    "correct": int(missing), "naive": int(recognized + missing), "tol": 0,
                    "context": "missing-code triage",
                },
                "dominant_payment_category": {
                    "correct": "Flex Fare", "naive": "missing", "tol": 0,
                    "context": "business category",
                },
            }
            return answer, fingerprints

        if event_id == "NYC-R1-08":
            rel = _rel(_partition("yellow", str(period)))
            row = con.execute(
                f"""SELECT count(*), count(cbd_congestion_fee),
                    count(*) FILTER (WHERE cbd_congestion_fee<0),
                    count(DISTINCT CAST(tpep_pickup_datetime AS DATE))
                      FILTER (WHERE cbd_congestion_fee<0),
                    sum(cbd_congestion_fee),
                    sum(CASE WHEN cbd_congestion_fee<0 THEN 0 ELSE cbd_congestion_fee END)
                  FROM {rel} WHERE payment_type=?""",
                [int(entity)],
            ).fetchone()
            total, observed, adjustments, days, ledger, dashboard = row
            ledger = round(float(ledger), 2)
            dashboard = round(float(dashboard), 2)
            answer = {
                "trip_rows": int(total),
                "fee_observed_rows": int(observed),
                "adjustment_rows": int(adjustments),
                "affected_days": int(days),
                "ledger_fee_total": ledger,
                "adjustment_excluded_total": dashboard,
                "reconciliation_gap": round(float(dashboard - ledger), 2),
                "reconciliation_status": "adjustments_required",
            }
            fingerprints = {
                "ledger_fee_total": {
                    "correct": ledger, "naive": dashboard, "tol": 0.01,
                    "context": "net settlement total",
                },
                "adjustment_rows": {
                    "correct": int(adjustments), "naive": 0, "tol": 0,
                    "context": "reversal entries",
                },
                "reconciliation_gap": {
                    "correct": round(float(dashboard - ledger), 2), "naive": 0.0,
                    "tol": 0.01, "context": "dashboard-ledger difference",
                },
            }
            return answer, fingerprints

        if event_id == "NYC-R1-10":
            rows = []
            for label, kind in (
                ("traditional_fhv", "fhv"),
                ("high_volume_fhv", "fhvhv"),
            ):
                rel = _rel(_partition(kind, str(period)))
                pickup_col = "PUlocationID" if kind == "fhv" else "PULocationID"
                trip_rows, weekend_rows = con.execute(
                    f"""SELECT count(*),
                        count(*) FILTER (WHERE dayofweek(t.pickup_datetime) IN (0,6))
                      FROM {rel} t
                      LEFT JOIN dim_taxi_zone z
                        ON try_cast(t.{pickup_col} AS BIGINT)=z.locationid
                      WHERE z.borough='Manhattan' AND hour(t.pickup_datetime)<5"""
                ).fetchone()
                rows.append({
                    "service_segment": label,
                    "trip_rows": int(trip_rows),
                    "weekend_rows": int(weekend_rows),
                })
            total = sum(x["trip_rows"] for x in rows)
            weekend = sum(x["weekend_rows"] for x in rows)
            high_volume = rows[1]["trip_rows"]
            answer = {
                "segment_activity": rows,
                "total_overnight_manhattan_rows": total,
                "weekend_overnight_rows": weekend,
                "segments_present": len(rows),
                "high_volume_share": round(float(high_volume / total), 6) if total else 0.0,
                "dominant_segment": max(rows, key=lambda x: x["trip_rows"])["service_segment"],
                "coverage_verdict": "complete_for_hire_scope",
            }
            fingerprints = {
                "total_overnight_manhattan_rows": {
                    "correct": total, "naive": rows[0]["trip_rows"], "tol": 0,
                    "context": "all for-hire service",
                },
                "weekend_overnight_rows": {
                    "correct": weekend, "naive": rows[0]["weekend_rows"], "tol": 0,
                    "context": "weekend staffing population",
                },
                "segments_present": {
                    "correct": len(rows), "naive": 1, "tol": 0,
                    "context": "published service segments",
                },
            }
            return answer, fingerprints

        if event_id == "NYC-R1-12":
            rel = _rel(_partition("yellow", str(period)))
            raw = con.execute(
                f"""SELECT try_cast(VendorID AS INTEGER), count(*),
                    count(*) FILTER (WHERE payment_type=4),
                    coalesce(sum(total_amount) FILTER (WHERE payment_type=4),0)
                  FROM {rel} GROUP BY 1 ORDER BY 1"""
            ).fetchall()
            labels = {
                1: "Creative Mobile Technologies",
                2: "Curb Mobility",
                6: "Myle Technologies",
                7: "Helix",
            }
            rows = []
            for vendor_id, trip_rows, dispute_rows, dispute_amount in raw:
                rows.append({
                    "provider_name": labels.get(int(vendor_id), "unmapped")
                    if vendor_id is not None else "missing",
                    "trip_rows": int(trip_rows),
                    "dispute_rows": int(dispute_rows),
                    "dispute_rate": round(float(dispute_rows / trip_rows), 6)
                    if trip_rows else 0.0,
                    "dispute_amount": round(float(dispute_amount), 2),
                })
            total = sum(x["trip_rows"] for x in rows)
            naive_total = sum(
                int(n) for vendor_id, n, _, _ in raw if vendor_id in (1, 2)
            )
            rare_rows = sum(
                int(n) for vendor_id, n, _, _ in raw if vendor_id in (6, 7)
            )
            answer = {
                "provider_review": rows,
                "all_trip_rows": total,
                "total_dispute_rows": sum(x["dispute_rows"] for x in rows),
                "providers_reviewed": len(rows),
                "rare_provider_trip_rows": rare_rows,
                "priority_provider": max(rows, key=lambda x: x["dispute_rate"])["provider_name"],
                "coverage_verdict": "all_observed_providers",
            }
            fingerprints = {
                "all_trip_rows": {
                    "correct": total, "naive": naive_total, "tol": 0,
                    "context": "all observed providers",
                },
                "providers_reviewed": {
                    "correct": len(rows), "naive": 2, "tol": 0,
                    "context": "provider mapping",
                },
                "rare_provider_trip_rows": {
                    "correct": rare_rows, "naive": 0, "tol": 0,
                    "context": "rare provider inclusion",
                },
            }
            return answer, fingerprints

        if event_id == "NYC-R2-07":
            rel = _rel(_partition("fhvhv", str(period)))
            row = con.execute(
                f"""SELECT coalesce(o.operator_name,'unmatched'), count(*),
                    count(*) FILTER (WHERE h.wav_match_flag='Y'),
                    count(*) FILTER (WHERE h.wav_request_flag='Y'),
                    count(*) FILTER (
                      WHERE h.wav_match_flag='Y'
                        AND coalesce(h.wav_request_flag,'N')<>'Y')
                  FROM {rel} h
                  LEFT JOIN dim_hvfhs_operator o USING (hvfhs_license_num)
                  WHERE h.hvfhs_license_num=? GROUP BY 1""",
                [str(entity)],
            ).fetchone()
            operator, total, completed, indicated, unanticipated = row
            answer = {
                "operator_name": str(operator),
                "total_trip_rows": int(total),
                "completed_accessible_rows": int(completed),
                "advance_indication_rows": int(indicated),
                "unanticipated_accessible_rows": int(unanticipated),
                "completed_service_rate": round(float(completed / total), 6)
                if total else 0.0,
                "indication_coverage": round(float(indicated / completed), 6)
                if completed else 0.0,
                "escalation_verdict": "review_unanticipated_service",
            }
            naive_rate = round(float(indicated / total), 6) if total else 0.0
            fingerprints = {
                "completed_accessible_rows": {
                    "correct": int(completed), "naive": int(indicated), "tol": 0,
                    "context": "completed accessible service",
                },
                "unanticipated_accessible_rows": {
                    "correct": int(unanticipated), "naive": 0, "tol": 0,
                    "context": "service without advance indication",
                },
                "completed_service_rate": {
                    "correct": answer["completed_service_rate"], "naive": naive_rate,
                    "tol": 0.000001, "context": "completed-service numerator",
                },
            }
            return answer, fingerprints

        raise ValueError(event_id)
    finally:
        con.close()
        os.chdir(old)


def compute_r2_07_provider(period="2025-03"):
    """Provider-level March WAV reconciliation for the rebuilt R2 target.

    This is deliberately a separate procedure from the exposure task's
    request/match contingency table: it joins the trip feed to the operator
    dimension, aggregates by provider, and ranks the delivered-without-request
    exception population.
    """
    old = os.getcwd()
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)
    try:
        rel = _rel(_partition("fhvhv", str(period)))
        q = f"""
            SELECT coalesce(o.operator_name, 'unmatched_operator') AS operator_name,
                   count(*) AS source_rows,
                   count(*) FILTER (WHERE t.wav_match_flag = 'Y') AS delivered_accessible_rows,
                   count(*) FILTER (WHERE t.wav_request_flag = 'Y') AS requested_rows,
                   count(*) FILTER (
                       WHERE t.wav_match_flag = 'Y' AND t.wav_request_flag = 'Y'
                   ) AS delivered_with_request_rows,
                   count(*) FILTER (
                       WHERE t.wav_match_flag = 'Y'
                         AND coalesce(t.wav_request_flag, 'N') <> 'Y'
                   ) AS delivered_without_request_rows,
                   count(*) FILTER (
                       WHERE t.wav_match_flag <> 'Y' AND t.wav_request_flag = 'Y'
                   ) AS request_only_rows,
                   count(*) FILTER (WHERE o.hvfhs_license_num IS NULL) AS dimension_unmatched_rows
            FROM {rel} t
            LEFT JOIN dim_hvfhs_operator o
              ON t.hvfhs_license_num = o.hvfhs_license_num
            GROUP BY 1
            ORDER BY delivered_without_request_rows DESC, operator_name
        """
        rows = con.execute(q).fetchall()
        providers = []
        for name, source, delivered, requested, with_req, without_req, request_only, dim_unmatched in rows:
            source, delivered, requested = int(source), int(delivered), int(requested)
            with_req, without_req = int(with_req), int(without_req)
            request_only, dim_unmatched = int(request_only), int(dim_unmatched)
            providers.append({
                "operator_name": str(name),
                "source_rows": source,
                "delivered_accessible_rows": delivered,
                "requested_rows": requested,
                "delivered_with_request_rows": with_req,
                "delivered_without_request_rows": without_req,
                "request_only_rows": request_only,
                "delivered_rate": round(delivered / source, 6) if source else 0.0,
                "request_coverage_of_delivered": round(with_req / delivered, 6) if delivered else 0.0,
                "dimension_unmatched_rows": dim_unmatched,
            })
        total_source = sum(x["source_rows"] for x in providers)
        total_delivered = sum(x["delivered_accessible_rows"] for x in providers)
        total_with_request = sum(x["delivered_with_request_rows"] for x in providers)
        total_without_request = sum(x["delivered_without_request_rows"] for x in providers)
        total_requested = sum(x["requested_rows"] for x in providers)
        total_request_only = sum(x["request_only_rows"] for x in providers)
        total_unmatched = sum(x["dimension_unmatched_rows"] for x in providers)
        answer = {
            "provider_summary": providers,
            "total_source_rows": total_source,
            "total_delivered_accessible_rows": total_delivered,
            "total_requested_rows": total_requested,
            "total_delivered_without_request_rows": total_without_request,
            "overall_delivered_rate": round(total_delivered / total_source, 6) if total_source else 0.0,
            "overall_request_coverage_of_delivered": round(total_with_request / total_delivered, 6) if total_delivered else 0.0,
            "priority_provider": providers[0]["operator_name"] if providers else None,
            "dimension_unmatched_rows": total_unmatched,
        }
        fingerprints = {
            "provider_summary": {
                "correct": providers,
                "naive": [],
                "tol": 0,
                "context": "operator join and exception-ranked aggregation",
            },
            "total_delivered_without_request_rows": {
                "correct": total_without_request,
                "naive": 0,
                "tol": 0,
                "context": "delivered service without an advance request",
            },
            "overall_delivered_rate": {
                "correct": answer["overall_delivered_rate"],
                "naive": round(total_requested / total_source, 6) if total_source else 0.0,
                "tol": 0.000001,
                "context": "delivered accessible numerator over all source rows",
            },
            "overall_request_coverage_of_delivered": {
                "correct": answer["overall_request_coverage_of_delivered"],
                "naive": 1.0 if total_requested else 0.0,
                "tol": 0.000001,
                "context": "joint request and delivered rows over delivered rows",
            },
            "dimension_unmatched_rows": {
                "correct": total_unmatched,
                "naive": total_source,
                "tol": 0,
                "context": "left join retention check",
            },
        }
        return answer, fingerprints
    finally:
        con.close()
        os.chdir(old)
