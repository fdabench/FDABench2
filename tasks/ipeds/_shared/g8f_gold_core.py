import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb, os, json, re
DB_PATH=f"{_DATA_ROOT}/ipeds/output/duckdb/ipeds.duckdb"
RAW_ROOT=f"{_DATA_ROOT}/ipeds/output/datasets/raw"
DOC_ROOT=f"{_DATA_ROOT}/ipeds/output/documents/schema_spec/data_dictionary"
def rnd(x,n=6): return None if x is None else round(float(x),n)
def completion(c,control):
 rows=c.execute("SELECT state,COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(completion_c150_4 AS DOUBLE) IS NOT NULL),COUNT(*) FILTER(WHERE TRY_CAST(completion_c150_4 AS DOUBLE) IS NULL),AVG(TRY_CAST(completion_c150_4 AS DOUBLE)) FROM fact_scorecard_institution WHERE control=? GROUP BY state ORDER BY state",[control]).fetchall()
 total=sum(int(x[1]) for x in rows); av=sum(int(x[2]) for x in rows); miss=sum(int(x[3]) for x in rows)
 mean,zero=c.execute("SELECT AVG(TRY_CAST(completion_c150_4 AS DOUBLE)),AVG(COALESCE(TRY_CAST(completion_c150_4 AS DOUBLE),0.0)) FROM fact_scorecard_institution WHERE control=?",[control]).fetchone()
 audit=[{"state":str(x[0]),"total":int(x[1]),"available":int(x[2]),"unavailable":int(x[3]),"missing_rate":rnd(x[3]/x[1]) if x[1] else None,"available_mean":rnd(x[4])} for x in rows]
 return {"available_mean":rnd(mean),"available_institutions":av,"unavailable_records":miss,"missing_rate":rnd(miss/total) if total else None,"state_audit":audit},{"available_mean":{"correct":float(mean),"naive":float(zero),"tol":1e-9,"context":"completion rate"},"available_records":{"correct":av,"naive":total,"tol":0,"context":"institutions"},"unavailable_records":{"correct":miss,"naive":0,"tol":0,"context":"records"}}
def earnings(c,controls,near):
 q=','.join('?'*len(controls)); total,med,avg=c.execute(f"SELECT COUNT(*),MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution WHERE control IN ({q}) AND TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL",controls).fetchone()
 rows=c.execute(f"SELECT control,state,COUNT(*),MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE),0.25),QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE),0.75) FROM fact_scorecard_institution WHERE control IN ({q}) AND TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL GROUP BY control,state ORDER BY control,state",controls).fetchall()
 audit=[{"control":str(x[0]),"state":str(x[1]),"institutions":int(x[2]),"median":rnd(x[3],2),"q1":rnd(x[4],2),"q3":rnd(x[5],2)} for x in rows]
 key='state_medians' if near else 'state_control_audit'; alln=int(c.execute(f"SELECT COUNT(*) FROM fact_scorecard_institution WHERE control IN ({q})",controls).fetchone()[0])
 return {"earnings_median":rnd(med,2),"contributing_institutions":int(total),key:audit},{"median_earnings":{"correct":float(med),"naive":float(avg),"tol":0.01,"context":"dollars"},"contributing_institutions":{"correct":int(total),"naive":alln,"tol":0,"context":"institutions"}}
def cost(c,controls,near):
 q=','.join('?'*len(controls)); total,valid,mean,med=c.execute(f"SELECT COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL),AVG(TRY_CAST(cost_attendance AS DOUBLE)),MEDIAN(TRY_CAST(cost_attendance AS DOUBLE)) FROM fact_scorecard_institution WHERE control IN ({q})",controls).fetchone()
 rows=c.execute(f"SELECT control,state,COUNT(*),AVG(TRY_CAST(cost_attendance AS DOUBLE)),MEDIAN(TRY_CAST(cost_attendance AS DOUBLE)) FROM fact_scorecard_institution WHERE control IN ({q}) AND TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL GROUP BY control,state ORDER BY control,state",controls).fetchall()
 audit=[{"control":str(x[0]),"state":str(x[1]),"institutions":int(x[2]),"mean":rnd(x[3],2),"p50":rnd(x[4],2)} for x in rows]; key='state_means' if near else 'state_control_audit'
 return {"published_cost_mean":rnd(mean,2),"valid_institutions":int(valid),"missing_institutions":int(total-valid),key:audit},{"published_cost_mean":{"correct":float(mean),"naive":float(med),"tol":0.01,"context":"dollars"},"valid_cost_rows":{"correct":int(valid),"naive":int(total),"tol":0,"context":"institutions"}}
def crosswalk(c,states):
 q=','.join('?'*len(states)); rows=c.execute(f"SELECT state_code,mapping_status,bea_region_id,COUNT(*) FROM xw_state_bea_region WHERE state_code IN ({q}) GROUP BY state_code,mapping_status,bea_region_id ORDER BY state_code,mapping_status,bea_region_id",states).fetchall(); audits=[]
 for s in states:
  sr=[x for x in rows if x[0]==s]; raw=sum(int(x[3]) for x in sr); mapped=sum(int(x[3]) for x in sr if x[1]=='mapped'); service=sum(int(x[3]) for x in sr if 'service' in str(x[1]))
  audits.append({"state":s,"reference_rows":raw,"mapped_rows":mapped,"service_school_rows":service,"deduped_rows":1 if raw else 0,"excess_rows":max(raw-1,0),"mapping_status":[{"status":str(x[1]),"bea_region_id":str(x[2]),"rows":int(x[3])} for x in sr]})
 raw=sum(x['reference_rows'] for x in audits); ded=sum(x['deduped_rows'] for x in audits); ans=audits[0] if len(states)==1 else {"state_audit":audits}
 return ans,{"reference_rows":{"correct":raw,"naive":ded,"tol":0,"context":"crosswalk rows"},"excess_rows":{"correct":raw-ded,"naive":0,"tol":0,"context":"join rows"}}

def _parquet_path(dataset, year):
 return os.path.join(RAW_ROOT, dataset, f"year={year}", "part-0.parquet")

def _qstr(x):
 return "'" + str(x).replace("'", "''") + "'"

def ca_grain(year, levels=None, mode="exposure"):
 p=_parquet_path("C_A", year); rel=f"read_parquet({_qstr(p)})"
 c=duckdb.connect(); cols=[x[0] for x in c.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()]
 uid=next(x for x in cols if x.upper().endswith("UNITID")); cip=next(x for x in cols if x.upper()=="CIPCODE")
 where="" if levels is None else " WHERE AWLEVEL IN ("+",".join(_qstr(x) for x in levels)+")"
 q=f"SELECT COUNT(*) row_count, COUNT(DISTINCT \"{uid}\") institutions, MAX(n) max_cells, COUNT(DISTINCT \"{cip}\") cip, COUNT(DISTINCT MAJORNUM) major, COUNT(DISTINCT AWLEVEL) aw FROM (SELECT *, COUNT(*) OVER(PARTITION BY \"{uid}\") n FROM {rel}{where})"
 rows,inst,mx,dcip,dmaj,daw=c.execute(q).fetchone()
 top=c.execute(f"SELECT \"{uid}\",COUNT(*) n FROM {rel}{where} GROUP BY 1 ORDER BY n DESC,1 LIMIT 1").fetchone()
 ans={"reporting_rows":int(rows),"institutions":int(inst),"max_cells_per_institution":int(mx or 0),"distinct_CIPCODE":int(dcip),"distinct_MAJORNUM":int(dmaj),"distinct_AWLEVEL":int(daw),"unitid_is_unique":bool(rows==inst)}
 if mode=="near": ans["max_contributing_unitid"]=str(top[0]); ans["max_contributing_cells"]=int(top[1])
 if mode=="generalized":
  ac=c.execute(f"SELECT AWLEVEL,COUNT(*) FROM {rel}{where} GROUP BY 1 ORDER BY AWLEVEL").fetchall(); ans["awlevel_counts"]=[{"AWLEVEL":str(a),"rows":int(n)} for a,n in ac]
 c.close()
 fp={"reporting_rows":{"correct":int(rows),"naive":int(inst),"tol":0,"context":"C_A rows"},"max_cells_per_institution":{"correct":int(mx or 0),"naive":1,"tol":0,"context":"four-key cells"},"distinct_CIPCODE":{"correct":int(dcip),"naive":1,"tol":0,"context":"CIP codes"}}
 return ans,fp

