import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
DB=f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'
def calc(month):
 c=duckdb.connect(DB,read_only=True)
 ent=int(c.execute('select count(distinct entity_uid) from fact_sdn_entity').fetchone()[0])
 progs=int(c.execute('select count(distinct program_code) from fact_sdn_program_designation').fetchone()[0])
 nonlatin=int(c.execute("select count(*) from fact_sdn_alias where alias_script<>'Latin'").fetchone()[0])
 aliases=int(c.execute('select count(*) from fact_sdn_alias').fetchone()[0])
 finite=int(c.execute('select count(*) from fact_sdn_id_document where doc_value is not null and isfinite(doc_value)').fetchone()[0])
 docs=int(c.execute('select count(*) from fact_sdn_id_document').fetchone()[0])
 return {'release_month':month,'distinct_sdn_entities':ent,'program_coverage':progs,'alias_script_coverage_pct':round(nonlatin*100.0/aliases,4),'identifier_quality_pct':round(finite*100.0/docs,4)}
def r3(month):
 a=calc(month); return {'answer':a,'cross_check':'parent, designation, alias, and identifier tables reconciled at their documented grains','fingerprints':{'entity_population':{'correct':a['distinct_sdn_entities'],'naive':a['program_coverage'],'tol':0,'context':'entities'},'alias_script_share':{'correct':a['alias_script_coverage_pct'],'naive':100.0,'tol':0.0001,'context':'percent'},'identifier_quality':{'correct':a['identifier_quality_pct'],'naive':0.0,'tol':0.0001,'context':'percent'}}}
def r2():
 c=duckdb.connect(DB,read_only=True); ent=int(c.execute('select count(distinct entity_uid) from fact_sdn_entity').fetchone()[0]); joined=int(c.execute('''select count(*) from fact_sdn_entity e join fact_sdn_alias a using(entity_uid) join fact_sdn_address ad using(entity_uid) join fact_sdn_id_document d using(entity_uid)''').fetchone()[0]); return {'answer':{'release_month':'January 2026','distinct_entity_population':ent,'child_detail_join_rows':joined,'join_inflation_factor':round(joined/ent,4),'child_tables':'aliases, addresses, identity documents','population_rule':'deduplicate by entity identifier'},'cross_check':'entity-grain parent count compared with inner child-table join','fingerprints':{'entity_population':{'correct':ent,'naive':joined,'tol':0,'context':'entities'},'join_inflation':{'correct':round(joined/ent,4),'naive':1.0,'tol':0.0001,'context':'factor'}}}

def monthly_control(period):
 c=duckdb.connect(DB,read_only=True)
 entities,covered,nonlatin,finite,nulls,infs,total=c.execute('''select (select count(distinct entity_uid) from fact_sdn_entity),(select count(distinct entity_uid) from fact_sdn_program_designation),(select count(distinct entity_uid) from fact_sdn_alias where alias_script<>'Latin'),(select count(*) from fact_sdn_id_document where doc_value is not null and isfinite(doc_value)),(select count(*) from fact_sdn_id_document where doc_value is null),(select count(*) from fact_sdn_id_document where isinf(doc_value)),(select count(*) from fact_sdn_id_document)''').fetchone()
 entities,covered,nonlatin,finite,nulls,infs,total=map(int,(entities,covered,nonlatin,finite,nulls,infs,total))
 joined=int(c.execute('''select count(*) from fact_sdn_entity e join fact_sdn_address a using(entity_uid) join fact_sdn_alias al using(entity_uid) join fact_sdn_id_document d using(entity_uid)''').fetchone()[0])
 bridge=int(c.execute('select count(*) from fact_sdn_program_designation').fetchone()[0])
 aliasrows=int(c.execute("select count(*) from fact_sdn_alias where alias_script<>'Latin'").fetchone()[0])
 return {'release_month':period,'distinct_sdn_entities':entities,'program_coverage_pct':round(covered*100.0/entities,4),'nonlatin_alias_entities':nonlatin,'finite_identifier_pct':round(finite*100.0/total,4),'null_identifier_rows':nulls,'infinite_identifier_rows':infs},{'child_join_entity_count':{'correct':entities,'naive':joined,'tol':0,'context':'entity grain'},'program_coverage':{'correct':round(covered*100.0/entities,4),'naive':round(bridge*100.0/entities,4),'tol':0.0001,'context':'many-to-many bridge'},'alias_entity_coverage':{'correct':nonlatin,'naive':aliasrows,'tol':0,'context':'source-script aliases'},'finite_identifier_values':{'correct':finite,'naive':total-nulls,'tol':0,'context':'typed document values'},'null_identifier_rows':{'correct':nulls,'naive':0,'tol':0,'context':'missing documents'},'infinite_identifier_rows':{'correct':infs,'naive':0,'tol':0,'context':'infinite documents'}}

def r1_crosslist_un():
    c=duckdb.connect(DB,read_only=True)
    rows=c.execute("""select match_strength,on_ofac_sdn,count(*) from bridge_crosslist_entity where \"list\"='un' group by 1,2 order by 1,2 desc""").fetchall()
    total=int(c.execute("select count(*) from bridge_crosslist_entity where \"list\"='un'").fetchone()[0])
    matched=int(c.execute("select count(*) from bridge_crosslist_entity where \"list\"='un' and on_ofac_sdn='true'").fetchone()[0])
    exact=int(c.execute("select count(*) from bridge_crosslist_entity where \"list\"='un' and match_strength='exact'").fetchone()[0])
    unmatched=total-matched
    by=[{'authority':'un','match_strength':str(ms),'confirmation_flag':flag=='true','rows':int(n),'pct_of_authority':round(100.0*int(n)/total,2)} for ms,flag,n in rows]
    return {'answer':{'candidate_rows':total,'ofac_flagged_rows':matched,'exact_rows':exact,'unmatched_rows':unmatched,'by_authority':by},'cross_check':'UN bridge slice aggregation reconciled by confirmation status','fingerprints':{'candidate_rows':{'correct':total,'naive':None,'tol':0,'context':'UN bridge rows'},'confirmed_rows':{'correct':matched,'naive':total,'tol':0,'context':'confirmed UN rows'},'unmatched_rows':{'correct':unmatched,'naive':0,'tol':0,'context':'unmatched UN rows'},'exact_rows':{'correct':exact,'naive':matched,'tol':0,'context':'exact UN matches'}}}

def r1_alias_script(script):
    c=duckdb.connect(DB,read_only=True)
    rows,ents=c.execute("select count(*),count(distinct entity_uid) from fact_sdn_alias where alias_script=?",[script]).fetchone()
    return {'answer':{'nonlatin_alias_rows':int(rows),'nonlatin_entities':int(ents),'nonlatin_script_count':1,'counting_rule':'collapse_paired_representations_by_entity'},'cross_check':f'{script} alias slice counted at row and entity grain','fingerprints':{'nonlatin_population':{'correct':int(ents),'naive':int(rows),'tol':0,'context':f'{script} entities'},'script_inventory':{'correct':1,'naive':0,'tol':0,'context':f'{script} script labels'}}}

def emit(task_id,result):
    print(json.dumps({'task_id':task_id,**result},sort_keys=True,separators=(',',':')))
