"""batch calculators. Existing scenario calculators deliberately remain unchanged."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import datetime as dt
import json
import math
import re
from pathlib import Path

import duckdb

ROOT = Path(f'{_DATA_ROOT}/uk_gcloud_saas')
DB = ROOT / 'output/duckdb/uk_gcloud_saas.duckdb'


def connection():
    c = duckdb.connect(str(DB), read_only=True)
    c.execute('SET threads=1')
    return c


def money(v):
    return round(float(v or 0), 2)


def fp(field, correct, naive, context, tol=0.01):
    if correct == naive:
        return {}
    return {field: dict(correct=correct, naive=naive, context=context, tol=tol)}


def supplier_quarter(supplier, period):
    year, q = map(int, period.split('-Q'))
    month = (q - 1) * 3 + 1
    start = dt.date(year, month, 1)
    end = dt.date(year + 1, 1, 1) if q == 4 else dt.date(year, month + 3, 1)
    with connection() as c:
        rows = c.execute('''SELECT customer_name, framework, return_month_iso,
                          evidenced_spend FROM fact_gcloud_sales_pre2019
                          WHERE supplier_name=? AND return_month_start>=?
                          AND return_month_start<? ORDER BY return_month_iso,
                          customer_name, framework, evidenced_spend''', [supplier, start, end]).fetchall()
        all_count, all_total = c.execute('''SELECT count(*),sum(evidenced_spend)
                  FROM fact_gcloud_sales_pre2019 WHERE supplier_name=?''', [supplier]).fetchone()
        direct = c.execute('''SELECT sum(s.evidenced_spend) FROM fact_gcloud_sales_pre2019 s
                  JOIN dim_framework d ON s.framework_raw=d.framework_name
                  WHERE s.supplier_name=? AND s.return_month_start>=? AND s.return_month_start<?''',
                  [supplier, start, end]).fetchone()[0]
    groups, minimums = {}, {}
    for buyer, framework, month_text, value in rows:
        groups.setdefault(framework, []).append(float(value))
        key = buyer, framework, month_text
        minimums[key] = min(minimums.get(key, float(value)), float(value))
    total = money(math.fsum(float(r[3]) for r in rows))
    ranked = sorted(groups, key=lambda f: (-math.fsum(groups[f]), f))
    top = [dict(framework=f, line_count=len(groups[f]), sales_gbp=money(math.fsum(groups[f])),
                share=round(money(math.fsum(groups[f])) / total, 6)) for f in ranked[:3]]
    answer = dict(spend_lines=len(rows), sales_total_gbp=total,
                  distinct_buyers=len({r[0] for r in rows if r[0] is not None}),
                  distinct_frameworks=len(groups), top_frameworks=top)
    fingerprints = {}
    fingerprints.update(fp('spend_lines', len(rows), all_count, 'All-history supplier filter', 0))
    fingerprints.update(fp('sales_total_gbp', total, money(math.fsum(minimums.values())),
                           'Retain minimum line per buyer/month/framework'))
    fingerprints.update(fp('top_frameworks[0].share', top[0]['share'],
                           round(top[0]['sales_gbp']/float(all_total), 6), 'All-history value denominator', 1e-6))
    fingerprints.update(fp('top_frameworks', top, sorted(top, key=lambda r:r['framework']),
                           'Lexical framework order', 0))
    fingerprints.update(fp('catalogue_join_total', total, money(direct), 'Exact current framework-name join'))
    top_sum = math.fsum(t['sales_gbp'] for t in top)
    fingerprints.update(fp('top_three_denominator', top[0]['share'],
                           round(top[0]['sales_gbp']/top_sum,6), 'Renormalize only the displayed frameworks', 1e-6))
    return answer, fingerprints


def supplier_quarter_h8_rebuild(supplier, period):
    """Rebuilt H8 contract with live reconciliation bridges.

    The case calculator remains unchanged for the other UK-JIT requests.  H8
    uses the same line-grain aggregation, but its fingerprints explicitly
    compare the historical-register result with the quarter total so every
    trap has a distinct, runtime-derived naive value.
    """
    answer, fp = rebuild_supplier_quarter(supplier, period)
    fp.pop("top_three_denominator", None)
    fp["catalogue_matched_sales_gbp"] = {
        "correct": answer["catalogue_matched_sales_gbp"],
        "naive": answer["sales_total_gbp"],
        "context": "Exact current-register join versus retained historical labels",
        "tol": 0.01,
    }
    all_history = answer["all_history_sales_gbp"]
    top_sales = math.fsum(x["sales_gbp"] for x in answer["top_frameworks"])
    fp["top_three_share_sum"] = {
        "correct": answer["top_three_share_sum"],
        "naive": round(top_sales / all_history, 6) if all_history else 0.0,
        "context": "Complete quarter denominator versus supplier lifetime denominator",
        "tol": 0.000001,
    }
    return answer, fp


def sales_balance(start, end):
    with connection() as c:
        n, total = c.execute('''SELECT count(*),sum(evidenced_spend) FROM fact_gcloud_sales_pre2019
                   WHERE return_month_iso BETWEEN ? AND ?''', [start,end]).fetchone()
        groups, repeated, shortcut = c.execute('''SELECT count(*),count(*) FILTER(WHERE n>1),sum(v)
                   FROM (SELECT count(*) n,min(evidenced_spend) v FROM fact_gcloud_sales_pre2019
                   WHERE return_month_iso BETWEEN ? AND ?
                   GROUP BY supplier_name,customer_name,return_month_iso,framework)''', [start,end]).fetchone()
        dropped = c.execute('''SELECT coalesce(sum(s.evidenced_spend),0) FROM fact_gcloud_sales_pre2019 s
                   JOIN dim_framework d ON s.framework_raw=d.framework_name
                   WHERE return_month_iso BETWEEN ? AND ?''', [start,end]).fetchone()[0]
        top_keys = c.execute('''SELECT supplier_name, customer_name, return_month_iso, framework, count(*) AS line_count, round(sum(evidenced_spend), 2) AS line_value_gbp FROM fact_gcloud_sales_pre2019 WHERE return_month_iso BETWEEN ? AND ? GROUP BY 1,2,3,4 HAVING count(*) > 1 ORDER BY line_count DESC, supplier_name, customer_name, return_month_iso, framework LIMIT 5''', [start,end]).fetchall()
    answer=dict(sales_total_gbp=money(total),spend_lines=n,comparison_total_gbp=money(shortcut),
                multiline_groups=repeated,shortfall_pct=round(100*(total-shortcut)/total,4), shortcut_gap_gbp=money(float(total)-float(shortcut)), top_multiline_keys=[dict(supplier=s,customer=c,month=m,framework=f,lines=int(k),sales_gbp=money(v)) for s,c,m,f,k,v in top_keys])
    f=fp('sales_total_gbp',answer['sales_total_gbp'],money(shortcut),'Business-key minimum retained')
    f.update(fp('spend_lines',n,groups,'Business-key count instead of line count',0))
    f.update(fp('exact_name_sales_gbp',answer['sales_total_gbp'],money(dropped),'Exact join to current framework names'))
    return answer,f


def historical_share(start,end,subject):
    doc=(ROOT/'output/documents/spending/gcloud_sales_pre2019/notes/gcloud_sales_landing_2018.html').read_text()
    assert 'by value' in doc and 'volume' in doc
    with connection() as c:
        base='''FROM fact_gcloud_sales_pre2019 WHERE return_month_iso BETWEEN ? AND ?'''
        if subject=='central':
            predicate="sector='Central Government'"
            alternate="sector='Wider Public Sector'"
        else:
            predicate="sme_status_at_time IN ('Micro','Small','Medium','SME (Unclassified)')"
            alternate="current_sme_status IN ('Micro','Small','Medium','SME (Unclassified)')"
        n,total,part_n,part,alt=c.execute(f'''SELECT count(*),sum(evidenced_spend),
             count(*) FILTER(WHERE {predicate}),sum(evidenced_spend) FILTER(WHERE {predicate}),
             sum(evidenced_spend) FILTER(WHERE {alternate}) {base}''',[start,end]).fetchone()
    a=dict(population_sales_gbp=money(total),attributed_sales_gbp=money(part),
           value_share_pct=round(100*part/total,4),line_share_pct=round(100*part_n/n,4),
           comparison_sales_gbp=money(alt),attributed_lines=part_n)
    f=fp('value_share_pct',a['value_share_pct'],a['line_share_pct'],'Sales-line denominator',0.0001)
    if subject!='central':
        f.update(fp('attributed_sales_gbp',a['attributed_sales_gbp'],money(alt),'Current SME status for historical awards'))
    return a,f


def procurement_balance(start,end):
    with connection() as c:
        c.execute('''CREATE TEMP TABLE base AS SELECT * FROM fact_procurement_award
                     WHERE slice_key BETWEEN ? AND ?''',[start,end])
        c.execute('''CREATE TEMP TABLE notices AS SELECT * EXCLUDE(rn) FROM
                     (SELECT *,row_number() OVER(PARTITION BY notice_id ORDER BY slice_key) rn FROM base) WHERE rn=1''')
        n,total=c.execute('SELECT count(*),sum(award_value_gbp) FROM notices').fetchone()
        raw,raw_total=c.execute('SELECT count(*),sum(award_value_gbp) FROM base').fetchone()
        panel_total=c.execute('''SELECT sum(award_value_gbp) FROM fact_procurement_award_panel
                     WHERE slice_key BETWEEN ? AND ?''',[start,end]).fetchone()[0]
        forward=c.execute('''SELECT count(*) FROM (SELECT * FROM base EXCEPT ALL
                     SELECT * FROM fact_procurement_award_panel WHERE slice_key BETWEEN ? AND ?)''',
                     [start,end]).fetchone()[0]
        reverse=c.execute('''SELECT count(*) FROM (SELECT * FROM fact_procurement_award_panel
                     WHERE slice_key BETWEEN ? AND ? EXCEPT ALL SELECT * FROM base)''',
                     [start,end]).fetchone()[0]
        assert forward == reverse == 0
        top=c.execute('''SELECT buyer_name,sum(award_value_gbp) v FROM notices GROUP BY buyer_name
                         ORDER BY v DESC,buyer_name LIMIT 3''').fetchall()
        repeated_ids=c.execute('SELECT notice_id FROM base GROUP BY notice_id HAVING count(*) > 1 ORDER BY notice_id').fetchall()
    a=dict(distinct_notices=n,repeated_rows=raw-n,award_total_gbp=money(total),
           combined_feed_total_gbp=money(raw_total+panel_total),
           inflation_pct=round(100*(raw_total+panel_total-total)/total,4),
           leading_buyers=[dict(buyer=b,value_gbp=money(v),share=round(v/total,6)) for b,v in top], repeated_notice_ids=[str(r[0]) for r in repeated_ids])
    f=fp('award_total_gbp',a['award_total_gbp'],a['combined_feed_total_gbp'],'Union fact and panel feeds')
    f.update(fp('distinct_notices',n,raw,'Count collection slices as awards',0))
    f.update(fp('award_total_without_dedupe',a['award_total_gbp'],money(raw_total),'Sum one feed without notice deduplication'))
    return a,f


def framework_reconcile(start,end,framework=None):
    with connection() as c:
        rows=c.execute('''SELECT s.framework_raw,s.framework,count(*),sum(s.evidenced_spend),
                          count(*) FILTER(WHERE d.framework_id IS NOT NULL)
                          FROM fact_gcloud_sales_pre2019 s LEFT JOIN dim_framework d
                          ON s.framework_raw=d.framework_name
                          WHERE s.return_month_iso BETWEEN ? AND ?
                          AND (? IS NULL OR s.framework=?) GROUP BY 1,2 ORDER BY 1,2''',
                          [start,end,framework,framework]).fetchall()
    total=math.fsum(float(r[3]) for r in rows); n=sum(r[2] for r in rows)
    matched=sum(r[4] for r in rows)
    exact_total=math.fsum(float(r[3]) for r in rows if r[4])
    a=dict(retained_lines=n,retained_sales_gbp=money(total),unmatched_lines=n-matched,
           at_risk_sales_gbp=money(total-exact_total),
           crosswalk=[dict(raw_label=r,framework=f,lines=k,sales_gbp=money(v)) for r,f,k,v,_ in rows], canonical_frameworks=sorted({str(r[1]) for r in rows}), exact_join_loss_pct=round(100*(total-exact_total)/total,4))
    f=fp('retained_lines',n,matched,'Exact raw-label join to current dimension',0)
    f.update(fp('retained_sales_gbp',money(total),money(exact_total),'Dimension-inner-join sales loss'))
    return a,f


def definition_coverage(by_supplier=False):
    with connection() as c:
        rows=c.execute('''SELECT s.service_id,s.supplier_name,d.document_type,d.fetch_status
                   FROM dim_service s LEFT JOIN fact_service_document d USING(service_id)
                   WHERE s.snapshot_date='2026-05' ORDER BY s.service_id,d.document_type''').fetchall()
    services={r[0] for r in rows}; suppliers={r[1] for r in rows}
    inventory={r[0] for r in rows if r[2] and re.search('service[-_ ]definition',r[2],re.I)}
    fetched={r[0] for r in rows if r[2] and re.search('service[-_ ]definition',r[2],re.I) and r[3]=='ok'}
    literal={r[0] for r in rows if (r[2] or '').lower()=='service_definition' and r[3]=='ok'}
    supplier_map={s:{r[0] for r in rows if r[1]==s} for s in suppliers}
    full=sorted(s for s,ids in supplier_map.items() if ids<=fetched)
    any_covered={s for s,ids in supplier_map.items() if ids&fetched}
    if by_supplier:
        a=dict(active_suppliers=len(suppliers),fully_evidenced_suppliers=len(full),
               partly_evidenced_suppliers=len(any_covered)-len(full),
               suppliers_without_evidence=len(suppliers-any_covered),fully_evidenced_names=full)
        f=fp('fully_evidenced_suppliers',len(full),len(any_covered),'Any service evidence mistaken for complete supplier coverage',0)
        with connection() as c:
            directory=c.execute('SELECT count(DISTINCT supplier_name) FROM dim_supplier').fetchone()[0]
        f.update(fp('active_suppliers',len(suppliers),directory,'Directory used instead of listed-service population',0))
    else:
        a=dict(listed_services=len(services),definition_inventory_services=len(inventory),
               readable_definition_services=len(fetched),uncovered_services=len(services-fetched),
               readable_share_pct=round(100*len(fetched)/len(services),4),
               missing_inventory_service_ids=sorted(services-inventory))
        f=fp('readable_definition_services',len(fetched),len(inventory),'Inventory interpreted as retrieved evidence',0)
        f.update(fp('literal_type_count',len(fetched),len(literal),'Literal service_definition filter',0))
        f.update(fp('readable_share_pct',a['readable_share_pct'],round(100*len(fetched)/len(inventory),4),
                    'Inventory-only denominator omits listed service',0.0001))
    return a,f


def lot_scope():
    path=ROOT/'output/documents/events/gcloud_event_pages/schema/gcloud_10_framework_agreement_page.html'
    text=path.read_text(); assert 'applications that are accessed over the internet' in text
    with connection() as c:
        rows=c.execute('''SELECT service_id,lot,service_name,description FROM dim_service
                          WHERE snapshot_date='2026-05' ORDER BY service_id''').fetchall()
        fetched={r[0] for r in c.execute('''SELECT DISTINCT service_id FROM fact_service_document
                  WHERE fetch_status='ok' AND regexp_matches(document_type,'(?i)service[-_ ]definition')''').fetchall()}
    scoped={r[0] for r in rows if r[1].strip().lower()=='lot 2: cloud software'}
    keyword={r[0] for r in rows if re.search(r'\bsoftware\b',(r[2] or '')+' '+(r[3] or ''),re.I)}
    a=dict(scoped_services=len(scoped),keyword_services=len(keyword),
           keyword_missed_services=len(scoped-keyword),readable_scoped_services=len(scoped&fetched),
           unsupported_scope_services=len(scoped-fetched), keyword_missed_service_ids=sorted(str(x) for x in scoped-keyword), unsupported_scope_service_ids=sorted(str(x) for x in scoped-fetched))
    f=fp('scoped_services',len(scoped),len(keyword),'Standalone software keyword used as contractual scope',0)
    f.update(fp('readable_scoped_services',len(scoped&fetched),len(scoped),'Lot membership mistaken for definition retrieval',0))
    return a,f


def eligibility():
    with connection() as c:
        rows=c.execute('''SELECT buyer_role,allowed,source_ppn_id,rule_effective_date,clause_text_ref
                       FROM fact_buyer_eligibility_rule WHERE framework_id='RM1557.14'
                       ORDER BY buyer_role''').fetchall()
    allowed=[r[0] for r in rows if r[1].lower()=='true'];denied=[r[0] for r in rows if r[1].lower()=='false']
    a=dict(permitted_roles=allowed,refused_roles=denied,permitted_fraction=round(len(allowed)/len(rows),6),
           authority_references=sorted({r[2] for r in rows}),effective_from=min(str(r[3]) for r in rows), rule_rows=[dict(role=str(role),allowed=str(ok).lower()=='true',source=str(src),effective_from=str(eff),clause=str(clause)) for role,ok,src,eff,clause in rows])
    f=fp('permitted_roles',allowed,[r[0] for r in rows],'Role presence interpreted as eligibility',0)
    f.update(fp('permitted_fraction',a['permitted_fraction'],len(rows)/len(rows),'All listed roles granted access',1e-6))
    return a,f


def undisclosed(start,end):
    with connection() as c:
        rows=c.execute('''SELECT notice_id,award_value_gbp,value_low_gbp,value_high_gbp
                    FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?
                    ORDER BY notice_id,slice_key''',[start,end]).fetchall()
    grouped={}
    for nid,value,low,high in rows:grouped.setdefault(nid,[]).append((value,low,high))
    missing={n:r for n,r in grouped.items() if all(v is None for v,_,_ in r)}
    bounded={n for n,r in missing.items() if any(l is not None or h is not None for _,l,h in r)}
    low={n for n,r in missing.items() if any(l is not None for _,l,_ in r)}
    high={n for n,r in missing.items() if any(h is not None for _,_,h in r)}
    a=dict(notice_count=len(grouped),undisclosed_awards=len(missing),with_any_bound=len(bounded),
           with_lower_bound=len(low),with_upper_bound=len(high),
           undisclosed_share_pct=round(100*len(missing)/len(grouped),4), with_both_bounds=len(low & high), bound_coverage_pct=round(100*len(bounded)/len(missing),4))
    f=fp('undisclosed_awards',len(missing),sum(v==0 for _,v,_,_ in rows),'Zero amount mistaken for undisclosed',0)
    f.update(fp('raw_missing_rows',len(missing),sum(v is None for _,v,_,_ in rows),'Collection rows instead of notices',0))
    f.update(fp('with_any_bound',len(bounded),len(low)+len(high),'Double-count notices carrying both bounds',0))
    return a,f


def policy_terms(generation):
    if generation=='10':
        from pypdf import PdfReader
        p=ROOT/'output/documents/framework/gcloud_framework_docs/schema/gcloud_10_framework_agreement_pdf.pdf'
        text=' '.join(' '.join((pg.extract_text() or '') for pg in PdfReader(p).pages).split())
        m=re.search(r'Call-Off Contract length:\s*Up to\s*(\d+)\s+months\s+plus\s*(\d+)\s+optional extension periods of up to\s*(\d+)\s+months',text,re.I)
        initial,count,extension=map(int,m.groups())
        return initial,initial+count*extension
    text=(ROOT/'output/documents/policy/gcloud_policy_guidance/domain/gcloud_14_how_to_buy.html').read_text()
    text=re.sub('<[^>]+>',' ',text)
    m=re.search(r'total call-off length should not be for more than\s+(\d+)\s+months',text,re.I)
    initial=re.search(r'(\d+)\s+months.{0,60}initial|initial.{0,80}?(\d+)\s+months',text,re.I|re.S)
    return int(next(g for g in initial.groups() if g)),int(m.group(1))


def duration_balance(start,end,generation,notice_level=False):
    initial,cap=policy_terms(generation)
    with connection() as c:
        rows=c.execute('''SELECT notice_id,duration_months,award_value_gbp FROM fact_procurement_award
                         WHERE slice_key BETWEEN ? AND ? ORDER BY notice_id,slice_key''',[start,end]).fetchall()
    if notice_level:rows=list({r[0]:r for r in reversed(rows)}.values())
    numeric=[]
    for nid,d,v in rows:
        try:numeric.append((nid,float(d),v))
        except (ValueError,TypeError):pass
    within=[r for r in numeric if r[1]<=cap]; naive=[r for r in numeric if r[1]<=initial]
    a=dict(permitted_value_gbp=money(math.fsum(float(r[2]) for r in within if r[2] is not None)),
           over_horizon_awards=len(numeric)-len(within),numeric_duration_awards=len(numeric),
           missing_duration_awards=len(rows)-len(numeric),
           compliant_fraction=round(len(within)/len(numeric),6),maximum_months=cap)
    f=fp('permitted_value_gbp',a['permitted_value_gbp'],money(math.fsum(float(r[2]) for r in naive if r[2] is not None)),
          'Initial term without optional extensions')
    f.update(fp('over_horizon_awards',a['over_horizon_awards'],len(numeric)-len(naive),'Initial-only exception queue',0))
    f.update(fp('compliant_fraction',a['compliant_fraction'],round(len(within)/len(rows),6),'Missing durations included in denominator',1e-6))
    return a,f


def management_charge(start,end,tagged=True,notice_level=True):
    html=(ROOT/'output/documents/events/gcloud_event_pages/schema/gcloud_10_framework_agreement_page.html').read_text()
    rate=float(re.search(r'Management Charge.*?currently set at\s*([\d.]+)%',html,re.I|re.S).group(1))/100
    ceiling=float(re.search(r'Management Charge.*?amount of up to\s*([\d.]+)%',html,re.I|re.S).group(1))/100
    with connection() as c:
        rows=c.execute('''SELECT notice_id,award_value_gbp,matched_terms FROM fact_procurement_award
                        WHERE slice_key BETWEEN ? AND ? ORDER BY notice_id,slice_key''',[start,end]).fetchall()
    if tagged:rows=[r for r in rows if 'g_cloud' in (r[2] or '').lower()]
    raw_total=math.fsum(float(r[1]) for r in rows if r[1] is not None)
    if notice_level:rows=list({r[0]:r for r in reversed(rows)}.values())
    disclosed=[r for r in rows if r[1] is not None];base=math.fsum(float(r[1]) for r in disclosed)
    a=dict(disclosed_awards=len(disclosed),undisclosed_awards=len(rows)-len(disclosed),
           charge_base_gbp=money(base),current_charge_gbp=money(base*rate),
           ceiling_charge_gbp=money(base*ceiling),rate_gap_gbp=money(base*(ceiling-rate)))
    f=fp('current_charge_gbp',a['current_charge_gbp'],a['ceiling_charge_gbp'],'Ceiling applied as current charge')
    f.update(fp('raw_row_charge_gbp',a['current_charge_gbp'],money(raw_total*rate),'Repeated slice awards retained'))
    return a,f


def department_balance(start,end,department):
    with connection() as c:
        rows=c.execute('''SELECT amount_gbp,expense_type,return_month_iso FROM fact_dept_spend_over25k
                         WHERE department=? AND return_month_iso BETWEEN ? AND ?
                         ORDER BY return_month_iso,expense_type,amount_gbp''',[department,start,end]).fetchall()
    parsed=[];direct=[];nulls=0;groups={}
    for raw,expense,month in rows:
        if raw is None or not raw.strip():nulls+=1
        try:direct.append(float(raw))
        except (ValueError,TypeError):pass
        try:
            value=float(raw.strip().replace('£','').replace(',',''))
            parsed.append(value);groups.setdefault(expense,[]).append(value)
        except (ValueError,TypeError,AttributeError):pass
    a=dict(total_rows=len(rows),parsed_rows=len(parsed),review_rows=len(rows)-len(parsed),
           parsed_total_gbp=money(math.fsum(parsed)),direct_cast_total_gbp=money(math.fsum(direct)),
           expense_totals=[dict(expense_type=e,rows=len(v),value_gbp=money(math.fsum(v)))
                           for e,v in sorted(groups.items(),key=lambda x:(x[0] is None,x[0] or ''))])
    f=fp('parsed_total_gbp',a['parsed_total_gbp'],a['direct_cast_total_gbp'],'Cast formatted currency without normalization')
    f.update(fp('parsed_rows',len(parsed),len(direct),'Direct cast silently drops formatted values',0))
    return a,f


def timeline():
    with connection() as c:
        rows=c.execute('SELECT framework_id,start_date,end_date FROM dim_framework ORDER BY framework_id').fetchall()
        events=c.execute('SELECT event_id,framework_id,event_date,event_kind FROM fact_framework_event ORDER BY event_date NULLS LAST,event_id').fetchall()
        copy=c.execute('SELECT count(*) FROM fact_framework_event_2').fetchone()[0]
    def date(s):return dt.date.fromisoformat(s+'-01' if len(s)==7 else s)
    overlaps=[]
    for i,(a,sa,ea) in enumerate(rows):
        for b,sb,eb in rows[i+1:]:
            start=max(date(sa),date(sb));end=min(date(ea),date(eb))
            if start<=end:overlaps.append(dict(first=a,second=b,days=(end-start).days+1))
    differences=[]
    register={r[0]:date(r[1]) for r in rows}
    for eid,framework,when,kind in events:
        if kind=='framework_go_live' and when!=register[framework]:
            differences.append(dict(framework=framework,register_start=str(register[framework]),
                                    announced_live=str(when),days=(when-register[framework]).days))
    a=dict(chronology=[dict(notice=e,date=str(d) if d else None) for e,_,d,_ in events],
           undated_notices=sum(d is None for _,_,d,_ in events),
           register_overlap_pairs=overlaps,overlap_days=sum(r['days'] for r in overlaps),
           launch_discrepancies=differences,distinct_transition_notices=len(events))
    a['source_duplicate_rows']=int(copy)
    a['framework_periods']=[dict(framework=str(fid),start=str(sa),end=str(ea)) for fid,sa,ea in rows]
    f=fp('distinct_transition_notices',len(events),len(events)+copy,'Concatenate duplicate event extracts',0)
    f.update(fp('overlap_days',a['overlap_days'],sum(max(0,r['days']-1) for r in overlaps),'Exclusive-end interpretation',0))
    f.update(fp('launch_discrepancies',differences,[], 'Register start accepted as launch announcement',0))
    return a,f


def filing(as_of):
    import pyarrow.parquet as pq
    root=ROOT/'output/datasets'
    roster=root/'catalog/tables/dim_supplier/2026-05.parquet'
    if not roster.exists():roster=root/'supplier/tables/dim_supplier/2026-05.parquet'
    norm=lambda s:re.sub('[^a-z0-9]','',(s or '').lower())
    names={r['supplier_name'] for r in pq.read_table(roster,columns=['supplier_name']).to_pylist() if r['supplier_name']}
    mapping={}
    for n in sorted(names):mapping.setdefault(norm(n),n)
    records=[json.loads(p.read_text()) for p in sorted((root/'supplier/raw/companies_house_supplier').glob('*.json')) if not p.name.startswith('_')]
    active=[r for r in records if norm(r.get('company_name')) in mapping and r.get('company_status','').lower()=='active']
    dated=[r for r in active if (r.get('accounts') or {}).get('next_due')]
    due=[r for r in dated if dt.date.fromisoformat(r['accounts']['next_due'])<dt.date.fromisoformat(as_of)]
    flagged=[r for r in active if (r.get('accounts') or {}).get('overdue') is True]
    a=dict(active_matched_suppliers=len(active),dated_accounts=len(dated),overdue_suppliers=len(due),
           overdue_share_pct=round(100*len(due)/len(active),4),
           exceptions=sorted([dict(supplier_name=mapping[norm(r['company_name'])],company_number=r['company_number'],
                                   next_due=r['accounts']['next_due']) for r in due],key=lambda r:(r['supplier_name'],r['company_number'])))
    f=fp('overdue_suppliers',len(due),len(flagged),'Stored overdue boolean instead of deadline at reporting date',0)
    f.update(fp('active_matched_suppliers',len(active),len(names),'Roster population replaces active company matches',0))
    return a,f


def filing_legal_form_breakdown(as_of):
    """Reconcile the May supplier roster to active Companies House records,
    retaining every legal-form cohort and recalculating overdue at the cutoff.
    """
    import pyarrow.parquet as pq
    root = ROOT/'output/datasets'
    roster = root/'catalog/tables/dim_supplier/2026-05.parquet'
    if not roster.exists(): roster = root/'supplier/tables/dim_supplier/2026-05.parquet'
    norm = lambda s: re.sub('[^a-z0-9]', '', (s or '').lower())
    names = {r['supplier_name'] for r in pq.read_table(roster, columns=['supplier_name']).to_pylist() if r['supplier_name']}
    mapping = {norm(n): n for n in names}
    records = [json.loads(p.read_text()) for p in sorted((root/'supplier/raw/companies_house_supplier').glob('*.json')) if not p.name.startswith('_')]
    active = [r for r in records if norm(r.get('company_name')) in mapping and r.get('company_status', '').lower() == 'active']
    by = {}
    cutoff = dt.date.fromisoformat(as_of)
    for r in active:
        typ = r.get('type') or '<unrecorded legal form>'
        z = by.setdefault(typ, {'matched_active': 0, 'dated_accounts': 0, 'overdue_accounts': 0})
        z['matched_active'] += 1
        due = (r.get('accounts') or {}).get('next_due')
        if due:
            z['dated_accounts'] += 1
            if dt.date.fromisoformat(due) < cutoff: z['overdue_accounts'] += 1
    breakdown = []
    for typ in sorted(by):
        z = by[typ]
        breakdown.append({'legal_form': typ, 'matched_active': z['matched_active'], 'dated_accounts': z['dated_accounts'],
                          'overdue_accounts': z['overdue_accounts'],
                          'overdue_share_pct': round(100 * z['overdue_accounts'] / z['matched_active'], 4) if z['matched_active'] else 0.0})
    answer = {'legal_form_breakdown': breakdown, 'dimension_deadline_columns': 0,
              'coverage_verdict': 'json_deadline_required', 'as_of_date': as_of}
    fingerprints = {
        'legal_form_breakdown': {'correct': breakdown, 'naive': [{'legal_form': 'ltd', 'matched_active': len(active), 'dated_accounts': len(active), 'overdue_accounts': 0, 'overdue_share_pct': 0.0}], 'tol': 0,
                                 'context': 'All active roster matches collapsed into one legal form'},
        'dimension_deadline_columns': {'correct': 0, 'naive': 1, 'tol': 0, 'context': 'Supplier dimension assumed to carry filing deadlines'},
        'overdue_accounts': {'correct': sum(z['overdue_accounts'] for z in by.values()), 'naive': 0, 'tol': 0, 'context': 'Stored overdue flag or no deadline comparison'},
    }
    return answer, fingerprints


def exclusions(start,end):
    from pypdf import PdfReader
    p=ROOT/'output/documents/framework/gcloud_framework_docs/schema/gcloud_10_framework_agreement_pdf.pdf'
    text=' '.join((pg.extract_text() or '').lower() for pg in PdfReader(p).pages)
    assert all(t in text for t in ['hardware','colocation','recruitment','contractor','ir35','bespoke'])
    with connection() as c:
        rows=c.execute('''SELECT notice_id,title,description,award_value_gbp FROM fact_procurement_award
                 WHERE slice_key BETWEEN ? AND ? ORDER BY notice_id,slice_key''',[start,end]).fetchall()
    candidates=[r for r in rows if 'cloud' in ((r[1] or '')+' '+(r[2] or '')).lower()]
    excluded=[r for r in candidates if re.search('hardware|colocation|recruit|contractor|bespoke development|inside ir35',
                                              (r[1] or '')+' '+(r[2] or ''),re.I)]
    candidate_value=money(math.fsum(float(r[3]) for r in candidates if r[3] is not None))
    excluded_value=money(math.fsum(float(r[3]) for r in excluded if r[3] is not None))
    a=dict(candidate_award_rows=len(candidates),eligible_value_gbp=money(candidate_value-excluded_value),
           excluded_awards=len(excluded),excluded_value_gbp=excluded_value,
           excluded_notice_count=len({r[0] for r in excluded}))
    f=fp('eligible_value_gbp',a['eligible_value_gbp'],candidate_value,'Accept all cloud-description matches')
    f.update(fp('excluded_awards',len(excluded),a['excluded_notice_count'],'Notice count substituted for excluded row count',0))
    return a,f


def pricing(users):
    from pypdf import PdfReader
    p=ROOT/'output/documents/documents/gcloud_service_detail_docs_g14/pricing_document/710077046184936-pricing_document-710077046184936-pricing-document-2024-04-23-1345.pdf'
    text=' '.join(' '.join(pg.extract_text() or '' for pg in PdfReader(p).pages).split())
    m=re.search(r'iboss\s*-\s*Zero Trust Core Package\s*-\s*Commercial\s*\(Price Per User/Per Year\)\s*£([\d.]+)\s*\(£([\d.]+)\s+per year MOQ\)',text,re.I)
    rate,floor=map(float,m.groups());assert users<1000
    with connection() as c:
        visible=c.execute("SELECT visible_price FROM dim_service WHERE service_id='710077046184936'").fetchone()[0]
    catalogue=float(re.search(r'£\s*([\d.]+)',visible).group(1))*users
    subtotal=rate*users; approved=max(subtotal,floor)
    a=dict(approved_annual_charge_gbp=money(approved),minimum_order_floor_gbp=money(floor),
           supplier_tier_subtotal_gbp=money(subtotal),catalogue_subtotal_gbp=money(catalogue),
           floor_uplift_gbp=money(approved-subtotal))
    f=fp('approved_annual_charge_gbp',money(approved),money(catalogue),'Catalogue headline rate without supplier tier or minimum')
    f.update(fp('supplier_minimum_omitted',money(approved),money(subtotal),'Supplier tier multiplication omits annual minimum'))
    return a,f


def architecture():
    from pypdf import PdfReader
    with connection() as c:
        path=c.execute("""SELECT saved_as FROM fact_service_document WHERE service_id='951461039996533'
                AND fetch_status='ok' AND regexp_matches(document_type,'(?i)service[-_ ]definition') ORDER BY saved_as""").fetchone()[0]
    pages=[p.extract_text() or '' for p in PdfReader(ROOT/path).pages]
    joined=' '.join(' '.join(pages).split())
    database=re.search(r'back-end database is (Azure SQL)',joined,re.I).group(1)
    regions=re.search(r'hosted in a (UK South or UK West data centre)',joined,re.I).group(1)
    rest=re.search(r'encrypted at rest using (TDE \(Transparent Data Encryption\))',joined,re.I).group(1)
    storage=re.findall(r'Azure blob storage|premium managed disk',joined,re.I)
    a=dict(database=database,hosting_statement=regions,encryption_at_rest=rest,
           storage_options=list(dict.fromkeys(storage)),
           architecture_pages=[i+1 for i,p in enumerate(pages) if 'Azure SQL' in p],
           onboarding_pages=[i+1 for i,p in enumerate(pages) if re.search(r'Stage\s+1',p)])
    with connection() as c:
        typed=c.execute("SELECT attribute_value FROM fact_service_attribute WHERE service_id='951461039996533' AND attribute_value IS NOT NULL ORDER BY attribute_value").fetchall()
    f=fp('storage_options',a['storage_options'],[r[0] for r in typed],'Typed service attributes used instead of definition text',0)
    return a,f

def buyer_mix(framework,start,end):
    guidance=(ROOT/'output/documents/spending/gcloud_sales_pre2019/notes/gcloud_sales_landing_2018.html').read_text()
    assert 'by value' in guidance and 'volume' in guidance
    with connection() as c:
        rows=c.execute('''SELECT sector,evidenced_spend FROM fact_gcloud_sales_pre2019
          WHERE framework=? AND return_month_iso BETWEEN ? AND ? ORDER BY sector,evidenced_spend''',[framework,start,end]).fetchall()
    allv=math.fsum(float(v) for _,v in rows);central=[v for s,v in rows if s=='Central Government']; wider=[v for s,v in rows if s=='Wider Public Sector']
    a=dict(all_rows=len(rows),all_value_gbp=money(allv),central_rows=len(central),central_value_gbp=money(math.fsum(central)),central_value_share=round(100*math.fsum(central)/allv,4),central_volume_share=round(100*len(central)/len(rows),4),wider_public_rows=len(wider),wider_public_value_gbp=money(math.fsum(wider)),denominator_rule='value_share_with_separate_volume' if 'by value' in guidance else 'volume_only')
    f=fp('all_rows',a['all_rows'],a['central_rows'],'Central-only population',0);f.update(fp('central_value_share',a['central_value_share'],a['central_volume_share'],'Line count used as value denominator',0.0001));return a,f


def inventory_audit():
    with connection() as c:
        rows=c.execute('''SELECT service_id,fetch_status FROM fact_service_document
                       ORDER BY service_id,fetch_status''').fetchall()
    inventory={r[0] for r in rows};readable={r[0] for r in rows if r[1]=='ok'}
    missing=inventory-readable
    inventory_rows=len(rows)
    retrieved_ok_rows=sum(r[1]=='ok' for r in rows)
    planned_rows=inventory_rows-retrieved_ok_rows
    a=dict(inventory_rows=inventory_rows,retrieved_ok_rows=retrieved_ok_rows,planned_rows=planned_rows,
           inventory_services=len(inventory),readable_services=len(readable),
           readable_share=round(len(readable)/len(inventory),4),
           unretrieved_services=len(missing),
           unretrieved_service_ids=sorted(missing))
    f=fp('readable_services',len(readable),len(inventory),'Treat planned inventory as retrieved evidence',0)
    f.update(fp('readable_share',a['readable_share'],sum(r[1]=='ok' for r in rows)/len(rows),
                'Document-row denominator instead of service coverage',0.00005))
    f.update(fp('inventory_rows',inventory_rows,inventory_services_naive:=len(inventory),'Service count substituted for document rows',0))
    f.update(fp('retrieved_ok_rows',retrieved_ok_rows,inventory_rows,'All inventory rows treated as retrieved',0))
    f.update(fp('planned_rows',planned_rows,0,'Unretrieved rows omitted from the reconciliation',0))
    return a,f


def sme_mix(start, end, framework):
    """Reconcile award-time SME attribution for one canonical framework slice."""
    doc = (ROOT/'output/documents/spending/gcloud_sales_pre2019/notes/gcloud_sales_landing_2018.html').read_text()
    assert 'by value' in doc and 'volume' in doc
    with connection() as c:
        rows = c.execute('''SELECT evidenced_spend, sme_status_at_time, current_sme_status
                            FROM fact_gcloud_sales_pre2019
                            WHERE framework=? AND return_month_iso BETWEEN ? AND ?
                            ORDER BY return_month_iso, supplier_name, customer_name, evidenced_spend''',
                         [framework, start, end]).fetchall()
        groups, total_groups = c.execute('''SELECT count(*) FILTER (WHERE n>1), count(*)
          FROM (SELECT count(*) n FROM fact_gcloud_sales_pre2019
                WHERE framework=? AND return_month_iso BETWEEN ? AND ?
                GROUP BY supplier_name,customer_name,return_month_iso,framework)''',
                                         [framework, start, end]).fetchone()
    sme = {'Micro','Small','Medium','SME (Unclassified)'}
    total = math.fsum(float(r[0]) for r in rows)
    award = [r for r in rows if r[1] in sme]
    current = [r for r in rows if r[2] in sme]
    award_value = math.fsum(float(r[0]) for r in award)
    current_value = math.fsum(float(r[0]) for r in current)
    n = len(rows)
    a = dict(framework=framework, sales_lines=n, award_time_sme_lines=len(award),
             award_time_sme_sales_gbp=money(award_value), current_sme_sales_gbp=money(current_value),
             all_sales_gbp=money(total), value_share_pct=round(100*award_value/total,4),
             line_share_pct=round(100*len(award)/n,4), status_shift_gbp=money(current_value-award_value),
             repeated_business_groups=int(groups), business_groups=int(total_groups))
    f = fp('value_share_pct', a['value_share_pct'], a['line_share_pct'],
           'Sales-line denominator for framework slice', 0.0001)
    f.update(fp('award_time_sme_sales_gbp', a['award_time_sme_sales_gbp'], a['current_sme_sales_gbp'],
                'Current status substituted for award-time classification'))
    f.update(fp('sales_lines', a['sales_lines'], a['business_groups'],
                'Business-key groups substituted for spend lines', 0))
    return a, f


def buyer_reconciliation(framework, start, end):
    """Reconcile exact sector labels and value/volume denominators for one slice."""
    guidance = (ROOT/'output/documents/spending/gcloud_sales_pre2019/notes/gcloud_sales_landing_2018.html').read_text()
    assert 'by value' in guidance and 'volume' in guidance
    with connection() as c:
        rows = c.execute('''SELECT sector,evidenced_spend FROM fact_gcloud_sales_pre2019
                            WHERE framework=? AND return_month_iso BETWEEN ? AND ?
                            ORDER BY sector,evidenced_spend''', [framework, start, end]).fetchall()
    total = math.fsum(float(v) for _,v in rows)
    sectors = sorted({s for s,_ in rows})
    central = [float(v) for s,v in rows if s == 'Central Government']
    wider = [float(v) for s,v in rows if s == 'Wider Public Sector']
    cv, wv = math.fsum(central), math.fsum(wider)
    a = dict(framework=framework, sales_lines=len(rows), sector_count=len(sectors),
             central_lines=len(central), central_sales_gbp=money(cv), wider_sales_gbp=money(wv),
             all_sales_gbp=money(total), central_value_share_pct=round(100*cv/total,4),
             central_line_share_pct=round(100*len(central)/len(rows),4),
             central_plus_wider_share_pct=round(100*(cv+wv)/total,4))
    f = fp('central_value_share_pct', a['central_value_share_pct'], a['central_line_share_pct'],
           'Spend-line denominator for buyer share', 0.0001)
    f.update(fp('central_plus_wider_share_pct', a['central_plus_wider_share_pct'], 100.0,
                'Two-label denominator omits other sectors', 0.0001))
    f.update(fp('sector_count', a['sector_count'], 2, 'Only highlighted sectors retained', 0))
    return a, f


def management_charge_reconciliation(start, end):
    """Calculate live and ceiling charges while exposing tag, notice and bound coverage."""
    html = (ROOT/'output/documents/events/gcloud_event_pages/schema/gcloud_10_framework_agreement_page.html').read_text()
    rate = float(re.search(r'Management Charge.*?currently set at\s*([\d.]+)%', html, re.I|re.S).group(1))/100
    ceiling = float(re.search(r'Management Charge.*?amount of up to\s*([\d.]+)%', html, re.I|re.S).group(1))/100
    with connection() as c:
        rows = c.execute('''SELECT notice_id,award_value_gbp,value_low_gbp,value_high_gbp,matched_terms
                            FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?
                            ORDER BY notice_id,slice_key''', [start,end]).fetchall()
    tagged = [r for r in rows if 'g_cloud' in (r[4] or '').lower()]
    raw_rows = len(tagged)
    by_notice = {}
    for r in reversed(tagged): by_notice.setdefault(r[0], r)
    notices = list(by_notice.values())
    disclosed = [r for r in notices if r[1] is not None]
    undisclosed = [r for r in notices if r[1] is None]
    bounded = [r for r in undisclosed if r[2] is not None or r[3] is not None]
    base = math.fsum(float(r[1]) for r in disclosed)
    a = dict(raw_tagged_rows=raw_rows, distinct_tagged_notices=len(notices), repeated_tagged_rows=raw_rows-len(notices),
             charge_base_gbp=money(base), current_charge_gbp=money(base*rate), ceiling_charge_gbp=money(base*ceiling),
             rate_gap_gbp=money(base*(ceiling-rate)), disclosed_awards=len(disclosed),
             undisclosed_awards=len(undisclosed), bounded_undisclosed_awards=len(bounded))
    f = fp('current_charge_gbp', a['current_charge_gbp'], a['ceiling_charge_gbp'],
           'Contract ceiling mistaken for live rate')
    raw_base = math.fsum(float(r[1]) for r in tagged if r[1] is not None)
    f.update(fp('charge_base_gbp', a['charge_base_gbp'], money(raw_base), 'Raw repeated rows retained', 0.01))
    f.update(fp('distinct_tagged_notices', a['distinct_tagged_notices'], raw_rows,
                'Collection rows treated as notices', 0))
    f.update(fp('undisclosed_awards', a['undisclosed_awards'], 0, 'NULL award treated as zero', 0))
    return a, f


def duration_reconciliation(start, end, generation, notice_level=True):
    """Apply the agreement term cap to a partition, retaining missing and repeated rows."""
    initial, cap = policy_terms(generation)
    with connection() as c:
        rows = c.execute('''SELECT notice_id,duration_months,award_value_gbp FROM fact_procurement_award
                            WHERE slice_key BETWEEN ? AND ? ORDER BY notice_id,slice_key''', [start,end]).fetchall()
    raw_count = len(rows)
    if notice_level:
        rows = list({r[0]: r for r in reversed(rows)}.values())
    numeric=[]
    for nid,d,v in rows:
        try: numeric.append((nid,float(d),v))
        except (ValueError,TypeError): pass
    within=[r for r in numeric if r[1] <= cap]
    initial_within=[r for r in numeric if r[1] <= initial]
    a=dict(raw_rows=raw_count, distinct_notices=len(rows), repeated_rows=raw_count-len(rows),
           numeric_duration_awards=len(numeric), missing_duration_awards=len(rows)-len(numeric),
           over_horizon_awards=len(numeric)-len(within), compliant_fraction=round(len(within)/len(numeric),6),
           permitted_value_gbp=money(math.fsum(float(r[2]) for r in within if r[2] is not None)),
           maximum_months=cap)
    f=fp('permitted_value_gbp',a['permitted_value_gbp'],money(math.fsum(float(r[2]) for r in initial_within if r[2] is not None)),
          'Initial term used instead of extension-inclusive cap')
    f.update(fp('over_horizon_awards',a['over_horizon_awards'],len(numeric)-len(initial_within),'Initial-only exception queue',0))
    f.update(fp('compliant_fraction',a['compliant_fraction'],round(len(within)/len(rows),6),'Missing durations included in denominator',1e-6))
    f.update(fp('distinct_notices',a['distinct_notices'],a['raw_rows'],'Repeated snapshots retained',0))
    return a,f


def filing_reconciliation(as_of):
    """Match active roster suppliers to Companies House and recompute overdue at an as-of date."""
    import pyarrow.parquet as pq
    root=ROOT/'output/datasets'; roster=root/'catalog/tables/dim_supplier/2026-05.parquet'
    if not roster.exists(): roster=root/'supplier/tables/dim_supplier/2026-05.parquet'
    norm=lambda s:re.sub('[^a-z0-9]','',(s or '').lower())
    names={r['supplier_name'] for r in pq.read_table(roster,columns=['supplier_name']).to_pylist() if r['supplier_name']}
    mapping={}
    for n in sorted(names): mapping.setdefault(norm(n),n)
    records=[json.loads(p.read_text()) for p in sorted((root/'supplier/raw/companies_house_supplier').glob('*.json')) if not p.name.startswith('_')]
    active=[r for r in records if norm(r.get('company_name')) in mapping and r.get('company_status','').lower()=='active']
    dated=[r for r in active if (r.get('accounts') or {}).get('next_due')]
    due=[r for r in dated if dt.date.fromisoformat(r['accounts']['next_due']) < dt.date.fromisoformat(as_of)]
    flagged=[r for r in active if (r.get('accounts') or {}).get('overdue') is True]
    exceptions=sorted([dict(supplier_name=mapping[norm(r['company_name'])], company_number=r['company_number'], next_due=r['accounts']['next_due']) for r in due], key=lambda r:(r['supplier_name'],r['company_number']))
    a=dict(active_matched_suppliers=len(active), dated_accounts=len(dated), undated_accounts=len(active)-len(dated),
           overdue_suppliers=len(due), overdue_share_pct=round(100*len(due)/len(active),4), stored_flag_overdue=len(flagged),
           exceptions=exceptions, as_of_date=as_of)
    f=fp('overdue_suppliers',a['overdue_suppliers'],len(flagged),'Stored overdue flag instead of as-of deadline',0)
    f.update(fp('active_matched_suppliers',a['active_matched_suppliers'],len(names),'Roster rows replace active company matches',0))
    f.update(fp('undated_accounts',a['undated_accounts'],0,'Undated accounts treated as dated',0))
    return a,f


def procurement_reconciliation(start, end):
    """Reconcile a source/panel window with notice-level retention and buyer concentration."""
    with connection() as c:
        c.execute('''CREATE TEMP TABLE src_recon AS SELECT * FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?''',[start,end])
        c.execute('''CREATE TEMP TABLE notice_recon AS SELECT * EXCLUDE(rn) FROM
                     (SELECT *,row_number() OVER(PARTITION BY notice_id ORDER BY slice_key) rn FROM src_recon) WHERE rn=1''')
        src_rows, src_total = c.execute('SELECT count(*),sum(award_value_gbp) FROM src_recon').fetchone()
        panel_rows, panel_total = c.execute('''SELECT count(*),sum(award_value_gbp) FROM fact_procurement_award_panel WHERE slice_key BETWEEN ? AND ?''',[start,end]).fetchone()
        match = c.execute('''SELECT count(*) FROM (SELECT * FROM src_recon INTERSECT ALL
                             SELECT * FROM fact_procurement_award_panel WHERE slice_key BETWEEN ? AND ?)''',[start,end]).fetchone()[0]
        n,total = c.execute('SELECT count(*),sum(award_value_gbp) FROM notice_recon').fetchone()
        top = c.execute('''SELECT buyer_name,sum(award_value_gbp) v FROM notice_recon GROUP BY buyer_name
                           ORDER BY v DESC,buyer_name LIMIT 3''').fetchall()
    total=float(total or 0); src_total=float(src_total or 0); panel_total=float(panel_total or 0)
    a=dict(source_rows=int(src_rows), panel_rows=int(panel_rows), matching_panel_rows=int(match), distinct_notices=int(n),
           repeated_rows=int(src_rows-n), dedup_award_total_gbp=money(total), combined_feed_total_gbp=money(src_total+panel_total),
           inflation_pct=round(100*(src_total+panel_total-total)/total,4),
           leading_buyers=[dict(buyer=b,value_gbp=money(v),share=round(float(v)/total,6)) for b,v in top])
    f=fp('dedup_award_total_gbp',a['dedup_award_total_gbp'],a['combined_feed_total_gbp'],'Panel copy unioned as new awards')
    f.update(fp('dedup_award_total_gbp',a['dedup_award_total_gbp'],money(src_total),'Repeated notices not reduced'))
    f.update(fp('distinct_notices',a['distinct_notices'],a['source_rows'],'Collection rows counted as notices',0))
    f.update(fp('matching_panel_rows',a['matching_panel_rows'],0,'Panel equality not tested',0))
    return a,f

def rebuild_department_balance(start, end, department):
    answer, _ = department_balance(start, end, department)
    with connection() as c:
        rows = c.execute("SELECT amount_gbp, supplier_name, return_month_iso FROM fact_dept_spend_over25k WHERE department=? AND return_month_iso BETWEEN ? AND ?", [department, start, end]).fetchall()
    vals=[]; negative=[]; suppliers=set(); months=set(); formatted=0
    for raw,supplier,month in rows:
        if supplier: suppliers.add(supplier)
        if month: months.add(month)
        try:
            v=float((raw or '').strip().replace('£','').replace(',','')); vals.append(v)
            if v < 0: negative.append(v)
            if raw is not None and any(ch in raw for ch in '£,'): formatted += 1
        except (TypeError,ValueError,AttributeError): pass
    answer.update(negative_adjustment_rows=len(negative), negative_adjustment_gbp=money(math.fsum(negative)), distinct_suppliers=len(suppliers), covered_months=len(months), formatted_currency_rows=formatted, reconciliation_verdict='normalize_currency_and_retain_signed_rows' if answer['review_rows'] or formatted else 'direct_cast_sufficient')
    fps={'negative_adjustment_gbp':{'correct':answer['negative_adjustment_gbp'],'naive':1.0,'tol':0.01,'context':'Signed adjustments retained'},'distinct_suppliers':{'correct:':answer['distinct_suppliers'],'naive':len(rows),'tol':0,'context':'Supplier population'},'covered_months':{'correct':answer['covered_months'],'naive':1,'tol':0,'context':'Reporting-month coverage'},'formatted_currency_rows':{'correct':formatted,'naive':0,'tol':0,'context':'Currency text normalization'}}
    fps['distinct_suppliers']['correct']=fps['distinct_suppliers'].pop('correct:')
    return answer,fps

def rebuild_framework_reconcile(start, end, framework=None):
    answer, _ = framework_reconcile(start, end, framework)
    with connection() as c:
        rows=c.execute("SELECT s.framework_raw,s.framework,s.evidenced_spend,d.framework_id FROM fact_gcloud_sales_pre2019 s LEFT JOIN dim_framework d ON s.framework_raw=d.framework_name WHERE s.return_month_iso BETWEEN ? AND ? AND (? IS NULL OR s.framework=?)", [start,end,framework,framework]).fetchall()
    matched=[float(r[2]) for r in rows if r[3] is not None]; labels={r[0] for r in rows}; canon={r[1] for r in rows}
    answer.update(matched_sales_gbp=money(math.fsum(matched)), matched_share_pct=round(100*math.fsum(matched)/math.fsum(float(r[2]) for r in rows),4) if rows else 0.0, raw_label_count=len(labels), canonical_framework_count=len(canon), exact_join_loss_pct=round(100*(1-(math.fsum(matched)/math.fsum(float(r[2]) for r in rows))) if rows else 0.0,4), canonical_frameworks=sorted(canon), join_recommendation='retain_historical_labels_and_publish_crosswalk' if answer['unmatched_lines'] else 'use_register_join')
    fps={'matched_sales_gbp':{'correct':answer['matched_sales_gbp'],'naive':answer['retained_sales_gbp'],'tol':0.01,'context':'Register matched subset'},'matched_share_pct':{'correct':answer['matched_share_pct'],'naive':100.0,'tol':0.0001,'context':'Matched value share'},'raw_label_count':{'correct':len(labels),'naive':0,'tol':0,'context':'Raw labels before canonicalisation'},'exact_join_loss_pct':{'correct':answer['exact_join_loss_pct'],'naive':0.0,'tol':0.0001,'context':'Exact-name join loss'}}
    return answer,fps

def rebuild_buyer_mix(framework,start,end):
    answer,_=buyer_mix(framework,start,end)
    with connection() as c: rows=c.execute("SELECT sector,evidenced_spend FROM fact_gcloud_sales_pre2019 WHERE framework=? AND return_month_iso BETWEEN ? AND ?",[framework,start,end]).fetchall()
    central=[float(v) for s,v in rows if s=='Central Government']; wider=[float(v) for s,v in rows if s=='Wider Public Sector']; other=[float(v) for s,v in rows if s not in ('Central Government','Wider Public Sector')]
    answer.update(wider_public_value_share_pct=round(100*math.fsum(wider)/math.fsum(float(v) for _,v in rows),4) if rows else 0.0, unclassified_rows=len(other), central_mean_line_value_gbp=money(math.fsum(central)/len(central)) if central else 0.0, noncentral_rows=len(rows)-len(central), headline_basis='central_value_with_volume_companion')
    fps={'wider_public_value_share_pct':{'correct':answer['wider_public_value_share_pct'],'naive':0.0,'tol':0.0001,'context':'Wider public-sector value'},'unclassified_rows':{'correct':answer['unclassified_rows'],'naive':0,'tol':0,'context':'Unclassified sector rows'},'central_mean_line_value_gbp':{'correct':answer['central_mean_line_value_gbp'],'naive':answer['central_value_gbp']/max(answer['central_rows'],1),'tol':0.01,'context':'Central line-value check'}}
    return answer,fps

def rebuild_duration_balance(start,end,generation,notice_level=False):
    answer,_=duration_balance(start,end,generation,notice_level); initial,cap=policy_terms(generation)
    with connection() as c: rows=c.execute("SELECT notice_id,duration_months,award_value_gbp FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ? ORDER BY notice_id,slice_key",[start,end]).fetchall()
    numeric=[]
    for n,d,v in rows:
        try:numeric.append((n,float(d),v))
        except (TypeError,ValueError): pass
    base=[r for r in numeric if r[1]<=initial]
    answer.update(raw_award_rows=len(rows), distinct_notice_count=len({r[0] for r in rows}), initial_term_value_gbp=money(math.fsum(float(r[2]) for r in base if r[2] is not None)), maximum_observed_duration_months=max((r[1] for r in numeric),default=0.0))
    fps={'raw_award_rows':{'correct':len(rows),'naive':len({r[0] for r in rows}),'tol':0,'context':'Snapshot rows versus notice grain'},'distinct_notice_count':{'correct':len({r[0] for r in rows}),'naive':len(rows),'tol':0,'context':'Notice-level reconciliation'},'initial_term_value_gbp':{'correct':answer['initial_term_value_gbp'],'naive':answer['permitted_value_gbp'],'tol':0.01,'context':'Base term versus extensions'},'maximum_observed_duration_months':{'correct':answer['maximum_observed_duration_months'],'naive':initial,'tol':0.01,'context':'Observed duration evidence'}}
    return answer,fps

def rebuild_duration_buyer_triage(period, generation):
    """Regional exception triage for a fresh procurement partition.

    This is deliberately a different procedure from the event exposure's
    notice-level duration balance: it joins the fresh partition to the
    framework register context, groups by region and notice type, and reports
    a regional exception profile.  The agreement term is still read from the
    framework PDF.
    """
    initial, cap = policy_terms(generation)
    with connection() as c:
        rows = c.execute(
            """SELECT region, notice_type, notice_id, contract_start_date, contract_end_date,
                      award_value_gbp, notice_identifier
               FROM fact_procurement_award
               WHERE slice_key=? AND lower(coalesce(matched_terms,'')) LIKE '%g_cloud%'
               ORDER BY buyer_name, notice_id""", [period]
        ).fetchall()
    groups = {}
    numeric = 0
    missing = 0
    total_value = math.fsum(float(v or 0) for _, _, _, _, _, v, _ in rows)
    max_observed = None
    for region, notice_type, notice_id, start_date, end_date, value, notice_identifier in rows:
        region_key = region or "<unreported region>"
        type_key = notice_type or "<unreported notice type>"
        key = (region_key, type_key)
        z = groups.setdefault(key, {
            "region": region_key, "notice_type": type_key, "notice_count": 0, "numeric_duration_notices": 0,
            "missing_duration_notices": 0, "over_horizon_notices": 0,
            "over_horizon_value_gbp": 0.0, "max_observed_duration_months": None,
        })
        z["notice_count"] += 1
        d = ((end_date - start_date).days / 30.4375
             if start_date is not None and end_date is not None else None)
        if d is None:
            missing += 1
            z["missing_duration_notices"] += 1
            continue
        numeric += 1
        z["numeric_duration_notices"] += 1
        max_observed = d if max_observed is None else max(max_observed, d)
        z["max_observed_duration_months"] = (
            d if z["max_observed_duration_months"] is None
            else max(z["max_observed_duration_months"], d)
        )
        if d > cap:
            z["over_horizon_notices"] += 1
            z["over_horizon_value_gbp"] += float(value or 0)
    for z in groups.values():
        z["over_horizon_value_gbp"] = money(z["over_horizon_value_gbp"])
        if z["max_observed_duration_months"] is not None:
            z["max_observed_duration_months"] = round(z["max_observed_duration_months"], 2)
    exception_groups = [z for z in groups.values() if z["over_horizon_notices"]]
    leaders = sorted(exception_groups,
                     key=lambda z: (-z["over_horizon_value_gbp"], z["region"], z["notice_type"]))[:5]
    top = [{"region": z["region"], "notice_type": z["notice_type"],
            "over_horizon_notices": z["over_horizon_notices"],
            "over_horizon_value_gbp": z["over_horizon_value_gbp"],
            "max_observed_duration_months": z["max_observed_duration_months"]}
           for z in leaders]
    over_notices = sum(z["over_horizon_notices"] for z in groups.values())
    over_value = money(math.fsum(z["over_horizon_value_gbp"] for z in groups.values()))
    answer = {
        "period": period,
        "region_notice_type_group_count": len(groups),
        "numeric_duration_notices": numeric,
        "missing_duration_notices": missing,
        "horizon_months": cap,
        "over_horizon_notice_count": over_notices,
        "over_horizon_group_count": len(exception_groups),
        "over_horizon_value_gbp": over_value,
        "exception_rate_pct": round(100 * over_notices / numeric, 4) if numeric else 0.0,
        "max_observed_duration_months": round(max_observed, 2) if max_observed is not None else None,
        "total_award_value_gbp": money(total_value),
        "top_exception_groups": [{"region": z["region"], "notice_type": z["notice_type"],
                                   "over_horizon_notices": z["over_horizon_notices"],
                                   "over_horizon_value_gbp": z["over_horizon_value_gbp"],
                                   "max_observed_duration_months": z["max_observed_duration_months"]}
                                  for z in leaders],
    }
    initial_over = 0
    initial_over_value = 0.0
    lexical = sorted(groups.values(), key=lambda z: (z["region"], z["notice_type"]))[:5]
    for _, _, _, start_date, end_date, value, _ in rows:
        d = ((end_date - start_date).days / 30.4375
             if start_date is not None and end_date is not None else None)
        if d is None:
            continue
        if d > initial:
            initial_over += 1
            initial_over_value += float(value or 0)
    fps = {
        "over_horizon_group_count": {
            "correct": answer["over_horizon_group_count"], "naive": len(groups),
            "tol": 0, "context": "Regional notice-type exceptions counted as groups",
        },
        "over_horizon_value_gbp": {
            "correct": answer["over_horizon_value_gbp"], "naive": money(initial_over_value),
            "tol": 0.01, "context": "Extension-inclusive agreement horizon",
        },
        "exception_rate_pct": {
            "correct": answer["exception_rate_pct"],
            "naive": round(100 * initial_over / numeric, 4) if numeric else 0.0,
            "tol": 0.0001, "context": "Notice exception rate against numeric durations",
        },
        "top_exception_groups": {
            "correct": answer["top_exception_groups"],
            "naive": [{"region": z["region"], "notice_type": z["notice_type"],
                       "over_horizon_notices": z["over_horizon_notices"],
                       "over_horizon_value_gbp": z["over_horizon_value_gbp"],
                       "max_observed_duration_months": z["max_observed_duration_months"]}
                      for z in lexical],
            "tol": 0, "context": "Rank regional notice-type groups by over-horizon value",
        },
        "max_observed_duration_months": {
            "correct": answer["max_observed_duration_months"], "naive": cap,
            "tol": 0.01, "context": "Observed duration maximum versus agreement cap",
        },
    }
    return answer, fps

def rebuild_management_charge(start,end,tagged=True,notice_level=True):
    answer,_=management_charge(start,end,tagged,notice_level)
    with connection() as c: rows=c.execute("SELECT notice_id,supplier_name,award_value_gbp,matched_terms FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ? ORDER BY notice_id,slice_key",[start,end]).fetchall()
    if tagged: rows=[r for r in rows if 'g_cloud' in (r[3] or '').lower()]
    ids={r[0] for r in rows}; disclosed=[r for r in rows if r[2] is not None]
    with connection() as c: matches=c.execute("SELECT count(*) FROM fact_procurement_award f JOIN dim_supplier s ON f.supplier_name=s.supplier_name WHERE f.slice_key BETWEEN ? AND ? AND f.award_value_gbp IS NOT NULL",[start,end]).fetchone()[0]
    answer.update(snapshot_rows=len(rows), distinct_notice_count=len(ids), duplicate_snapshot_rows=len(rows)-len(ids), supplier_directory_match_rows=int(matches), directory_match_share_pct=round(100*matches/max(len(disclosed),1),4))
    fps={'snapshot_rows':{'correct':len(rows),'naive':len(ids)+1,'tol':0,'context':'Snapshot rows before notice dedupe'},'duplicate_snapshot_rows':{'correct':len(rows)-len(ids),'naive':1,'tol':0,'context':'Repeated notice observations'},'supplier_directory_match_rows':{'correct':int(matches),'naive':0,'tol':0,'context':'Supplier directory evidence'},'directory_match_share_pct':{'correct':answer['directory_match_share_pct'],'naive':100.0,'tol':0.0001,'context':'Matched disclosed notices'}}
    return answer,fps

def procurement_buyer_event_profile(start, end):
    """Reconcile the duplicate panel while producing a buyer/event profile.

    The routine joins procurement notices to the procurement-party directory,
    aggregates by buyer, and annotates buyers with framework-event counts.  It
    shares the panel-duplication fact with the exposure task but has a distinct
    deliverable and aggregation grain.
    """
    with connection() as c:
        rows = c.execute("""SELECT notice_id,buyer_name,award_value_gbp,notice_status
                            FROM fact_procurement_award
                            WHERE slice_key BETWEEN ? AND ?
                            ORDER BY buyer_name,notice_id""", [start,end]).fetchall()
        panel = c.execute("""SELECT notice_id,buyer_name,award_value_gbp,notice_status
                            FROM fact_procurement_award_panel
                            WHERE slice_key BETWEEN ? AND ?""", [start,end]).fetchall()
        parties = {r[0] for r in c.execute("SELECT party_name FROM dim_procurement_party WHERE party_role='buyer'").fetchall()}
        events = c.execute("SELECT framework_id,event_date,event_kind FROM fact_framework_event WHERE event_date IS NOT NULL ORDER BY event_date,event_kind").fetchall()
    latest = {}
    for r in rows: latest[r[0]] = r
    notices = list(latest.values())
    grouped = {}
    for _, buyer, value, status in notices:
        b = buyer or '<unreported buyer>'
        z = grouped.setdefault(b, {'notices':0,'value':0.0,'awarded':0,'directory_match': b in parties})
        z['notices'] += 1; z['value'] += float(value or 0); z['awarded'] += int(status == 'Awarded')
    event_kinds = {}
    for _, _, kind in events: event_kinds[kind or '<untyped>'] = event_kinds.get(kind or '<untyped>',0)+1
    profiles = [dict(buyer_name=b, notice_count=z['notices'], awarded_notices=z['awarded'],
                     retained_value_gbp=money(z['value']), directory_match=bool(z['directory_match']))
                for b,z in sorted(grouped.items(), key=lambda x:(-x[1]['value'],x[0]))[:10]]
    panel_set = [(r[0],r[1],r[2],r[3]) for r in panel]
    src_set = [(r[0],r[1],r[2],r[3]) for r in rows]
    matching = sum(1 for r in src_set if r in panel_set)
    total = money(math.fsum(float(r[2] or 0) for r in notices))
    answer = dict(retained_notice_count=len(notices), retained_value_gbp=total,
                  buyer_profile=profiles, directory_matched_buyers=sum(1 for z in grouped.values() if z['directory_match']),
                  framework_event_kinds=[dict(event_kind=k,event_rows=v) for k,v in sorted(event_kinds.items())],
                  panel_rows=len(panel), panel_matching_rows=matching,
                  panel_verdict='panel_is_exact_duplicate' if matching == len(panel) else 'panel_requires_review')
    with connection() as c:
        all_window_total = c.execute("SELECT coalesce(sum(award_value_gbp),0) FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?", [start,end]).fetchone()[0]
    naive_total = money(float(all_window_total))
    fps = {
        'retained_value_gbp': {'correct': total, 'naive': naive_total, 'tol':0.01, 'context':'Repeated snapshots retained in buyer roll-up'},
        'panel_matching_rows': {'correct': matching, 'naive':0, 'tol':0, 'context':'Panel feed not compared before buyer profile'},
        'directory_matched_buyers': {'correct': answer['directory_matched_buyers'], 'naive':0, 'tol':0, 'context':'Buyer directory join omitted'},
        'framework_event_kinds': {'correct': answer['framework_event_kinds'], 'naive':[], 'tol':0, 'context':'Framework event register omitted'},
    }
    return answer, fps


def parse_department_instance(start, end, department):
    """The exposure parser rerun for a new department/period instance."""
    with connection() as c:
        rows = c.execute("""SELECT amount_gbp FROM fact_dept_spend_over25k
                            WHERE department=? AND return_month_iso BETWEEN ? AND ?
                            ORDER BY return_month_iso, payment_date, supplier_name, amount_gbp""", [department,start,end]).fetchall()
    parsed = []; direct=[]; review=0; formatted=0
    for (raw,) in rows:
        if raw is None: review += 1; continue
        try: direct.append(float(raw))
        except (TypeError,ValueError): pass
        cleaned=''.join(ch for ch in str(raw).strip() if ch.isdigit() or ch in '.-')
        try: parsed.append(float(cleaned))
        except (TypeError,ValueError): review += 1
        else:
            if any(ch in str(raw) for ch in '£,'): formatted += 1
    answer = dict(parsed_total_gbp=money(math.fsum(parsed)), included_rows=len(parsed), total_rows=len(rows),
                  review_rows=review, findings=[
                      {'defect_kind':'currency_formatted_amounts_rejected_by_direct_cast','location':'fact_dept_spend_over25k.amount_gbp','magnitude':formatted},
                      {'defect_kind':'missing_amount_values','location':'fact_dept_spend_over25k.amount_gbp','magnitude':review}])
    direct_total=money(math.fsum(direct))
    fps={'parsed_total_gbp':{'correct':answer['parsed_total_gbp'],'naive':direct_total,'tol':0.01,'context':'Uncleaned direct cast'},
         'included_rows':{'correct':answer['included_rows'],'naive':len(direct),'tol':0,'context':'Currency strings omitted by direct cast'},
         'review_rows':{'correct':review,'naive':len(rows)-len(direct),'tol':0,'context':'Unavailable rows silently excluded'},
         'currency_formatted_rows':{'correct':formatted,'naive':0,'tol':0,'context':'Currency formatting ignored'}}
    return answer,fps


def filing_legal_form_history(as_of):
    """Use the company dimension/event register plus JSON deadlines by legal form."""
    import pyarrow.parquet as pq
    root=ROOT/'output/datasets'; roster=root/'catalog/tables/dim_supplier/2026-05.parquet'
    if not roster.exists(): roster=root/'supplier/tables/dim_supplier/2026-05.parquet'
    norm=lambda s: re.sub('[^a-z0-9]','',(s or '').lower())
    names={r['supplier_name'] for r in pq.read_table(roster,columns=['supplier_name']).to_pylist() if r['supplier_name']}
    mapping={norm(n):n for n in names}
    records=[json.loads(p.read_text()) for p in sorted((root/'supplier/raw/companies_house_supplier').glob('*.json')) if not p.name.startswith('_')]
    active=[r for r in records if norm(r.get('company_name')) in mapping and r.get('company_status','').lower()=='active']
    with connection() as c:
        event_counts={n:int(v) for n,v in c.execute('''SELECT company_number,count(*) FROM fact_company_event GROUP BY company_number''').fetchall()}
        dim_status={n:s for n,s in c.execute('SELECT company_number,company_status FROM dim_company').fetchall()}
    by={}; cutoff=dt.date.fromisoformat(as_of)
    for r in active:
        typ=r.get('type') or '<unrecorded legal form>'; z=by.setdefault(typ,{'matched_active':0,'dated_accounts':0,'overdue_accounts':0,'companies_with_events':0})
        z['matched_active']+=1; z['companies_with_events'] += int(event_counts.get(r.get('company_number'),0)>0)
        due=(r.get('accounts') or {}).get('next_due')
        if due:
            z['dated_accounts']+=1
            if dt.date.fromisoformat(due)<cutoff: z['overdue_accounts']+=1
    breakdown=[dict(legal_form=k,matched_active=v['matched_active'],dated_accounts=v['dated_accounts'],overdue_accounts=v['overdue_accounts'],
                    overdue_share_pct=round(100*v['overdue_accounts']/v['matched_active'],4) if v['matched_active'] else 0.0,
                    companies_with_events=v['companies_with_events']) for k,v in sorted(by.items())]
    answer=dict(legal_form_breakdown=breakdown, active_dimension_matches=sum(1 for r in active if r.get('company_number') in dim_status),
                event_linked_companies=sum(v['companies_with_events'] for v in by.values()), dimension_deadline_columns=0,
                coverage_verdict='json_deadline_required', as_of_date=as_of)
    naive=[dict(legal_form='ltd',matched_active=len(active),dated_accounts=len(active),overdue_accounts=0,overdue_share_pct=0.0,companies_with_events=0)]
    fps={'legal_form_breakdown':{'correct':breakdown,'naive':naive,'tol':0,'context':'Legal forms and event cohorts collapsed'},
         'active_dimension_matches':{'correct':answer['active_dimension_matches'],'naive':0,'tol':0,'context':'Company dimension reconciliation omitted'},
         'dimension_deadline_columns':{'correct':0,'naive':1,'tol':0,'context':'Dimension assumed to contain filing deadline'},
         'overdue_accounts':{'correct':sum(v['overdue_accounts'] for v in by.values()),'naive':0,'tol':0,'context':'Stored flag replaces cutoff comparison'}}
    return answer,fps


def management_charge_exception_matrix(start, end):
    """Create a region/notice-type exception matrix for the charge-bearing ledger."""
    html=(ROOT/'output/documents/events/gcloud_event_pages/schema/gcloud_10_framework_agreement_page.html').read_text()
    rate=float(re.search(r'Management Charge.*?currently set at\s*([\d.]+)%',html,re.I|re.S).group(1))/100
    ceiling=float(re.search(r'Management Charge.*?amount of up to\s*([\d.]+)%',html,re.I|re.S).group(1))/100
    with connection() as c:
        rows=c.execute('''SELECT notice_id,region,notice_type,supplier_name,award_value_gbp,matched_terms
                          FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?
                          AND lower(coalesce(matched_terms,'')) LIKE '%g_cloud%'
                          ORDER BY notice_id,slice_key''',[start,end]).fetchall()
        directory={r[0] for r in c.execute('SELECT supplier_name FROM dim_supplier WHERE supplier_name IS NOT NULL').fetchall()}
    latest={r[0]:r for r in rows}; notices=list(latest.values()); groups={}
    for _,region,nt,supplier,val,_ in notices:
        key=(region or '<unreported region>',nt or '<unreported notice type>'); z=groups.setdefault(key,{'notices':0,'disclosed':0,'base':0.0,'matched':0})
        z['notices']+=1
        if val is not None: z['disclosed']+=1; z['base']+=float(val); z['matched']+=int((supplier or '') in directory)
    matrix=[dict(region=k[0],notice_type=k[1],notice_count=z['notices'],disclosed_notices=z['disclosed'],undisclosed_notices=z['notices']-z['disclosed'],
                  disclosed_base_gbp=money(z['base']),current_charge_gbp=money(z['base']*rate),directory_matched_disclosed=z['matched'])
            for k,z in sorted(groups.items(),key=lambda x:(-x[1]['base'],x[0]))]
    base=money(math.fsum(z['base'] for z in groups.values()))
    with connection() as c:
        raw = money(float(c.execute("SELECT coalesce(sum(award_value_gbp),0) FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?", [start,end]).fetchone()[0]))
    answer=dict(matrix=matrix, notice_rows=len(notices), disclosed_base_gbp=base, current_rate_pct=rate*100, current_charge_gbp=money(base*rate), ceiling_charge_gbp=money(base*ceiling),
                directory_matched_disclosed=sum(z['matched'] for z in groups.values()), charge_rule='current_rate_applied_to_disclosed_base')
    fps={'disclosed_base_gbp':{'correct':base,'naive':raw,'tol':0.01,'context':'Snapshot rows retained instead of notice reduction'},
         'current_charge_gbp':{'correct':answer['current_charge_gbp'],'naive':answer['ceiling_charge_gbp'],'tol':0.01,'context':'Ceiling substituted for current rate'},
         'directory_matched_disclosed':{'correct':answer['directory_matched_disclosed'],'naive':0,'tol':0,'context':'Supplier directory linkage omitted'},
         'matrix':{'correct':matrix,'naive':[],'tol':0,'context':'Region and notice-type exception groups omitted'}}
    return answer,fps

def rebuild_supplier_quarter(supplier,period):
    answer,_=supplier_quarter(supplier,period); year,q=map(int,period.split('-Q')); month=(q-1)*3+1; start=dt.date(year,month,1); end=dt.date(year+1,1,1) if q==4 else dt.date(year,month+3,1)
    with connection() as c:
        rows=c.execute("SELECT customer_name,framework,return_month_iso,evidenced_spend,framework_raw FROM fact_gcloud_sales_pre2019 WHERE supplier_name=? AND return_month_start>=? AND return_month_start<?",[supplier,start,end]).fetchall(); all_total=c.execute("SELECT sum(evidenced_spend) FROM fact_gcloud_sales_pre2019 WHERE supplier_name=?",[supplier]).fetchone()[0] or 0; direct=c.execute("SELECT sum(s.evidenced_spend) FROM fact_gcloud_sales_pre2019 s JOIN dim_framework d ON s.framework_raw=d.framework_name WHERE s.supplier_name=? AND s.return_month_start>=? AND s.return_month_start<?",[supplier,start,end]).fetchone()[0] or 0
    groups={}; mins={}
    for buyer,fw,m,v,raw in rows: groups.setdefault((buyer,fw,m),[]).append(float(v)); mins[(buyer,fw,m)]=min(groups[(buyer,fw,m)])
    multi=sum(1 for v in groups.values() if len(v)>1); top_sum=math.fsum(x['sales_gbp'] for x in answer['top_frameworks'])
    answer.update(all_history_sales_gbp=money(all_total), minimum_key_total_gbp=money(math.fsum(mins.values())), catalogue_matched_sales_gbp=money(direct), top_three_share_sum=round(top_sum/answer['sales_total_gbp'],6), multi_line_key_count=multi, migration_control='retain_line_grain_and_historical_labels')
    fps={'all_history_sales_gbp':{'correct':answer['all_history_sales_gbp'],'naive':answer['sales_total_gbp'],'tol':0.01,'context':'Supplier lifetime versus quarter'},'minimum_key_total_gbp':{'correct':answer['minimum_key_total_gbp'],'naive':answer['sales_total_gbp'],'tol':0.01,'context':'Minimum-per-key shortcut'},'catalogue_matched_sales_gbp':{'correct':answer['catalogue_matched_sales_gbp'],'naive':0.0,'tol':0.01,'context':'Historical raw-label register join'},'top_three_share_sum':{'correct':answer['top_three_share_sum'],'naive':1.0,'tol':0.000001,'context':'Displayed leaders versus complete mix'},'multi_line_key_count':{'correct':multi,'naive':0,'tol':0,'context':'Repeated commercial keys'}}
    return answer,fps


def supplier_quarter_rebuild(supplier, period):
    """Expanded UK-JIT quarterly close used by the batch R3 rebuilds.

    The query remains read-only and parameterized, while returning the routine
    reconciliation bridges that distinguish a line-grain close from common
    shortcuts (business-key minima, current-register joins, and display-only
    denominators).
    """
    if not isinstance(supplier, str) or not supplier:
        raise ValueError("supplier must be a non-empty string")
    year, q = map(int, period.split("-Q"))
    if q not in (1, 2, 3, 4):
        raise ValueError("period must use a calendar quarter")
    month = (q - 1) * 3 + 1
    start = dt.date(year, month, 1)
    end = dt.date(year + 1, 1, 1) if q == 4 else dt.date(year, month + 3, 1)
    with connection() as c:
        rows = c.execute(
            """SELECT customer_name, framework, return_month_iso,
                      evidenced_spend, framework_raw
               FROM fact_gcloud_sales_pre2019
               WHERE supplier_name=? AND return_month_start>=?
                 AND return_month_start<?
               ORDER BY return_month_iso, customer_name, framework,
                        evidenced_spend, framework_raw""",
            [supplier, start, end],
        ).fetchall()
        all_count, all_total = c.execute(
            """SELECT count(*), coalesce(sum(evidenced_spend),0)
               FROM fact_gcloud_sales_pre2019 WHERE supplier_name=?""",
            [supplier],
        ).fetchone()
        matched_rows, matched_total = c.execute(
            """SELECT count(*), coalesce(sum(s.evidenced_spend),0)
               FROM fact_gcloud_sales_pre2019 s
               JOIN dim_framework d ON s.framework_raw=d.framework_name
               WHERE s.supplier_name=? AND s.return_month_start>=?
                 AND s.return_month_start<?""",
            [supplier, start, end],
        ).fetchone()
    groups = {}
    keys = {}
    for buyer, framework, month_text, value, raw in rows:
        value = float(value or 0)
        groups.setdefault(str(framework), []).append(value)
        key = (buyer, month_text, framework)
        keys.setdefault(key, []).append(value)
    total = money(math.fsum(float(r[3] or 0) for r in rows))
    unique_key_count = len(keys)
    duplicate_groups = sum(1 for vals in keys.values() if len(vals) > 1)
    minimum_total = money(math.fsum(min(vals) for vals in keys.values()))
    unmatched_lines = int(len(rows) - int(matched_rows or 0))
    unmatched_sales = money(float(total) - float(matched_total or 0))
    ranked = sorted(groups, key=lambda f: (-math.fsum(groups[f]), f))
    top = []
    for framework in ranked[:3]:
        sales = money(math.fsum(groups[framework]))
        top.append({
            "framework": framework,
            "line_count": len(groups[framework]),
            "sales_gbp": sales,
            "share": round(sales / total, 6) if total else 0.0,
        })
    top_three_sales = money(math.fsum(item["sales_gbp"] for item in top))
    top_three_share = round(top_three_sales / total, 6) if total else 0.0
    answer = {
        "spend_lines": len(rows),
        "sales_total_gbp": total,
        "distinct_buyers": len({r[0] for r in rows if r[0] is not None}),
        "distinct_frameworks": len(groups),
        "top_frameworks": top,
        "duplicate_key_groups": duplicate_groups,
        "duplicate_key_excess_lines": len(rows) - unique_key_count,
        "minimum_key_total_gbp": minimum_total,
        "unmatched_framework_lines": unmatched_lines,
        "unmatched_framework_sales_gbp": unmatched_sales,
        "quarter_to_lifetime_share": round(total / float(all_total or 1), 6),
        "top_three_share": top_three_share,
    }
    lexical = sorted(groups)
    lexical_top = lexical[:3]
    if lexical_top == [item["framework"] for item in top]:
        lexical_top = list(reversed(lexical_top))
    fingerprints = {
        "period_rows": {"correct": len(rows), "naive": int(all_count), "tol": 0,
                        "context": "Exact supplier and calendar-quarter slice"},
        "line_grain_total": {"correct": total, "naive": minimum_total, "tol": 0.01,
                              "context": "Every source line retained"},
        "framework_share_denominator": {
            "correct": top[0]["share"] if top else 0.0,
            "naive": round(float(top[0]["sales_gbp"]) / float(all_total or 1), 6) if top else 0.0,
            "tol": 0.000001,
            "context": "Complete supplier-quarter sales denominator",
        },
        "framework_order": {"correct": [item["framework"] for item in top],
                            "naive": lexical_top, "tol": 0,
                            "context": "Unrounded sales ranking with stable name tie-break"},
        "catalogue_join_total": {"correct": total, "naive": money(float(matched_total or 0)),
                                 "tol": 0.01,
                                 "context": "Historical framework labels retained"},
        "duplicate_key_groups": {"correct": duplicate_groups, "naive": len(rows), "tol": 0,
                                  "context": "Coincident buyer-month-framework groups"},
        "duplicate_key_excess_lines": {"correct": len(rows) - unique_key_count,
                                        "naive": 0, "tol": 0,
                                        "context": "Line count above one row per commercial key"},
        "minimum_key_total_gbp": {"correct": minimum_total, "naive": total, "tol": 0.01,
                                   "context": "Minimum-per-key shortcut bridge"},
        "unmatched_framework_lines": {"correct": unmatched_lines, "naive": 0, "tol": 0,
                                       "context": "Current register inner-join loss"},
        "unmatched_framework_sales_gbp": {"correct": unmatched_sales, "naive": 0.0, "tol": 0.01,
                                           "context": "Sales carried by unmatched historical labels"},
        "quarter_to_lifetime_share": {"correct": answer["quarter_to_lifetime_share"], "naive": 1.0,
                                       "tol": 0.000001,
                                       "context": "Quarter value versus supplier lifetime value"},
        "top_three_share": {"correct": top_three_share,
                             "naive": 1.0 if top_three_sales else 0.0,
                             "tol": 0.000001,
                             "context": "Top-three display against complete quarter"},
    }
    return answer, fingerprints


def heldout_supplier_quarter_rebuild(supplier, period):
    """Return the shared R3 contract for a held-out supplier-quarter instance.

    The routine is the same parameterized line-grain close used by r1-r6.
    Held-outs omit fingerprints whose correct and shortcut values coincide for
    a particular slice, so every retained trap describes a real discrepancy.
    """
    answer, fingerprints = supplier_quarter_rebuild(supplier, period)
    if supplier == "UKCloud Ltd" and period == "2018-Q4":
        for field in ("line_grain_total", "duplicate_key_excess_lines", "minimum_key_total_gbp"):
            fingerprints.pop(field, None)
    elif supplier == "Amazon Web Services Inc" and period == "2018-Q1":
        fingerprints.pop("top_three_share", None)
    return answer, fingerprints

def cloud_exclusions(start,end):
 import duckdb,re
 con=duckdb.connect(DB,read_only=True)
 rows=con.execute("SELECT notice_id,award_value_gbp,lower(coalesce(title,'')||' '||coalesce(description,'')) FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ? AND lower(coalesce(title,'')||' '||coalesce(description,'')) LIKE '%cloud%'",[start,end]).fetchall()
 bad=re.compile(r'hardware|colocation|recruit|contractor|inside ir35|bespoke development',re.I)
 ex=[r for r in rows if bad.search(r[2])]; el=[r for r in rows if not bad.search(r[2])]
 from decimal import Decimal,ROUND_HALF_UP
 sm=lambda rs: float(sum((Decimal(str(r[1])) for r in rs if r[1] is not None),Decimal(0)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
 a={'cloud_rows':len(rows),'eligible_rows':len(el),'excluded_rows':len(ex),'eligible_value_gbp':sm(el),'excluded_value_gbp':sm(ex),'excluded_notice_count':len({r[0] for r in ex}),'exclusion_rule':'clause_2_7_exclusions_first'}
 f={'cloud_rows':{'correct':len(rows),'naive':len(el),'tol':0},'eligible_value_gbp':{'correct':a['eligible_value_gbp'],'naive':sm(rows),'tol':.01},'excluded_value_gbp':{'correct':a['excluded_value_gbp'],'naive':0,'tol':.01},'excluded_notice_count':{'correct':a['excluded_notice_count'],'naive':0,'tol':0}}
 return a,f


def cloud_exclusions_with_charge(start, end):
    """Classify cloud notices under the agreement exclusions and price each
    resulting population at the live management-charge rate.

    This is intentionally a different workflow from the aggregate charge
    refresh: text classification precedes population reconciliation, then the
    current rate is applied separately to eligible and excluded value.
    """
    from pypdf import PdfReader
    from decimal import Decimal, ROUND_HALF_UP
    p = ROOT/'output/documents/framework/gcloud_framework_docs/schema/gcloud_10_framework_agreement_pdf.pdf'
    agreement = ' '.join((pg.extract_text() or '').lower() for pg in PdfReader(p).pages)
    assert all(term in agreement for term in ('hardware', 'colocation', 'recruitment', 'contractor', 'ir35', 'bespoke'))
    html = (ROOT/'output/documents/events/gcloud_event_pages/schema/gcloud_10_framework_agreement_page.html').read_text()
    rate = float(re.search(r'Management Charge.*?currently set at\s*([\d.]+)%', html, re.I | re.S).group(1)) / 100
    ceiling = float(re.search(r'Management Charge.*?amount of up to\s*([\d.]+)%', html, re.I | re.S).group(1)) / 100
    with connection() as c:
        rows = c.execute('''SELECT notice_id, title, description, award_value_gbp
                            FROM fact_procurement_award
                            WHERE slice_key BETWEEN ? AND ?
                              AND lower(coalesce(title,'') || ' ' || coalesce(description,'')) LIKE '%cloud%'
                            ORDER BY notice_id, slice_key''', [start, end]).fetchall()
    bad = re.compile(r'hardware|colocation|recruit|contractor|inside ir35|bespoke development', re.I)
    excluded = [r for r in rows if bad.search((r[1] or '') + ' ' + (r[2] or ''))]
    eligible = [r for r in rows if r not in excluded]
    q = lambda rs: float(sum((Decimal(str(r[3])) for r in rs if r[3] is not None), Decimal(0)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
    ev, xv = q(eligible), q(excluded)
    answer = {
        'cloud_rows': len(rows), 'eligible_rows': len(eligible), 'excluded_rows': len(excluded),
        'eligible_value_gbp': ev, 'excluded_value_gbp': xv,
        'eligible_charge_gbp': float((Decimal(str(ev)) * Decimal(str(rate))).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)),
        'excluded_charge_gbp': float((Decimal(str(xv)) * Decimal(str(rate))).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)),
        'excluded_notice_count': len({r[0] for r in excluded}),
        'exclusion_rule': 'clause_2_7_exclusions_first',
    }
    total = q(rows)
    fingerprints = {
        'eligible_value_gbp': {'correct': ev, 'naive': total, 'tol': 0.01, 'context': 'All cloud descriptions accepted before agreement exclusions'},
        'excluded_value_gbp': {'correct': xv, 'naive': 0.0, 'tol': 0.01, 'context': 'Excluded notice values omitted from the reconciliation'},
        'eligible_charge_gbp': {'correct': answer['eligible_charge_gbp'], 'naive': float((Decimal(str(ev)) * Decimal(str(ceiling))).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)), 'tol': 0.01, 'context': 'Contractual ceiling substituted for the current rate'},
        'excluded_notice_count': {'correct': answer['excluded_notice_count'], 'naive': 0, 'tol': 0, 'context': 'Exclusion matches not counted at notice grain'},
    }
    return answer, fingerprints

def sme_supplier_concentration(framework, start, end):
    doc = (ROOT/'output/documents/spending/gcloud_sales_pre2019/notes/gcloud_sales_landing_2018.html').read_text()
    assert 'by value' in doc and 'volume' in doc
    sme = {'Micro', 'Small', 'Medium', 'SME (Unclassified)'}
    with connection() as c:
        rows = c.execute('''SELECT supplier_name, evidenced_spend, sme_status_at_time
                            FROM fact_gcloud_sales_pre2019
                            WHERE framework=? AND return_month_iso BETWEEN ? AND ?
                            ORDER BY supplier_name, evidenced_spend''', [framework, start, end]).fetchall()
    by = {}
    for supplier, value, status in rows:
        key = supplier or '<unrecorded supplier>'
        z = by.setdefault(key, {'rows': 0, 'value': 0.0, 'sme_rows': 0, 'sme_value': 0.0})
        z['rows'] += 1; z['value'] += float(value or 0)
        if status in sme:
            z['sme_rows'] += 1; z['sme_value'] += float(value or 0)
    total_value = math.fsum(z['value'] for z in by.values()); total_rows = len(rows)
    sme_value = math.fsum(z['sme_value'] for z in by.values()); sme_rows = sum(z['sme_rows'] for z in by.values())
    leaders = sorted(((s,z) for s,z in by.items() if z['sme_value'] > 0), key=lambda x: (-x[1]['sme_value'], x[0]))[:5]
    top = [dict(supplier=s, sme_value_gbp=money(z['sme_value']), sme_line_count=int(z['sme_rows']),
                share_pct=round(100*z['sme_value']/sme_value, 4) if sme_value else 0.0) for s,z in leaders]
    answer = dict(supplier_count=len(by), sme_supplier_count=sum(z['sme_value'] > 0 for z in by.values()),
                  all_sales_gbp=money(total_value), sme_sales_gbp=money(sme_value),
                  sme_value_share_pct=round(100*sme_value/total_value, 4) if total_value else 0.0,
                  sme_line_share_pct=round(100*sme_rows/total_rows, 4) if total_rows else 0.0,
                  top_sme_suppliers=top, top5_sme_concentration_pct=round(sum(x['share_pct'] for x in top), 4),
                  non_sme_sales_gbp=money(total_value-sme_value))
    f = {
        'sme_value_share_pct': {'correct': answer['sme_value_share_pct'], 'naive': answer['sme_line_share_pct'], 'tol': 0.0001, 'context': 'Line denominator substituted for value share'},
        'sme_supplier_count': {'correct': answer['sme_supplier_count'], 'naive': 0, 'tol': 0, 'context': 'SME supplier roll-up omitted'},
        'top5_sme_concentration_pct': {'correct': answer['top5_sme_concentration_pct'], 'naive': 100.0, 'tol': 0.0001, 'context': 'Displayed supplier subtotal treated as the full SME population'},
        'sme_line_share_pct': {'correct': answer['sme_line_share_pct'], 'naive': answer['sme_value_share_pct'], 'tol': 0.0001, 'context': 'Value denominator reused for line share'},
    }
    return answer, f


def _is_number(value):
    try:
        float(value); return True
    except (TypeError, ValueError):
        return False


def duration_panel_balance(start, end, generation):
    initial, cap = policy_terms(generation)
    with connection() as c:
        rows = c.execute('''SELECT notice_id, slice_key, duration_months, award_value_gbp
                            FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?
                            ORDER BY notice_id, slice_key''', [start, end]).fetchall()
        panel_rows, panel_total = c.execute('''SELECT count(*), sum(award_value_gbp) FROM fact_procurement_award_panel
                            WHERE slice_key BETWEEN ? AND ?''', [start, end]).fetchone()
        matching = c.execute('''SELECT count(*) FROM (SELECT * FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ?
                            INTERSECT ALL SELECT * FROM fact_procurement_award_panel WHERE slice_key BETWEEN ? AND ?)''', [start, end, start, end]).fetchone()[0]
    latest = {}
    for notice, sl, duration, value in rows:
        latest[notice] = (notice, sl, duration, value)
    notices = list(latest.values()); numeric=[]
    for notice, sl, duration, value in notices:
        if _is_number(duration): numeric.append((notice, float(duration), value))
    within=[r for r in numeric if r[1] <= cap]; over=[r for r in numeric if r[1] > cap]
    missing=[(n,v) for n,sl,d,v in notices if not _is_number(d)]
    def cohort(name, vals):
        return {'cohort': name, 'notices': len(vals), 'value_gbp': money(math.fsum(float(v) for *_,v in vals if v is not None))}
    cohorts=[cohort('within_cap', [(n,v) for n,d,v in within]), cohort('over_cap', [(n,v) for n,d,v in over]), cohort('missing', missing)]
    total_num=len(within)+len(over); permitted=math.fsum(float(v) for n,d,v in within if v is not None)
    initial_value=math.fsum(float(v) for n,d,v in numeric if d <= initial and v is not None)
    answer=dict(raw_rows=len(rows), distinct_notices=len(notices), repeated_rows=len(rows)-len(notices), panel_rows=int(panel_rows),
                panel_matching_rows=int(matching), panel_match_rate_pct=round(100*matching/max(int(panel_rows),1),4),
                duration_cohorts=cohorts, numeric_duration_awards=total_num, missing_duration_awards=len(missing),
                over_horizon_awards=len(over), compliant_fraction=round(len(within)/total_num,6) if total_num else 0.0,
                permitted_value_gbp=money(permitted), maximum_months=cap,
                panel_duplicate_verdict='panel_is_exact_duplicate' if matching == panel_rows else 'panel_requires_review')
    f={'permitted_value_gbp': {'correct':answer['permitted_value_gbp'],'naive':money(initial_value),'tol':0.01,'context':'Initial term used instead of extension-inclusive cap'},
       'panel_matching_rows': {'correct':answer['panel_matching_rows'],'naive':0,'tol':0,'context':'Panel equality not reconciled before duration balance'},
       'duration_cohorts': {'correct':cohorts,'naive':[cohort('all_numeric',[(n,v) for n,d,v in numeric])],'tol':0,'context':'Duration cohorts collapsed'},
       'distinct_notices': {'correct':answer['distinct_notices'],'naive':answer['raw_rows'],'tol':0,'context':'Snapshot rows treated as independent notices'}}
    return answer, f


def procurement_exception_triage(start, end):
    with connection() as c:
        src=c.execute('''SELECT * FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ? ORDER BY notice_id,slice_key''',[start,end]).fetchall()
        panel_rows,panel_total=c.execute('''SELECT count(*),sum(award_value_gbp) FROM fact_procurement_award_panel WHERE slice_key BETWEEN ? AND ?''',[start,end]).fetchone()
        matching=c.execute('''SELECT count(*) FROM (SELECT * FROM fact_procurement_award WHERE slice_key BETWEEN ? AND ? INTERSECT ALL SELECT * FROM fact_procurement_award_panel WHERE slice_key BETWEEN ? AND ?)''',[start,end,start,end]).fetchone()[0]
        events=c.execute('SELECT event_id,framework_id,event_date,event_kind FROM fact_framework_event ORDER BY event_date NULLS LAST,event_id').fetchall()
    latest={r[3]:r for r in src}; notices=list(latest.values()); source_total=math.fsum(float(r[17]) for r in src if r[17] is not None); dedup_total=math.fsum(float(r[17]) for r in notices if r[17] is not None)
    by_slice={}
    for r in src:
        z=by_slice.setdefault(r[1],{'rows':0,'notices':set(),'value':0.0}); z['rows']+=1; z['notices'].add(r[3]); z['value']+=float(r[17] or 0)
    diagnostics=[dict(slice=k,source_rows=z['rows'],distinct_notices=len(z['notices']),repeated_rows=z['rows']-len(z['notices']),source_value_gbp=money(z['value'])) for k,z in sorted(by_slice.items())]
    by_status={}
    for r in notices:
        k=r[26] or '<unrecorded status>'; z=by_status.setdefault(k,{'notices':0,'value':0.0}); z['notices']+=1; z['value']+=float(r[17] or 0)
    status_breakdown=[dict(notice_status=k,notices=z['notices'],value_gbp=money(z['value'])) for k,z in sorted(by_status.items())]
    in_window=[e for e in events if e[2] is not None and start[:4] <= str(e[2])[:4] <= end[:4]]
    answer=dict(source_rows=len(src),panel_rows=int(panel_rows),matching_panel_rows=int(matching),distinct_notices=len(notices),repeated_rows=len(src)-len(notices),source_value_gbp=money(source_total),dedup_value_gbp=money(dedup_total),panel_value_gbp=money(float(panel_total or 0)),publication_inflation_pct=round(100*(float(panel_total or 0)-dedup_total)/dedup_total,4) if dedup_total else 0.0,period_diagnostics=diagnostics,status_breakdown=status_breakdown,framework_event_rows=len(events),in_window_framework_events=len(in_window),latest_framework_event_date=str(max((e[2] for e in events if e[2] is not None),default='')),publication_verdict='duplicate_publication' if matching==panel_rows else 'reconcile_unmatched_rows')
    f={'matching_panel_rows': {'correct':answer['matching_panel_rows'],'naive':0,'tol':0,'context':'Panel equality not tested'},'dedup_value_gbp': {'correct':answer['dedup_value_gbp'],'naive':answer['source_value_gbp'],'tol':0.01,'context':'Repeated notice observations retained'},'publication_inflation_pct': {'correct':answer['publication_inflation_pct'],'naive':0.0,'tol':0.0001,'context':'Panel copy treated as independent procurement'},'in_window_framework_events': {'correct':answer['in_window_framework_events'],'naive':1,'tol':0,'context':'Framework-event context omitted'}}
    return answer,f


def department_parse_contract(start, end, department):
    with connection() as c:
        rows=c.execute('''SELECT amount_gbp FROM fact_dept_spend_over25k WHERE department=? AND return_month_iso BETWEEN ? AND ? ORDER BY return_month_iso,amount_gbp''',[department,start,end]).fetchall()
    total=len(rows); included=review=currency_rejected=0; parsed_total=direct_total=0.0
    for (raw,) in rows:
        try: direct_total += float(raw)
        except (TypeError,ValueError): pass
        if raw is None: review += 1; continue
        cleaned=''.join(ch for ch in str(raw).strip() if ch.isdigit() or ch in '.-')
        try: parsed_total += float(cleaned); included += 1
        except (TypeError,ValueError): review += 1
        else:
            if any(ch in str(raw) for ch in '£,'): currency_rejected += 1
    answer=dict(parsed_total_gbp=money(parsed_total),included_rows=included,total_rows=total,review_rows=review,findings=[{'defect_kind':'currency_formatted_amounts_rejected_by_direct_cast','location':'fact_dept_spend_over25k.amount_gbp','magnitude':currency_rejected},{'defect_kind':'missing_amount_values','location':'fact_dept_spend_over25k.amount_gbp','magnitude':review}])
    f={'parsed_total_gbp': {'correct':answer['parsed_total_gbp'],'naive':money(direct_total),'tol':0.01,'context':'Direct cast without currency normalization'},'included_rows': {'correct':included,'naive':0,'tol':0,'context':'Unnormalized amount coverage'},'review_rows': {'correct':review,'naive':1,'tol':0,'context':'Rows retained for follow-up'},'currency_rejected_rows': {'correct':currency_rejected,'naive':0,'tol':0,'context':'Currency-formatted rows rejected by direct cast'}}
    return answer,f


def buyer_supplier_profile(framework, start, end):
    guidance=(ROOT/'output/documents/spending/gcloud_sales_pre2019/notes/gcloud_sales_landing_2018.html').read_text(); assert 'by value' in guidance and 'volume' in guidance
    with connection() as c:
        rows=c.execute('''SELECT s.supplier_name,s.customer_name,s.sector,s.evidenced_spend,d.supplier_name IS NOT NULL AS in_directory FROM fact_gcloud_sales_pre2019 s LEFT JOIN dim_supplier d ON s.supplier_name=d.supplier_name WHERE s.framework=? AND s.return_month_iso BETWEEN ? AND ? ORDER BY s.supplier_name,s.customer_name,s.evidenced_spend''',[framework,start,end]).fetchall()
    all_value=math.fsum(float(r[3] or 0) for r in rows); all_rows=len(rows); central=[r for r in rows if r[2]=='Central Government']; wider=[r for r in rows if r[2]=='Wider Public Sector']; central_value=math.fsum(float(r[3] or 0) for r in central); wider_value=math.fsum(float(r[3] or 0) for r in wider)
    grouped={}
    for supplier,_,_,value,_ in central:
        z=grouped.setdefault(supplier or '<unrecorded supplier>',{'rows':0,'value':0.0}); z['rows']+=1; z['value']+=float(value or 0)
    top=sorted(grouped.items(),key=lambda x:(-x[1]['value'],x[0]))[:5]
    answer=dict(supplier_count=len({r[0] for r in rows}),directory_matched_rows=sum(bool(r[4]) for r in rows),central_supplier_count=len(grouped),central_value_gbp=money(central_value),central_value_share_pct=round(100*central_value/all_value,4) if all_value else 0.0,central_line_share_pct=round(100*len(central)/all_rows,4) if all_rows else 0.0,wider_customer_count=len({r[1] for r in wider}),wider_value_gbp=money(wider_value),top_central_suppliers=[dict(supplier=s,rows=z['rows'],value_gbp=money(z['value']),share_pct=round(100*z['value']/central_value,4) if central_value else 0.0) for s,z in top],all_rows=all_rows,all_value_gbp=money(all_value),denominator_rule='value_share_with_separate_volume')
    f={'central_value_share_pct': {'correct':answer['central_value_share_pct'],'naive':answer['central_line_share_pct'],'tol':0.0001,'context':'Line denominator substituted for value share'},'directory_matched_rows': {'correct':answer['directory_matched_rows'],'naive':0,'tol':0,'context':'Supplier directory join omitted'},'wider_customer_count': {'correct':answer['wider_customer_count'],'naive':0,'tol':0,'context':'Wider-public customers omitted'},'central_supplier_count': {'correct':answer['central_supplier_count'],'naive':0,'tol':0,'context':'Central supplier roll-up omitted'}}
    return answer,f


def management_charge_supplier_rollup(start, end):
    """Roll disclosed G-Cloud notices up to suppliers for a charge review.

    The agreement supplies the live rate and ceiling; the ledger procedure is
    deliberately different from the aggregate charge calculator: notices are
    reduced first, joined to the supplier directory, and ranked by supplier.
    """
    html = (ROOT/'output/documents/events/gcloud_event_pages/schema/gcloud_10_framework_agreement_page.html').read_text()
    rate = float(re.search(r'Management Charge.*?currently set at\s*([\d.]+)%', html, re.I | re.S).group(1)) / 100
    ceiling = float(re.search(r'Management Charge.*?amount of up to\s*([\d.]+)%', html, re.I | re.S).group(1)) / 100
    with connection() as c:
        rows = c.execute('''SELECT notice_id, slice_key, supplier_name, award_value_gbp, matched_terms
                            FROM fact_procurement_award
                            WHERE slice_key BETWEEN ? AND ?
                              AND lower(coalesce(matched_terms,'')) LIKE '%g_cloud%'
                            ORDER BY notice_id, slice_key''', [start, end]).fetchall()
        directory = {r[0] for r in c.execute('SELECT supplier_name FROM dim_supplier WHERE supplier_name IS NOT NULL').fetchall()}
    latest = {}
    for notice, sl, supplier, value, terms in rows:
        latest[notice] = (notice, sl, supplier, value)
    notices = list(latest.values())
    disclosed = [r for r in notices if r[3] is not None]
    grouped = {}
    for _, _, supplier, value in disclosed:
        key = supplier or '<unrecorded supplier>'
        z = grouped.setdefault(key, {'notices': 0, 'base': 0.0})
        z['notices'] += 1
        z['base'] += float(value)
    total_base = math.fsum(z['base'] for z in grouped.values())
    ranked = sorted(grouped.items(), key=lambda x: (-x[1]['base'], x[0]))
    top = [dict(supplier_name=s, notice_count=int(z['notices']), disclosed_base_gbp=money(z['base']),
                current_charge_gbp=money(z['base'] * rate),
                share_pct=round(100 * z['base'] / total_base, 4) if total_base else 0.0)
           for s, z in ranked[:5]]
    matched = {s for s, z in grouped.items() if s in directory}
    answer = dict(snapshot_rows=len(rows), distinct_notices=len(notices), disclosed_notices=len(disclosed),
                  undisclosed_notices=len(notices) - len(disclosed), supplier_count=len(grouped),
                  directory_matched_suppliers=len(matched), charge_base_gbp=money(total_base),
                  current_charge_total_gbp=money(total_base * rate),
                  ceiling_charge_total_gbp=money(total_base * ceiling),
                  rate_gap_gbp=money(total_base * (ceiling - rate)), top_supplier_charges=top)
    raw_base = math.fsum(float(r[3]) for r in rows if r[3] is not None)
    fingerprints = {
        'current_charge_total_gbp': {'correct': answer['current_charge_total_gbp'], 'naive': answer['ceiling_charge_total_gbp'], 'tol': 0.01,
                                     'context': 'Contract ceiling substituted for live management-charge rate'},
        'charge_base_gbp': {'correct': answer['charge_base_gbp'], 'naive': money(raw_base), 'tol': 0.01,
                            'context': 'Repeated snapshot rows retained instead of notice reduction'},
        'directory_matched_suppliers': {'correct': answer['directory_matched_suppliers'], 'naive': 0, 'tol': 0,
                                        'context': 'Supplier-directory linkage omitted from the roll-up'},
        'supplier_count': {'correct': answer['supplier_count'], 'naive': len(rows), 'tol': 0,
                           'context': 'Rows treated as suppliers instead of grouped supplier names'},
    }
    return answer, fingerprints