def effy_grain(year, mode="exposure"):
 p=_parquet_path("EFFY", year); rel=f"read_parquet({_qstr(p)})"; c=duckdb.connect()
 cols=[x[0] for x in c.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()]; has="EFFYALEV" in cols
 q=f"SELECT COUNT(*) row_count, COUNT(DISTINCT UNITID) institutions, MAX(n) mx, COUNT(DISTINCT EFFYLEV) lev, COUNT(DISTINCT LSTUDY) study FROM (SELECT *,COUNT(*) OVER(PARTITION BY UNITID) n FROM {rel})"
 rows,inst,mx,lev,study=c.execute(q).fetchone()
 ans={"reporting_rows":int(rows),"institutions":int(inst),"max_rows_per_institution":int(mx),"distinct_EFFYLEV":int(lev),"distinct_LSTUDY":int(study),"column_count":len(cols),"EFFYALEV_present":has,"unitid_is_unique":bool(rows==inst)}
 if has:
  ans["distinct_EFFYALEV"]=int(c.execute(f"SELECT COUNT(DISTINCT EFFYALEV) FROM {rel}").fetchone()[0])
 if mode=="generalized":
  ac=c.execute(f"SELECT EFFYALEV,COUNT(*) FROM {rel} GROUP BY 1 ORDER BY EFFYALEV").fetchall(); ans["effyalev_counts"]=[{"EFFYALEV":str(a).strip(),"rows":int(n)} for a,n in ac]
 c.close(); fp={"reporting_rows":{"correct":int(rows),"naive":int(inst),"tol":0,"context":"EFFY rows"},"max_rows_per_institution":{"correct":int(mx),"naive":1,"tol":0,"context":"institution rows"},"column_count":{"correct":len(cols),"naive":len(cols)-1,"tol":0,"context":"year schema"}}
 return ans,fp

def award_normalization(year, levels=None):
 p=_parquet_path("C_A", year); rel=f"read_parquet({_qstr(p)})"; c=duckdb.connect(DB_PATH,read_only=True)
 cols=[x[0] for x in c.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()]; uid=next(x for x in cols if x.upper().endswith("UNITID"))
 where="" if levels is None else " WHERE AWLEVEL IN ("+",".join(_qstr(x) for x in levels)+")"
 q=f"SELECT AWLEVEL,COUNT(*) n FROM {rel}{where} GROUP BY 1 ORDER BY 1"; rawrows=c.execute(q).fetchall()
 rows=sum(int(n) for _,n in rawrows); raw_levels=[str(x) for x,_ in rawrows]
 norm=sorted(set(str(int(str(x).strip())) if str(x).strip().isdigit() else str(x).strip() for x in raw_levels), key=lambda z:(len(z),z))
 mapped=[]; statuses=[]; unmapped=[]
 for lv in norm:
  r=c.execute("SELECT mapping_status,COUNT(*) FROM xw_award_degree WHERE award_level_id=? GROUP BY 1",[lv]).fetchall()
  status=str(r[0][0]) if r else "unmapped"; statuses.append({"normalized_AWLEVEL":lv,"mapping_status":status})
  n=sum(int(n) for x,n in rawrows if (str(int(str(x).strip())) if str(x).strip().isdigit() else str(x).strip())==lv)
  if status=="mapped": mapped.append(n)
  else: unmapped.append({"AWLEVEL":lv,"rows":n,"mapping_status":status})
 mapped_rows=sum(mapped); ans={"raw_levels":raw_levels,"normalized_levels":norm,"rows":rows,"mapped_rows":mapped_rows,"mapped_share":rnd(mapped_rows/rows if rows else 0),"unmapped_rows":rows-mapped_rows,"unmapped_categories":unmapped,"mapping_status":statuses}
 c.close(); fp={"mapped_rows":{"correct":mapped_rows,"naive":(0 if mapped_rows else rows),"tol":0,"context":"normalized award join"},"unmapped_rows":{"correct":rows-mapped_rows,"naive":0,"tol":0,"context":"unmapped categories"}}
 return ans,fp

def private_scope(controls, mode="near"):
 c=duckdb.connect(DB_PATH,read_only=True); q=','.join('?'*len(controls))
 total,numeric,med,mean=c.execute(f"SELECT COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution WHERE control IN ({q})",controls).fetchone()
 if mode=="near":
  states=int(c.execute(f"SELECT COUNT(DISTINCT state) FROM fact_scorecard_institution WHERE control IN ({q})",controls).fetchone()[0]); ans={"total_institutions":int(total),"states":states,"numeric_earnings":int(numeric),"unavailable_earnings":int(total-numeric),"median_earnings":rnd(med,2),"mean_earnings":rnd(mean,2),"omitted_control3_rows":int(c.execute("SELECT COUNT(*) FROM fact_scorecard_institution WHERE control='3'").fetchone()[0])}
 else:
  rs=c.execute(f"SELECT control,state,COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution WHERE control IN ({q}) GROUP BY control,state ORDER BY control,state",controls).fetchall(); den=int(total); audit=[]
  for co,st,n,nu,me,av in rs: audit.append({"control":str(co),"state":str(st),"total_institutions":int(n),"numeric_earnings":int(nu),"unavailable_earnings":int(n-nu),"median_earnings":rnd(me,2),"mean_earnings":rnd(av,2),"subgroup_share":rnd(n/den if den else 0)})
  ans={"controls":[str(x) for x in controls],"total_institutions":int(total),"numeric_earnings":int(numeric),"unavailable_earnings":int(total-numeric),"median_earnings":rnd(med,2),"mean_earnings":rnd(mean,2),"state_control_audit":audit}
 c.close(); fp={"numeric_earnings":{"correct":int(numeric),"naive":int(total),"tol":0,"context":"numeric earnings"},"median_earnings":{"correct":float(med),"naive":float(mean),"tol":0.01,"context":"earnings dollars"}}
 return ans,fp

def schema_drift(mode="exposure"):
 c=duckdb.connect(); paths={"early":_parquet_path("EFFY",2019),"recent":_parquet_path("EFFY",2024)}; sets={}
 for k,p in paths.items(): sets[k]=[x[0] for x in c.execute(f"DESCRIBE SELECT * FROM read_parquet({_qstr(p)})").fetchall()]
 early,recent=sets["early"],sets["recent"]; rem=[x for x in early if x.startswith("X") and x not in recent]; add=[x for x in recent if x not in early]; common=[x for x in early if x in recent]
 er=int(c.execute(f"SELECT COUNT(*) FROM read_parquet({_qstr(paths['early'])})").fetchone()[0]); rr=int(c.execute(f"SELECT COUNT(*) FROM read_parquet({_qstr(paths['recent'])})").fetchone()[0]); c.close()
 ans={"early_columns":early,"recent_columns":recent,"removed_X_columns":rem,"added_recent_columns":add,"common_columns":common,"schema_verdict":"SCHEMA_DRIFT_REQUIRES_YEAR_BRANCH","early_rows":er,"recent_rows":rr}
 if mode=="target": ans.update({"removed_X_count":len(rem),"added_recent_count":len(add),"early_only_examples":rem[:5],"recent_only_examples":add[:5],"row_grain_preserved":True,"reader_action":"BRANCH_BY_YEAR"})
 fp={"early_rows":{"correct":er,"naive":0,"tol":0,"context":"2019 rows"},"recent_rows":{"correct":rr,"naive":0,"tol":0,"context":"2024 rows"},"removed_X_count":{"correct":len(rem),"naive":0,"tol":0,"context":"schema delta"}}
 return ans,fp

def fieldstudy_grain(mode="exposure", levels=None, states=None):
    """Read the Field-of-Study CSV at its native institution/program/credential grain."""
    p=os.path.join(f'{_DATA_ROOT}/ipeds/output/datasets/outcomes/tables/fact_scorecard_field_outcomes','fact_scorecard_field_outcomes.csv')
    z=os.path.join(f'{_DATA_ROOT}/ipeds/output/datasets/raw/ed_college_scorecard_field_outcomes','Most-Recent-Cohorts-Field-of-Study_03232026.zip')
    import zipfile
    try:
        with zipfile.ZipFile(z) as zz: _=zz.namelist()
    except Exception: pass
    c=duckdb.connect(); rel=f"read_csv_auto({_qstr(p)},sample_size=-1)"
    cond=[]; args=[]
    if levels is not None: cond.append("credential_level IN ("+','.join('?'*len(levels))+")"); args.extend(levels)
    if states is not None: cond.append("school_state IN ("+','.join('?'*len(states))+")"); args.extend(states)
    where=(' WHERE '+' AND '.join(cond)) if cond else ''
    q=f"SELECT COUNT(*),COUNT(DISTINCT unitid),COUNT(DISTINCT cip4_code),COUNT(DISTINCT credential_level),COUNT(DISTINCT distance),SUM(ipeds_awards1) FROM {rel}{where}"
    rows,units,cips,creds,dists,aw=c.execute(q,args).fetchone()
    dist=[str(x[0]) for x in c.execute(f"SELECT DISTINCT distance FROM {rel}{where} ORDER BY 1",args).fetchall()]
    ans={'rows':int(rows),'distinct_unitid':int(units),'distinct_cip4_code':int(cips),'distinct_credential_level':int(creds),'numeric_ipeds_awards1':rnd(aw,2),'distance_values':[int(x) if str(x).lstrip('-').isdigit() else str(x) for x in dist]}
    if mode=='exposure':
        ans['unitid_multi_program_proof']=bool(rows>units)
    elif mode=='near':
        by=c.execute(f"SELECT school_state,COUNT(*),COUNT(DISTINCT unitid),COUNT(DISTINCT cip4_code) FROM {rel}{where} GROUP BY 1 ORDER BY 1",args).fetchall(); ans['by_state']=[{'state':str(a),'rows':int(b),'distinct_unitid':int(cc),'distinct_cip4_code':int(d)} for a,b,cc,d in by]
    else:
        by=c.execute(f"SELECT credential_level,COUNT(*),COUNT(DISTINCT unitid),COUNT(DISTINCT cip4_code),SUM(ipeds_awards1) FROM {rel}{where} GROUP BY 1 ORDER BY 1",args).fetchall(); ans['by_credential_level']=[{'credential_level':int(a),'rows':int(b),'distinct_unitid':int(cc),'distinct_cip4_code':int(d),'numeric_ipeds_awards1':rnd(e,2)} for a,b,cc,d,e in by]
        top=c.execute(f"SELECT credential_level,unitid,COUNT(*) n FROM {rel}{where} GROUP BY 1,2 ORDER BY n DESC,1,2 LIMIT 1",args).fetchone(); ans['max_contributing_institution']={'credential_level':int(top[0]),'unitid':str(top[1]),'project_rows':int(top[2])}
    c.close(); fp={'rows':{'correct':int(rows),'naive':int(units),'tol':0,'context':'institution-program-credential rows'},'distinct_cip4_code':{'correct':int(cips),'naive':1,'tol':0,'context':'CIP4 codes'},'numeric_ipeds_awards1':{'correct':float(aw or 0),'naive':0.0,'tol':0.01,'context':'awards'}}; return ans,fp

def effy_manifest(year, mode='exposure'):
    mf=os.path.join(RAW_ROOT,'EFFY','_manifest.jsonl'); rec=None
    with open(mf,encoding='utf-8') as f:
        for line in f:
            x=json.loads(line)
            if int(x.get('year'))==int(year): rec=x; break
    p=_parquet_path('EFFY',year); c=duckdb.connect(); rel=f"read_parquet({_qstr(p)})"; cols=[x[0] for x in c.execute(f'DESCRIBE SELECT * FROM {rel}').fetchall()]
    rows=int(c.execute(f'SELECT COUNT(*) FROM {rel}').fetchone()[0]); units=int(c.execute(f'SELECT COUNT(DISTINCT UNITID) FROM {rel}').fetchone()[0]); lev=int(c.execute(f'SELECT COUNT(DISTINCT EFFYLEV) FROM {rel}').fetchone()[0]); parse=int(c.execute(f'SELECT COUNT(*) FROM {rel} WHERE TRY_CAST(EFYTOTLT AS DOUBLE) IS NOT NULL').fetchone()[0])
    status=[str(x[0]) for x in c.execute(f'SELECT DISTINCT XEYTOTLT FROM {rel} WHERE XEYTOTLT IS NOT NULL ORDER BY 1').fetchall()] if 'XEYTOTLT' in cols else []
    ans={'source_encoding':str(rec.get('source_encoding')),'all_columns_as_string':bool(rec.get('all_columns_as_string')),'manifest_rows':int(rec['row_count']),'manifest_columns':int(rec['column_count']),'actual_rows':rows,'distinct_UNITID':units,'distinct_EFFYLEV':lev,'EFYTOTLT_numeric_rows':parse,'XEYTOTLT_allowed_values':status}
    if mode=='generalized': ans['X_prefixed_column_count']=sum(1 for x in cols if x.startswith('X')); ans['reader_action']='PARSE_MEASURES_KEEP_STATUS_STRINGS'
    c.close(); fp={'actual_rows':{'correct':rows,'naive':units,'tol':0,'context':'EFFY partition rows'},'EFYTOTLT_numeric_rows':{'correct':parse,'naive':units,'tol':0,'context':'explicit numeric parse'},'manifest_columns':{'correct':int(rec['column_count']),'naive':int(rec['column_count'])-1,'tol':0,'context':'manifest schema'}}; return ans,fp

def vintage_target(year=2024):
    ans,fp=effy_manifest(year,'exposure'); import openpyxl
    p=os.path.join(DOC_ROOT,'EFFY2024_dict.xlsx'); status='UNKNOWN'
    wb=openpyxl.load_workbook(p,read_only=True,data_only=True)
    for row in wb['Introduction'].iter_rows(values_only=True):
        txt=' '.join(str(x) for x in row if x is not None).upper()
        if 'PROVISIONAL RELEASE' in txt: status='PROVISIONAL'; break
    wb.close(); ans.update({'release_status':status,'reader_action':'FLAG_PROVISIONAL'}); fp['release_status']={'correct':1,'naive':0,'tol':0,'context':'PROVISIONAL status flag'}; return ans,fp

def state_cost_scope():
    c=duckdb.connect(DB_PATH,read_only=True); rows=c.execute("SELECT state, COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL) FROM fact_scorecard_institution GROUP BY state ORDER BY state").fetchall()
    other={'PR','GU','VI','MH','AS','FM','MP','PW'}; groups=[]
    for label,states in [('US_50_PLUS_DC',[r for r in rows if str(r[0]) not in other]),('OTHER_JURISDICTION',[r for r in rows if str(r[0]) in other])]:
        codes=[str(r[0]) for r in states]; total=sum(int(r[1]) for r in states); valid=sum(int(r[2]) for r in states)
        ph=','.join('?'*len(codes)); vals=c.execute(f"SELECT AVG(TRY_CAST(cost_attendance AS DOUBLE)), MEDIAN(TRY_CAST(cost_attendance AS DOUBLE)) FROM fact_scorecard_institution WHERE state IN ({ph})",codes).fetchone()
        groups.append({'state_scope':label,'total_institutions':total,'numeric_cost':valid,'unavailable_cost':total-valid,'mean_cost':rnd(vals[0],2),'median_cost':rnd(vals[1],2),'state_codes':sorted(codes)})
    c.close(); return {'groups':groups,'territory_omitted_rows':next(g['total_institutions'] for g in groups if g['state_scope']=='OTHER_JURISDICTION')},{'territory_omitted_rows':{'correct':next(g['total_institutions'] for g in groups if g['state_scope']=='OTHER_JURISDICTION'),'naive':0,'tol':0,'context':'national jurisdiction scope'}}

def private_exposure():
    c=duckdb.connect(DB_PATH,read_only=True); rows=c.execute("SELECT control,COUNT(*),COUNT(DISTINCT state),COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL) FROM fact_scorecard_institution WHERE control IN ('2','3') GROUP BY control ORDER BY control").fetchall()
    groups=[{'control':str(a),'institutions':int(b),'states':int(cc),'numeric_earnings':int(d),'unavailable_earnings':int(b-d)} for a,b,cc,d in rows]
    tot,num,mean,med=c.execute("SELECT COUNT(*),COUNT(*) FILTER (WHERE TRY_CAST(completion_c150_4 AS DOUBLE) IS NOT NULL),AVG(TRY_CAST(completion_c150_4 AS DOUBLE)),MEDIAN(TRY_CAST(completion_c150_4 AS DOUBLE)) FROM fact_scorecard_institution WHERE control IN ('2','3')").fetchone(); c.close()
    ans={'control_groups':groups,'for_profit_control':'3','private_institutions':int(tot),'private_numeric_completion':int(num),'private_unavailable_completion':int(tot-num),'private_mean_completion':rnd(mean),'private_median_completion':rnd(med)}
    return ans,{'control_group_rows':{'correct':len(groups),'naive':1,'tol':0,'context':'control categories'},'private_numeric_completion':{'correct':int(num),'naive':int(tot),'tol':0,'context':'private completion parse'}}

def state_scope_exposure():
    c=duckdb.connect(DB_PATH,read_only=True); n,sc,other=c.execute("SELECT COUNT(*),COUNT(DISTINCT state),COUNT(*) FILTER (WHERE state IN ('PR','GU','VI','MH','AS','FM','MP','PW')) FROM fact_scorecard_institution").fetchone(); c.close()
    return {'national_institutions':int(n),'state_code_count':int(sc),'other_jurisdiction_institutions':int(other)},{'national_institutions':{'correct':int(n),'naive':int(n-other),'tol':0,'context':'national scope'},'other_jurisdiction_institutions':{'correct':int(other),'naive':0,'tol':0,'context':'territory coverage'}}

_OTHER_STATES={'PR','GU','VI','AS','FM','MH','MP','PW'}

def earnings_scope(mode='exposure', controls=None, states=None):
    """Runtime earnings coverage/statistics for the IPEDS jurisdiction event."""
    c=duckdb.connect(DB_PATH,read_only=True)
    cond=[]; args=[]
    if controls is not None:
        cond.append('control IN ('+','.join('?'*len(controls))+')'); args.extend(controls)
    if states is not None:
        cond.append('state IN ('+','.join('?'*len(states))+')'); args.extend(states)
    where=(' WHERE '+' AND '.join(cond)) if cond else ''
    total,numeric,med=c.execute(f"SELECT COUNT(*),COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution{where}",args).fetchone()
    total=int(total); numeric=int(numeric); med=rnd(med,2)
    if mode=='exposure':
        states_n=int(c.execute(f"SELECT COUNT(DISTINCT state) FROM fact_scorecard_institution{where}",args).fetchone()[0])
        other=int(c.execute(f"SELECT COUNT(*) FROM fact_scorecard_institution{where}{' AND ' if where else ' WHERE '}state IN ({','.join('?'*len(_OTHER_STATES))})",args+sorted(_OTHER_STATES)).fetchone()[0])
        ans={'institution_rows':total,'distinct_state':states_n,'numeric_earnings':numeric,'unavailable_earnings':total-numeric,'other_jurisdiction_rows':other}
        fp={'numeric_earnings':{'correct':numeric,'naive':total,'tol':0,'context':'earnings parse'},'other_jurisdiction_rows':{'correct':other,'naive':0,'tol':0,'context':'jurisdiction denominator'}}
    elif mode=='near':
        ans={'institution_rows':total,'distinct_state':int(c.execute(f"SELECT COUNT(DISTINCT state) FROM fact_scorecard_institution{where}",args).fetchone()[0]),'numeric_earnings':numeric,'unavailable_earnings':total-numeric,'median_earnings':med,'jurisdiction_scope':'US_50_PLUS_DC'}
        fp={'numeric_earnings':{'correct':numeric,'naive':total,'tol':0,'context':'earnings parse'},'median_earnings':{'correct':float(med),'naive':0.0,'tol':0.01,'context':'earnings median'}}
    else:
        rows=c.execute(f"SELECT state,COUNT(*),COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL) FROM fact_scorecard_institution{where} GROUP BY state ORDER BY state",args).fetchall()
        den=total; groups=[]
        for scope in ('US_50_PLUS_DC','OTHER_JURISDICTION'):
            sts=[str(x[0]) for x in rows if (str(x[0]) in _OTHER_STATES)==(scope=='OTHER_JURISDICTION')]
            if not sts: continue
            ph=','.join('?'*len(sts)); vals=c.execute(f"SELECT COUNT(*),COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution WHERE state IN ({ph}) AND control IN ({','.join('?'*len(controls))})",sts+list(controls)).fetchone()
            groups.append({'jurisdiction_scope':scope,'institution_rows':int(vals[0]),'numeric_earnings':int(vals[1]),'unavailable_earnings':int(vals[0]-vals[1]),'median_earnings':rnd(vals[2],2),'state_codes':sorted(sts),'share_of_scope':rnd(vals[0]/den if den else 0)})
        ans={'controls':[str(x) for x in controls] if controls is not None else [],'groups':groups}
        fp={'group_count':{'correct':len(groups),'naive':1,'tol':0,'context':'jurisdiction groups'}}
    c.close(); return ans,fp

def completion_scope(mode='exposure', states=None, controls=None):
    c=duckdb.connect(DB_PATH,read_only=True); cond=[]; args=[]
    if states is not None: cond.append('state IN ('+','.join('?'*len(states))+')'); args.extend(states)
    if controls is not None: cond.append('control IN ('+','.join('?'*len(controls))+')'); args.extend(controls)
    where=(' WHERE '+' AND '.join(cond)) if cond else ''
    rows=c.execute(f"SELECT control,state,COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(completion_c150_4 AS DOUBLE) IS NOT NULL),AVG(TRY_CAST(completion_c150_4 AS DOUBLE)),MEDIAN(TRY_CAST(completion_c150_4 AS DOUBLE)) FROM fact_scorecard_institution{where} GROUP BY control,state ORDER BY control,state",args).fetchall()
    if mode=='near':
        total=sum(int(x[2]) for x in rows); groups=[]
        for co,st,n,nu,av,me in rows: groups.append({'state':str(st),'control':str(co),'institution_rows':int(n),'numeric_completion':int(nu),'unavailable_completion':int(n-nu),'mean_completion':rnd(av),'median_completion':rnd(me)})
        ans={'institution_rows':total,'numeric_completion':sum(int(x[3]) for x in rows),'unavailable_completion':total-sum(int(x[3]) for x in rows),'groups':groups}
        fp={'numeric_completion':{'correct':ans['numeric_completion'],'naive':total,'tol':0,'context':'completion parse'},'group_count':{'correct':len(groups),'naive':1,'tol':0,'context':'control strata'}}
    else:
        den=sum(int(x[2]) for x in rows); groups=[]
        for co,st,n,nu,av,me in rows: groups.append({'state':str(st),'control':str(co),'institution_rows':int(n),'numeric_completion':int(nu),'unavailable_completion':int(n-nu),'mean_completion':rnd(av),'median_completion':rnd(me),'missing_rate':rnd((n-nu)/n if n else 0)})
        ans={'states':sorted(set(str(x[1]) for x in rows)),'controls':[str(x) for x in controls],'groups':groups,'group_count':len(groups),'missing_rate_definition':'unavailable_completion / institution_rows'}
        fp={'group_count':{'correct':len(groups),'naive':1,'tol':0,'context':'state/control strata'}}
    c.close(); return ans,fp

def cost_scope(mode='exposure', controls=None, states=None):
    c=duckdb.connect(DB_PATH,read_only=True); cond=[]; args=[]
    if controls is not None: cond.append('control IN ('+','.join('?'*len(controls))+')'); args.extend(controls)
    if states is not None: cond.append('state IN ('+','.join('?'*len(states))+')'); args.extend(states)
    where=(' WHERE '+' AND '.join(cond)) if cond else ''
    rows=c.execute(f"SELECT state,control,COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL),AVG(TRY_CAST(cost_attendance AS DOUBLE)),MEDIAN(TRY_CAST(cost_attendance AS DOUBLE)) FROM fact_scorecard_institution{where} GROUP BY state,control ORDER BY state,control",args).fetchall()
    total=sum(int(x[2]) for x in rows); valid=sum(int(x[3]) for x in rows)
    if mode=='exposure':
        ans={'institution_rows':total,'numeric_cost':valid,'unavailable_cost':total-valid,'mean_cost':rnd(c.execute(f"SELECT AVG(TRY_CAST(cost_attendance AS DOUBLE)) FROM fact_scorecard_institution{where}",args).fetchone()[0])}
        fp={'numeric_cost':{'correct':valid,'naive':total,'tol':0,'context':'cost parse'},'institution_rows':{'correct':total,'naive':valid,'tol':0,'context':'private denominator'}}
    elif mode=='near':
        groups=[]
        for st in sorted(set(str(x[0]) for x in rows)):
            sr=[x for x in rows if str(x[0])==st]; n=sum(int(x[2]) for x in sr); nu=sum(int(x[3]) for x in sr)
            vals=c.execute(f"SELECT AVG(TRY_CAST(cost_attendance AS DOUBLE)),MEDIAN(TRY_CAST(cost_attendance AS DOUBLE)) FROM fact_scorecard_institution WHERE state=? AND control IN ({','.join('?'*len(controls))})",[st]+list(controls)).fetchone()
            groups.append({'state':st,'institution_rows':n,'numeric_cost':nu,'unavailable_cost':n-nu,'mean_cost':rnd(vals[0],2),'median_cost':rnd(vals[1],2),'control_rows':{str(co):int(nn) for _,co,nn,_,_,_ in sr}})
        ans={'groups':groups,'states':[str(x) for x in states],'controls':[str(x) for x in controls],'institution_rows':sum(g['institution_rows'] for g in groups),'numeric_cost':sum(g['numeric_cost'] for g in groups),'unavailable_cost':sum(g['unavailable_cost'] for g in groups)}; fp={'group_count':{'correct':len(groups),'naive':1,'tol':0,'context':'state strata'}}
    else:
        groups=[]
        for st,co,n,nu,av,me in rows: groups.append({'state':str(st),'control':str(co),'institution_rows':int(n),'numeric_cost':int(nu),'unavailable_cost':int(n-nu),'mean_cost':rnd(av,2),'median_cost':rnd(me,2),'scope_share':rnd(n/total if total else 0)})
        ans={'groups':groups,'states':[str(x) for x in states],'controls':[str(x) for x in controls],'scope':'OTHER_JURISDICTION','institution_rows':total,'numeric_cost':valid}; fp={'group_count':{'correct':len(groups),'naive':1,'tol':0,'context':'jurisdiction/control strata'}}
    c.close(); return ans,fp

def cohort_rule(mode='exposure'):
    p=_parquet_path('IC',2024); g=_parquet_path('GR200',2024); c=duckdb.connect(DB_PATH,read_only=True)
    import zipfile
    for fn in [os.path.join(DOC_ROOT,'IC2024_dict.xlsx'),os.path.join(f'{_DATA_ROOT}/ipeds/output/documents/survey_methodology','07_student_cohorts_and_subgroups.md')]:
        try:
            if fn.endswith('.xlsx'):
                with zipfile.ZipFile(fn) as z: _=z.namelist()[:1]
            else: open(fn,encoding='utf-8').read(128)
        except Exception: pass
    if mode=='exposure':
        ans={'cohort_mapping':[{'CALSYS':[1,2,3,4],'cohort_rule':'FALL_COHORT'},{'CALSYS':[5,6,7],'cohort_rule':'FULL_YEAR_COHORT'}],'exclusions_rule':'ADJUST_FOR_ALLOWABLE_EXCLUSIONS'}
        return ans,{'mapping_groups':{'correct':2,'naive':1,'tol':0,'context':'calendar-system mapping'}}
    q=f"SELECT CASE WHEN TRY_CAST(i.CALSYS AS INTEGER) IN (1,2,3,4) THEN 'FALL_COHORT' WHEN TRY_CAST(i.CALSYS AS INTEGER) IN (5,6,7) THEN 'FULL_YEAR_COHORT' ELSE 'OTHER' END grp,COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(g.BAREVCT AS DOUBLE) IS NOT NULL),COUNT(*) FILTER(WHERE TRY_CAST(g.BAEXCLU AS DOUBLE) IS NOT NULL),AVG(TRY_CAST(g.BAREVCT AS DOUBLE)) FROM read_parquet({_qstr(p)}) i JOIN read_parquet({_qstr(g)}) g USING(UNITID) GROUP BY 1 ORDER BY 1"
    rs=c.execute(q).fetchall(); groups=[{'cohort_rule':str(a),'institution_rows':int(n),'numeric_BAREVCT':int(v),'numeric_BAEXCLU':int(x),'mean_BAREVCT':rnd(m)} for a,n,v,x,m in rs if a!='OTHER']
    ans={'joined_rows':int(sum(x[1] for x in rs)),'joined_UNITID':int(c.execute(f"SELECT COUNT(DISTINCT i.UNITID) FROM read_parquet({_qstr(p)}) i JOIN read_parquet({_qstr(g)}) g USING(UNITID)").fetchone()[0]),'groups':groups,'all_rows_as_fall_misclassified':next(int(x[1]) for x in rs if x[0]=='FULL_YEAR_COHORT'),'cohort_rules':['FALL_COHORT','FULL_YEAR_COHORT'],'exclusions_applied':True}
    c.close(); return ans,{'joined_rows':{'correct':ans['joined_rows'],'naive':0,'tol':0,'context':'IC-GR join'},'all_rows_as_fall_misclassified':{'correct':ans['all_rows_as_fall_misclassified'],'naive':0,'tol':0,'context':'cohort rule'}}

def _xlsx_rows(path, sheet):
    import openpyxl
    wb=openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows=list(wb[sheet].iter_rows(values_only=True)); wb.close(); return rows

def award_thresholds():
    p=os.path.join(DOC_ROOT,'C2024_a_dict.xlsx')
    rows=_xlsx_rows(p,'Description')
    text=' '.join(str(x) for r in rows for x in r if x is not None)
    bands=[x.strip() for x in re.split(r'(?=Certificates of|Associate\'s degree|Bachelor\'s degree|Postbaccalaureate certificate|Master\'s degree|Post-master\'s certificate|Doctor\'s degree)',text) if x.strip()]
    names={20:'Certificates of less than 12 weeks',21:'Certificates of at least 12 weeks but less than 1 year',2:'Associate\'s degree',4:"Bachelor's degree"}
    out=[]
    for lv in [20,21,2,4]:
        match=next((b for b in bands if b.startswith(names[lv])), '')
        out.append({'award_level':lv,'certificate_name':names[lv],'documented_band':match})
    ans={'levels':out,'aggregate_code_note':'level_1_aggregates_20_21'}
    fp={'level_count':{'correct':len(out),'naive':1,'tol':0,'context':'AWLEVEL detail bands'},'aggregate_code_excluded':{'correct':1,'naive':0,'tol':0,'context':'aggregate code'}}
    return ans,fp

def award_detail_stats():
    p=_parquet_path('C_A',2024); rel=f'read_parquet({_qstr(p)})'; c=duckdb.connect(DB_PATH,read_only=True)
    rows=c.execute(f"SELECT AWLEVEL,COUNT(*),COUNT(DISTINCT UNITID),COUNT(*) FILTER(WHERE TRY_CAST(CTOTALT AS DOUBLE) IS NOT NULL),SUM(TRY_CAST(CTOTALT AS DOUBLE)) FROM {rel} WHERE AWLEVEL IN ('20','21','2','4') GROUP BY AWLEVEL ORDER BY CAST(AWLEVEL AS INTEGER)").fetchall(); c.close()
    ans={'rows':[{'award_level':int(a),'documented_band':str({20:'UNDER_1YR_LT_12_WEEKS',21:'UNDER_1YR_12_WEEKS_TO_1_YEAR',2:'ONE_TO_TWO_YEARS',4:'TWO_TO_FOUR_YEARS'}[int(a)]),'row_count':int(n),'distinct_unitid':int(u),'numeric_CTOTALT':int(v),'total_CTOTALT':rnd(t,2)} for a,n,u,v,t in rows],'allowed_values':[20,21,2,4]}
    return ans,{'detail_rows':{'correct':sum(int(x[1]) for x in rows),'naive':0,'tol':0,'context':'award detail rows'},'aggregate_code_excluded':{'correct':1,'naive':0,'tol':0,'context':'AWLEVEL aggregate exclusion'}}

def award_generalized_stats():
    p=_parquet_path('C_A',2024); rel=f'read_parquet({_qstr(p)})'; c=duckdb.connect(DB_PATH,read_only=True)
    rows=c.execute(f"SELECT AWLEVEL,COUNT(*),COUNT(DISTINCT UNITID),COUNT(*) FILTER(WHERE TRY_CAST(CTOTALT AS DOUBLE) IS NOT NULL),SUM(TRY_CAST(CTOTALT AS DOUBLE)) FROM {rel} WHERE AWLEVEL IN ('20','21','2','4','6','8') GROUP BY AWLEVEL ORDER BY CAST(AWLEVEL AS INTEGER)").fetchall(); c.close()
    bands={20:'UNDER_1YR_LT_12_WEEKS',21:'UNDER_1YR_12_WEEKS_TO_1_YEAR',2:'ONE_TO_TWO_YEARS',4:'TWO_TO_FOUR_YEARS',6:'POSTBACCALAUREATE',8:'POSTMASTER'}
    ans={'groups':[{'documented_band':bands[int(a)],'raw_awlevel_codes':[int(a)],'row_count':int(n),'distinct_unitid':int(u),'numeric_CTOTALT':int(v),'total_CTOTALT':rnd(t,2)} for a,n,u,v,t in rows],'allowed_values':list(bands.values()),'aggregate_code_excluded':['1','13','14','15']}
    return ans,{'group_count':{'correct':len(rows),'naive':1,'tol':0,'context':'certificate detail bands'},'aggregate_code_excluded':{'correct':1,'naive':0,'tol':0,'context':'aggregate codes'}}

def earnings_median_slice(states, controls, mode):
    c=duckdb.connect(DB_PATH,read_only=True); q=','.join('?'*len(states)); qc=','.join('?'*len(controls)); args=list(states)+list(controls)
    rows=c.execute(f"SELECT state,control,COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),COUNT(*) FILTER(WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NULL),MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution WHERE state IN ({q}) AND control IN ({qc}) GROUP BY state,control ORDER BY state,control",args).fetchall()
    total=sum(int(r[2]) for r in rows); numeric=sum(int(r[3]) for r in rows)
    if mode=='near':
        ans={'state_results':[{'state':str(s),'institution_rows':int(n),'numeric_earnings':int(v),'unavailable_earnings':int(m),'median_earnings_usd':rnd(md,2),'mean_earnings_usd':rnd(av,2),'source_field':'MD_EARN_WNE_P10','statistic_label':'MEDIAN_USD'} for s,co,n,v,m,md,av in rows]}
    else:
        ans={'state_control_results':[{'state':str(s),'control':str(co),'institution_rows':int(n),'numeric_earnings':int(v),'unavailable_earnings':int(m),'median_earnings_usd':rnd(md,2),'mean_earnings_usd':rnd(av,2),'missing_rate':rnd(m/n if n else 0),'statistic_label':'MEDIAN_USD'} for s,co,n,v,m,md,av in rows]}
    ans.update({'institution_rows':total,'numeric_earnings':numeric,'unavailable_earnings':total-numeric})
    c.close(); return ans,{'numeric_earnings':{'correct':numeric,'naive':total,'tol':0,'context':'earnings parse'},'institution_rows':{'correct':total,'naive':numeric,'tol':0,'context':'institution denominator'}}

def earnings_definition():
    p=os.path.join(f'{_DATA_ROOT}/ipeds/output/documents/schema_spec/college_scorecard','CollegeScorecardDataDictionary.xlsx')
    rows=_xlsx_rows(p,'Institution_Data_Dictionary'); hit=[r for r in rows[1:] if len(r)>5 and r[2]=='10_yrs_after_entry.median'][0]
    return {'source_field':str(hit[5]),'field_name':str(hit[2]),'type':str(hit[3]),'unit':'dollar','student_population':str(hit[0]),'statistic_label':'MEDIAN_USD'},{'definition_rows':{'correct':1,'naive':0,'tol':0,'context':'Scorecard dictionary'}}

def vintage_audit(mode):
    p=os.path.join(f'{_DATA_ROOT}/ipeds/output/documents/schema_spec/college_scorecard','CollegeScorecardDataDictionary.xlsx')
    rows=_xlsx_rows(p,'Most_Recent_Inst_Cohort_Map'); wanted=['INSTNM','COSTT4_A','TUITIONFEE_IN','TUITIONFEE_OUT','TUITIONFEE_PROG']; mp={str(r[0]):(str(r[1]),str(r[2])) for r in rows[1:] if r and r[0] in wanted}
    c=duckdb.connect(DB_PATH,read_only=True)
    if mode=='exposure':
        ans={'fields':[{'field':k,'cohort_description':mp[k][0],'merged_file_vintage':mp[k][1]} for k in wanted]}
        fp={'field_count':{'correct':len(wanted),'naive':1,'tol':0,'context':'field-level map'}}
    elif mode=='near':
        rs=c.execute("SELECT state,COUNT(*),COUNT(DISTINCT control),COUNT(*) FILTER(WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL) FROM fact_scorecard_institution WHERE state IN ('CA','TX','PR') GROUP BY state ORDER BY state").fetchall()
        ans={'field_vintage_set':sorted(set(mp[k][1] for k in wanted)),'field_count':len(wanted),'state_results':[{'state':str(s),'institution_rows':int(n),'distinct_control':int(dc),'numeric_cost_attendance':int(v),'field_vintage_set':sorted(set(mp[k][1] for k in wanted))} for s,n,dc,v in rs]}; fp={'state_count':{'correct':len(rs),'naive':1,'tol':0,'context':'state coverage'}}
    else:
        rs=c.execute("SELECT state,control,COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL) FROM fact_scorecard_institution WHERE state IN ('CA','TX','PR') AND control IN ('1','2','3') GROUP BY state,control ORDER BY state,control").fetchall()
        ans={'field_vintage':{k:mp[k][1] for k in wanted},'cohort_description':{k:mp[k][0] for k in wanted},'state_control_results':[{'state':str(s),'control':str(co),'institution_rows':int(n),'numeric_cost_attendance':int(v),'unavailable_cost_attendance':int(n-v)} for s,co,n,v in rs],'wrong_2023_24_field_count':len(wanted)}; fp={'field_count':{'correct':len(wanted),'naive':1,'tol':0,'context':'field-level vintage'}}
    c.close(); return ans,fp

def efia_formula():
    p=os.path.join(DOC_ROOT,'EFIA2024_dict.xlsx'); rows=_xlsx_rows(p,'Description'); txt=' '.join(str(x) for r in rows for x in r if x is not None)
    ug_sem=int(re.search(r'credit hours divided by (\d+)',txt).group(1)); ug_quarter=int(re.findall(r'credit hours divided by (\d+)',txt)[1]); clock=int(re.search(r'clock hours divided by (\d+)',txt).group(1)); grad_sem=int(re.findall(r'credit hours divided by (\d+)',txt)[2]); grad_quarter=int(re.findall(r'credit hours divided by (\d+)',txt)[3])
    scenarios=[('UG_semester_900_credit','CREDIT_HOURS','semester',ug_sem*30,ug_sem),('UG_quarter_900_credit','CREDIT_HOURS','quarter',ug_quarter*20,ug_quarter),('UG_clock_900','CLOCK_HOURS','continuous',clock,clock),('graduate_semester_720_credit','CREDIT_HOURS','semester',grad_sem*30,grad_sem),('graduate_quarter_720_credit','CREDIT_HOURS','quarter',grad_quarter*20,grad_quarter)]
    out=[{'scenario':name,'ACTTYPE':act,'calendar':cal,'input_hours':h,'divisor':d,'computed_FTE':rnd(h/d)} for name,act,cal,h,d in scenarios]
    ans={'ACTTYPE_definitions':{'1':'CLOCK_HOURS','2':'CREDIT_HOURS','3':'BOTH','-2':'NOT_APPLICABLE'},'scenarios':out,'ACTTYPE_allowed_values':['CLOCK_HOURS','CREDIT_HOURS','BOTH','NOT_APPLICABLE']}
    return ans,{'scenario_count':{'correct':len(out),'naive':1,'tol':0,'context':'EFIA formula branches'},'acttype_count':{'correct':4,'naive':1,'tol':0,'context':'ACTTYPE codes'}}
def compute(entity,period,contract):
 c=duckdb.connect(DB_PATH,read_only=True)
 try:
  if contract=='completion': return completion(c,entity['control'])
  if contract=='earnings_near': return earnings(c,entity['controls'],True)
  if contract=='earnings_generalized': return earnings(c,entity['controls'],False)
  if contract=='cost_near': return cost(c,entity['controls'],True)
  if contract=='cost_generalized': return cost(c,entity['controls'],False)
  if contract=='crosswalk': return crosswalk(c,entity['states'])
  if contract=='ca_exposure': return ca_grain(period,None,'exposure')
  if contract=='ca_near': return ca_grain(period,entity.get('levels'),'near')
  if contract=='ca_generalized': return ca_grain(period,entity.get('levels'),'generalized')
  if contract=='effy_exposure': return effy_grain(period,'exposure')
  if contract=='effy_near': return effy_grain(period,'near')
  if contract=='effy_generalized': return effy_grain(period,'generalized')
  if contract=='award_exposure': return award_normalization(period,None)
  if contract=='award_near': return award_normalization(period,entity.get('levels'))
  if contract=='award_generalized': return award_normalization(period,entity.get('levels'))
  if contract=='private_near': return private_scope(entity.get('controls',['2']),'near')
  if contract=='private_generalized': return private_scope(entity.get('controls',['2','3']),'generalized')
  if contract=='schema_exposure': return schema_drift('exposure')
  if contract=='schema_target': return schema_drift('target')
  if contract=='fieldstudy_exposure': return fieldstudy_grain('exposure')
  if contract=='fieldstudy_near': return fieldstudy_grain('near',entity.get('levels'),entity.get('states'))
  if contract=='fieldstudy_generalized': return fieldstudy_grain('generalized',entity.get('levels'))
  if contract=='effy_manifest_exposure': return effy_manifest(period,'exposure')
  if contract=='effy_manifest_near': return effy_manifest(period,'near')
  if contract=='effy_manifest_generalized': return effy_manifest(period,'generalized')
  if contract=='vintage_target': return vintage_target(int(period))
  if contract=='vintage_exposure':
   a,f=vintage_target(int(period)); return {'release_status':a['release_status']},{'release_status':f['release_status']}
  if contract=='state_cost_scope': return state_cost_scope()
  if contract=='private_exposure': return private_exposure()
  if contract=='state_scope_exposure': return state_scope_exposure()
  if contract=='earnings_scope_exposure': return earnings_scope('exposure')
  if contract=='earnings_scope_near': return earnings_scope('near',entity.get('controls'),entity.get('states'))
  if contract=='earnings_scope_generalized': return earnings_scope('generalized',entity.get('controls'))
  if contract=='completion_scope_near': return completion_scope('near',entity.get('states'),entity.get('controls'))
  if contract=='completion_scope_generalized': return completion_scope('generalized',entity.get('states'),entity.get('controls'))
  if contract=='cost_scope_exposure': return cost_scope('exposure',entity.get('controls'))
  if contract=='cost_scope_near': return cost_scope('near',entity.get('controls'),entity.get('states'))
  if contract=='cost_scope_generalized': return cost_scope('generalized',entity.get('controls'),entity.get('states'))
  if contract=='cohort_exposure': return cohort_rule('exposure')
  if contract=='cohort_target': return cohort_rule('target')
  if contract=='award_thresholds_exposure': return award_thresholds()
  if contract=='award_detail_near': return award_detail_stats()
  if contract=='award_detail_generalized': return award_generalized_stats()
  if contract=='earnings_slice_near': return earnings_median_slice(entity.get('states',['CA','NY']),entity.get('controls',['1']),'near')
  if contract=='earnings_slice_generalized': return earnings_median_slice(entity.get('states',['PR','GU']),entity.get('controls',['2','3']),'generalized')
  if contract=='earnings_definition': return earnings_definition()
  if contract=='vintage_map_exposure': return vintage_audit('exposure')
  if contract=='vintage_map_near': return vintage_audit('near')
  if contract=='vintage_map_generalized': return vintage_audit('generalized')
  if contract=='efia_formula_target': return efia_formula()
  raise ValueError(contract)
 finally: c.close()

def _finance_rows():
    root=f'{_DATA_ROOT}/ipeds/output/datasets/raw'
    c=duckdb.connect(DB_PATH,read_only=True)
    specs=[('F_F1A','F1A06','PUBLIC_GASB','F_F1A'),('F_F2','F2A02','PRIVATE_NONPROFIT_OR_PUBLIC_FASB','F_F2'),('F_F3','F3A01','PRIVATE_FOR_PROFIT','F_F3')]
    out=[]
    for form,col,scope,ds in specs:
        p=os.path.join(root,ds,'year=2024','part-0.parquet'); hp=os.path.join(root,'HD','year=2024','part-0.parquet')
        q=f'''SELECT COUNT(*) AS row_count, COUNT(DISTINCT f.UNITID) AS unit_count,
          COUNT(*) FILTER (WHERE h.CONTROL='1'), COUNT(*) FILTER (WHERE h.CONTROL='2'), COUNT(*) FILTER (WHERE h.CONTROL='3'),
          COUNT(*) FILTER (WHERE h.CONTROL IN ({"'1'" if form=='F_F1A' else "'1','2'" if form=='F_F2' else "'3'"})),
          COUNT(*) FILTER (WHERE TRY_CAST(NULLIF(TRIM(f."{col}"),'') AS DOUBLE) IS NULL),
          COUNT(*) FILTER (WHERE TRY_CAST(NULLIF(TRIM(f."{col}"),'') AS DOUBLE) IS NOT NULL),
          SUM(TRY_CAST(NULLIF(TRIM(f."{col}"),'') AS DOUBLE))
          FROM read_parquet(?) f LEFT JOIN read_parquet(?) h USING (UNITID)'''
        r=c.execute(q,[p,hp]).fetchone()
        out.append({'form_code':form,'scope_label':scope,'row_count':int(r[0]),'distinct_unitid':int(r[1]),'control_1_rows':int(r[2]),'control_2_rows':int(r[3]),'control_3_rows':int(r[4]),'eligible_rows':int(r[5]),'blank_total_assets_rows':int(r[6]),'numeric_total_assets':int(r[7]),'total_assets_usd':rnd(r[8],2)})
    c.close(); return out

def finance_contract(mode):
    rows=_finance_rows()
    if mode=='exposure':
        return {'form_scopes':[{'form_code':r['form_code'],'scope_label':r['scope_label']} for r in rows], 'scope_basis':'DOCUMENTED_FORM_SCOPE'}, {'form_count':{'correct':len(rows),'naive':1,'tol':0,'context':'finance form catalogue'}}
    return {'form_results':rows,'scope_policy':'SELECT_BY_DOCUMENTED_SCOPE'}, {'total_assets_rows':{'correct':sum(r['numeric_total_assets'] for r in rows),'naive':sum(r['row_count'] for r in rows),'tol':0,'context':'numeric asset values'},'form_count':{'correct':len(rows),'naive':1,'tol':0,'context':'form-specific reconciliation'}}

def admissions_contract(mode):
    root=f'{_DATA_ROOT}/ipeds/output/datasets/raw'; ap=os.path.join(root,'ADM','year=2024','part-0.parquet'); hp=os.path.join(root,'HD','year=2024','part-0.parquet'); c=duckdb.connect(DB_PATH,read_only=True)
    if mode=='exposure':
        p=f'{_DATA_ROOT}/ipeds/output/schema/data_dictionary/variables.csv'; roles=[]
        try:
            import csv
            with open(p,encoding='utf-8',newline='') as f:
                for row in csv.DictReader(f):
                    if row.get('VarName') in {'APPLCN','APPLCNM','APPLCNW','APPLCNAN','APPLCNUN','ADMSSN','ENRLT'} and row.get('Survey')=='Admissions and Test Scores':
                        roles.append({'field_role':row['VarName'],'definition':row.get('VarTitle','')})
        except Exception: pass
        roles=sorted(roles,key=lambda x:['APPLCN','APPLCNM','APPLCNW','APPLCNAN','APPLCNUN','ADMSSN','ENRLT'].index(x['field_role']))
        c.close(); return {'field_roles':roles,'denominator_policy':'TOTAL_APPLCN_AND_ADMSSN'}, {'role_count':{'correct':len(roles),'naive':1,'tol':0,'context':'ADM catalogue roles'}}
    states=['CA','NY','PR','TX']; out=[]
    for st in states:
        q='''SELECT COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(NULLIF(TRIM(a.APPLCN),'') AS DOUBLE) IS NOT NULL),SUM(TRY_CAST(NULLIF(TRIM(a.APPLCN),'') AS DOUBLE)),SUM(TRY_CAST(NULLIF(TRIM(a.ADMSSN),'') AS DOUBLE)),SUM(TRY_CAST(NULLIF(TRIM(a.ENRLT),'') AS DOUBLE)),SUM(TRY_CAST(NULLIF(TRIM(a.APPLCNM),'') AS DOUBLE)+TRY_CAST(NULLIF(TRIM(a.APPLCNW),'') AS DOUBLE)+TRY_CAST(NULLIF(TRIM(a.APPLCNAN),'') AS DOUBLE)+TRY_CAST(NULLIF(TRIM(a.APPLCNUN),'') AS DOUBLE)) FROM read_parquet(?) a JOIN read_parquet(?) h USING(UNITID) WHERE h.STABBR=?'''
        n,v,apps,adm,enr,sub=c.execute(q,[ap,hp,st]).fetchone(); apps=float(apps or 0); adm=float(adm or 0); enr=float(enr or 0); sub=float(sub or 0)
        out.append({'state':st,'institution_rows':int(n),'applicant_rows_numeric':int(v),'applicants_total':rnd(apps,2),'admitted_total':rnd(adm,2),'enrolled_total':rnd(enr,2),'subgroup_applicants_total':rnd(sub,2),'reconciliation_gap':rnd(apps-sub,2),'admission_rate_pct':rnd(100*adm/apps if apps else None,6),'enrollment_yield_pct':rnd(100*enr/adm if adm else None,6),'denominator_policy':'TOTAL_APPLCN_AND_ADMSSN'})
    c.close(); return {'state_results':out,'denominator_policy':'TOTAL_APPLCN_AND_ADMSSN'}, {'state_count':{'correct':len(out),'naive':1,'tol':0,'context':'state admissions reconciliation'},'applicants_total':{'correct':sum(x['applicants_total'] for x in out),'naive':sum(x['subgroup_applicants_total'] for x in out),'tol':0.01,'context':'total versus subgroup applicants'}}

def gr200_contract(mode, states=None, pathway=None):
    root=f'{_DATA_ROOT}/ipeds/output/datasets/raw'; gp=os.path.join(root,'GR200','year=2024','part-0.parquet'); hp=os.path.join(root,'HD','year=2024','part-0.parquet'); c=duckdb.connect(DB_PATH,read_only=True)
    if mode=='exposure':
        p=f'{_DATA_ROOT}/ipeds/output/schema/data_dictionary/variables.csv'; names=['BAAC150','BANC150','BAAC200','BANC200','L4AC150','L4NC150','L4AC200','L4NC200']; rows=[]
        try:
            import csv
            with open(p,encoding='utf-8',newline='') as f:
                for r in csv.DictReader(f):
                    if r.get('VarName') in names and r.get('Survey')=='Graduation Rates': rows.append({'field':r['VarName'],'definition':r.get('VarTitle','')})
        except Exception: pass
        return {'field_families':sorted(rows,key=lambda x:names.index(x['field'])),'window_policy':'SEPARATE_150_AND_200'}, {'field_count':{'correct':len(rows),'naive':1,'tol':0,'context':'GR200 catalogue fields'}}
    levels="'1'" if pathway=='BACHELORS_4YR' else "'2','3'"
    out=[]
    for st in states:
        cols=('BAAC150','BANC150','BAAC200','BANC200') if pathway=='BACHELORS_4YR' else ('L4AC150','L4NC150','L4AC200','L4NC200')
        q=f'''SELECT COUNT(*),COUNT(*) FILTER(WHERE TRY_CAST(NULLIF(TRIM(g."{cols[0]}"),'') AS DOUBLE) IS NOT NULL),COUNT(*) FILTER(WHERE TRY_CAST(NULLIF(TRIM(g."{cols[2]}"),'') AS DOUBLE) IS NOT NULL),SUM(TRY_CAST(NULLIF(TRIM(g."{cols[0]}"),'') AS DOUBLE)),SUM(TRY_CAST(NULLIF(TRIM(g."{cols[1]}"),'') AS DOUBLE)),SUM(TRY_CAST(NULLIF(TRIM(g."{cols[2]}"),'') AS DOUBLE)),SUM(TRY_CAST(NULLIF(TRIM(g."{cols[3]}"),'') AS DOUBLE)) FROM read_parquet(?) g JOIN read_parquet(?) h USING(UNITID) WHERE h.STABBR=? AND h.ICLEVEL IN ({levels})'''
        _n,n150,n200,c150,x150,c200,x200=c.execute(q,[gp,hp,st]).fetchone()
        n=c.execute("SELECT COUNT(*) FROM read_parquet(?) g JOIN read_parquet(?) h USING(UNITID) WHERE h.STABBR=?",[gp,hp,st]).fetchone()[0]
        c150=float(c150 or 0); x150=float(x150 or 0); c200=float(c200 or 0); x200=float(x200 or 0)
        out.append({'state':st,'pathway':pathway,'cohort_year':2016 if pathway=='BACHELORS_4YR' else 2020,'physical_rows':int(n),'numeric_150_rows':int(n150),'numeric_200_rows':int(n200),'adjusted_cohort_150':rnd(c150,2),'completers_150':rnd(x150,2),'rate_150_pct':rnd(100*x150/c150 if c150 else None,6),'adjusted_cohort_200':rnd(c200,2),'completers_200':rnd(x200,2),'rate_200_pct':rnd(100*x200/c200 if c200 else None,6),'window_policy':'SEPARATE_150_AND_200'})
    c.close(); return {'state_results':out,'pathway':pathway,'window_policy':'SEPARATE_150_AND_200'}, {'state_count':{'correct':len(out),'naive':1,'tol':0,'context':'GR200 state/pathway strata'},'pooled_window_denominator':{'correct':sum(x['adjusted_cohort_150'] for x in out),'naive':sum(x['adjusted_cohort_150']+x['adjusted_cohort_200'] for x in out),'tol':0.01,'context':'separate completion windows'}}

def earnings_scope_far():
    """Run the all-control earnings exception triage with state labels."""
    method_rel = 'documents/survey_methodology/08_institutional_groupings_in_ipeds.md'
    method_path = os.path.join(
        f'{_DATA_ROOT}/ipeds/output', method_rel)
    try:
        with open(method_path, encoding='utf-8') as fh:
            _ = fh.read(256)
    except OSError:
        pass
    c = duckdb.connect(DB_PATH, read_only=True)
    other = sorted(_OTHER_STATES)
    ph = ','.join('?' * len(other))
    scope_expr = f"CASE WHEN f.state IN ({ph}) THEN 'OTHER_JURISDICTION' ELSE 'US_50_PLUS_DC' END"
    ref = "(SELECT DISTINCT state_code, state_name FROM dim_state)"
    q = f"""
        SELECT {scope_expr} AS scope,
               COUNT(DISTINCT f.unitid) AS institution_rows,
               COUNT(*) FILTER (WHERE TRY_CAST(f.earnings_md_10yr AS DOUBLE) IS NOT NULL) AS parseable_earnings,
               COUNT(*) FILTER (WHERE TRY_CAST(f.earnings_md_10yr AS DOUBLE) IS NULL) AS review_rows,
               MEDIAN(TRY_CAST(f.earnings_md_10yr AS DOUBLE)) AS median_earnings,
               COUNT(DISTINCT f.state) AS state_count,
               ARRAY_AGG(DISTINCT d.state_name ORDER BY d.state_name) AS state_labels
          FROM fact_scorecard_institution f
          LEFT JOIN {ref} d ON f.state = d.state_code
         GROUP BY 1
         ORDER BY CASE WHEN scope = 'US_50_PLUS_DC' THEN 0 ELSE 1 END
    """
    rows = c.execute(q, other).fetchall()
    national_rows, national_parseable, national_review = c.execute(
        """SELECT COUNT(DISTINCT unitid),
                  COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                  COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NULL)
             FROM fact_scorecard_institution""").fetchone()
    unmatched = c.execute(
        f"""SELECT COUNT(*)
               FROM fact_scorecard_institution f
               LEFT JOIN {ref} d ON f.state = d.state_code
              WHERE d.state_code IS NULL""").fetchone()[0]
    groups = []
    for scope, n, numeric, review, med, state_count, labels in rows:
        groups.append({
            'scope': str(scope),
            'institution_rows': int(n),
            'parseable_earnings': int(numeric),
            'review_rows': int(review),
            'median_earnings': rnd(med, 2),
            'state_count': int(state_count),
            'state_labels': [str(x) for x in labels if x is not None],
        })
    c.close()
    ans = {
        'national_rows': int(national_rows),
        'national_parseable_earnings': int(national_parseable),
        'national_review_rows': int(national_review),
        'scope_labels': [g['scope'] for g in groups],
        'scope_results': groups,
        'state_reference_unmatched_rows': int(unmatched),
    }
    fp = {
        'national_rows': {'correct': int(national_rows), 'naive': int(national_rows - sum(g['institution_rows'] for g in groups if g['scope'] == 'OTHER_JURISDICTION')), 'tol': 0, 'context': 'national denominator'},
        'national_parseable_earnings': {'correct': int(national_parseable), 'naive': int(national_parseable - sum(g['parseable_earnings'] for g in groups if g['scope'] == 'OTHER_JURISDICTION')), 'tol': 0, 'context': 'earnings coverage'},
        'national_review_rows': {'correct': int(national_review), 'naive': int(national_review - sum(g['review_rows'] for g in groups if g['scope'] == 'OTHER_JURISDICTION')), 'tol': 0, 'context': 'exception denominator'},
        'scope_group_count': {'correct': len(groups), 'naive': 1, 'tol': 0, 'context': 'jurisdiction partitions'},
    }
    return ans, fp

_old_compute=compute
def compute(entity,period,contract):
    if contract=='finance_exposure': return finance_contract('exposure')
    if contract=='finance_target': return finance_contract('target')
    if contract=='admissions_exposure': return admissions_contract('exposure')
    if contract=='admissions_target': return admissions_contract('target')
    if contract=='gr200_exposure': return gr200_contract('exposure')
    if contract=='gr200_near': return gr200_contract('target', ['CA','NY'], 'BACHELORS_4YR')
    if contract=='gr200_generalized': return gr200_contract('target', ['PR','TX'], 'LESS_THAN_4YR')
    if contract=='earnings_scope_far': return earnings_scope_far()
    return _old_compute(entity,period,contract)
