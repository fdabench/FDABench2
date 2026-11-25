"""Computed references for the ten selected batch OFAC static probes.

All sources are read-only; task inputs are selectors, never expected results.
"""
from __future__ import annotations
import os

import csv
import datetime as dt
import json
import re
import sys
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import xml.etree.ElementTree as ET

import duckdb
from bs4 import BeautifulSoup
from pypdf import PdfReader

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
from sources import src


def source(rel):
    return src(rel.removeprefix('output/'), scenario='ofac_sanctions')


def connect():
    return duckdb.connect(source('duckdb/ofac_sanctions.duckdb'), read_only=True)


def csv_rows(rel, delimiter=',', metadata=False):
    with open(source(rel), encoding='utf-8-sig', newline='') as handle:
        if metadata:
            meta = next(csv.reader(handle))
            assert meta[0] == 'Last Updated'
        return list(csv.DictReader(handle, delimiter=delimiter))


def pdf_text(rel):
    return re.sub(r'\s+', ' ', ' '.join(p.extract_text() or '' for p in PdfReader(source(rel)).pages))


def html_text(name):
    path = source('documents/methodology/ofac_sdn_data_spec/raw/' + name)
    return BeautifulSoup(Path(path).read_text(), 'html.parser').get_text(' ', strip=True)


def rounded(value, places=2):
    return float(Decimal(str(value)).quantize(Decimal(10) ** -places, rounding=ROUND_HALF_UP))


def ratio(a, b):
    return rounded(Decimal(str(a)) / Decimal(str(b)))


def fp(correct, naive, field, method, tol=0):
    assert abs(correct - naive) > tol, (field, correct, naive)
    return dict(correct=correct, naive=naive, field=field, method=method, tol=tol)


def result(answer, fingerprints, cross_check):
    return dict(answer=answer, fingerprints=fingerprints, cross_check=cross_check)


def multilingual():
    doc = html_text('sdn_advanced_standard_faq.html')
    assert 'basic Latin version' in doc and 'weak' in doc and 'strong' in doc
    with connect() as con:
        rows = con.execute('''SELECT a.alias_script, a.alias_name, a.entity_uid,
          a.alias_uid, a.alias_strength FROM fact_sdn_alias a
          JOIN fact_sdn_entity e USING(entity_uid)
          WHERE e.snapshot_date = DATE '2026-04-30'
          ORDER BY a.alias_script, a.alias_name, a.entity_uid, a.alias_uid''').fetchall()
        sql_entities = con.execute('''SELECT count(DISTINCT a.entity_uid)
          FROM fact_sdn_alias a JOIN fact_sdn_entity e USING(entity_uid)
          WHERE e.snapshot_date=DATE '2026-04-30' AND a.alias_script <> 'Latin' ''').fetchone()[0]
    counts = Counter(r[0] for r in rows)
    nonlatin = [r for r in rows if r[0] != 'Latin']
    entities = {r[2] for r in nonlatin}
    strong = {r[2] for r in nonlatin if r[4] == 'strong'}
    weak = {r[2] for r in nonlatin if r[4] == 'weak'}
    mixed = {r[2] for r in nonlatin if r[2] in strong and r[2] in weak}
    assert strong | weak == entities and len(entities) == sql_entities
    answer = {
        'script_counts': [dict(script=k, rows=v) for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))],
        'multilingual_entity_count': len(entities),
        'strong_multilingual_entities': len(strong),
        'weak_only_multilingual_entities': len(weak - strong),
        'mixed_strength_entities': len(mixed),
        'sample_aliases': [dict(alias=r[1], script=r[0], entity_uid=r[2]) for r in nonlatin[:5]],
    }
    return result(answer, {
        'representation_fanout': fp(len(entities), len(nonlatin), 'multilingual_entity_count', 'Count non-Latin alias rows instead of distinct entity_uid.'),
        'ignore_strength': fp(len(strong), len(entities), 'strong_multilingual_entities', 'Treat every non-Latin alias as strong.'),
        'weak_overlap': fp(len(weak - strong), len(weak), 'weak_only_multilingual_entities', 'Count all weak-alias entities without subtracting entities also having strong non-Latin aliases.'),
        'mixed_strength': fp(len(mixed), 0, 'mixed_strength_entities', 'Assume each entity has only one alias-strength class and report no mixed-strength entities.'),
    }, 'SQL distinct count agrees with Python alias sets; strong and weak-only sets partition multilingual coverage.')


def license_scope():
    text = pdf_text('documents/general_license/ofac_gl_pdfs/RUSSIA-GL-1B.pdf')
    party = re.search(r'involving (Federal State Budgetary Institution Marine Rescue Service) \(MRS\)', text).group(1)
    threshold = int(re.search(r'(\d+) percent or greater interest', text).group(1))
    restricted_to_party = 'other than the blocked persons identified in paragraph (a)' in text
    assert 'vessels' in text and restricted_to_party
    with connect() as con:
        rows = con.execute('''SELECT DISTINCT e.entity_uid, e.primary_name, e.entity_type
          FROM fact_sdn_entity e JOIN fact_sdn_program_designation p USING(entity_uid, snapshot_date)
          WHERE e.snapshot_date=DATE '2026-04-30' AND p.program_code='RUSSIA-EO14024' ''').fetchall()
    named = {r[0] for r in rows if r[1].casefold() == party.casefold()}
    population = {r[0] for r in rows}
    assert named <= population and named
    answer = dict(tagged_entities=len(population), named_party_entities=len(named),
                  unsubstantiated_entities=len(population - named),
                  type_breakdown=[dict(entity_type=k, entities=sum(r[2] == k for r in rows))
                                  for k in sorted({r[2] for r in rows})],
                  ownership_threshold_pct=threshold,
                  tag_only_authorization_supported=bool(population == named and not restricted_to_party))
    return result(answer, {
        'program_as_party': fp(len(named), len(population), 'named_party_entities', 'Substitute program membership for the party named in paragraph (a).'),
        'unsupported_residual': fp(len(population - named), len(population - population), 'unsubstantiated_entities', 'Assume every tagged entity already has license-specific party evidence.'),
        'authorization_claim': fp(answer['tag_only_authorization_supported'], bool(population), 'tag_only_authorization_supported', 'Approve the authorization claim whenever the program-tag query returns records.'),
    }, 'Named party extracted from GL 1B matches the SDN primary name; distinct tagged set partitions into direct-name support and unsubstantiated remainder.')


def consolidated_scope():
    text = html_text('consolidated_list_data_format.html')
    assert 'all of its non-SDN sanctions lists' in text and 'Included in the Consolidated' in text
    with connect() as con:
        date = con.execute('SELECT max(snapshot_date) FROM fact_consolidated_entity').fetchone()[0]
        rows = con.execute('SELECT entity_uid,list_code FROM fact_consolidated_entity WHERE snapshot_date=?', [date]).fetchall()
        joined = con.execute('''SELECT count(*),count(DISTINCT e.entity_uid)
          FROM fact_consolidated_entity e JOIN fact_consolidated_alias a USING(entity_uid)
          JOIN fact_consolidated_address d USING(entity_uid) WHERE e.snapshot_date=?''', [date]).fetchone()
        sdn = con.execute('SELECT count(*) FROM fact_sdn_entity WHERE snapshot_date=?', [date]).fetchone()[0]
    materialized = csv_rows('datasets/consolidated_designation/tables/ofac_consolidated_list/fact_consolidated_entity.csv')
    materialized = [r for r in materialized if r['snapshot_date'] == date.isoformat()]
    assert Counter(rows) == Counter((r['entity_uid'],r['list_code']) for r in materialized)
    population = {r[0] for r in rows}
    families = sorted({r[1] for r in rows})
    generic = {r[0] for r in rows if r[1] == 'CONSOLIDATED'}
    answer = dict(consolidated_population=len(population),
                  family_counts=[dict(list_code=k, entities=len({r[0] for r in rows if r[1] == k})) for k in families],
                  omitted_by_label_filter=len(population-generic),
                  lost_to_detail_inner_join=len(population)-joined[1],
                  detail_join_rows=joined[0],
                  family_join_loss=[dict(list_code=k, entities=0) for k in families])
    with connect() as con:
        family_join_loss = con.execute('''WITH p AS (SELECT DISTINCT entity_uid,list_code
          FROM fact_consolidated_entity), a AS (SELECT DISTINCT entity_uid FROM fact_consolidated_alias),
          d AS (SELECT DISTINCT entity_uid FROM fact_consolidated_address), j AS
          (SELECT DISTINCT p.entity_uid FROM p JOIN a USING(entity_uid) JOIN d USING(entity_uid))
          SELECT p.list_code, count(*) FROM p LEFT JOIN j USING(entity_uid)
          WHERE j.entity_uid IS NULL GROUP BY p.list_code ORDER BY p.list_code''').fetchall()
    answer['family_join_loss'] = [dict(list_code=k, entities=int(v)) for k,v in family_join_loss]
    return result(answer, {
        'label_only': fp(len(population),len(generic),'consolidated_population','Filter list_code to CONSOLIDATED.'),
        'detail_fanout': fp(len(population),joined[0],'consolidated_population','Count the alias/address inner-join rows as entities.'),
        'inner_join_loss': fp(len(population),joined[1],'consolidated_population','Deduplicate the inner join but lose parents lacking a child row.'),
        'sdn_union': fp(len(population),sdn+len(population),'consolidated_population','Add the SDN population to the non-SDN consolidated release.'),
        'family_loss': fp(sum(v for _,v in family_join_loss), 0, 'lost_to_detail_inner_join', 'Assume every list family has complete alias and address child coverage.'),
    }, 'The latest entity/list pairs match the materialized CSV exactly; detail fanout and parent loss are measured separately.')


def interpol_queue():
    root = ET.parse(source('datasets/un_designation/raw/consolidated.xml')).getroot()
    individual = list(root.findall('./INDIVIDUALS/INDIVIDUAL'))
    entity = list(root.findall('./ENTITIES/ENTITY'))
    nodes = individual + entity
    flagged = lambda seq: sum((n.findtext('HAS_INTERPOL_LINK') or '').strip().upper() == 'YES' for n in seq)
    yes = flagged(nodes)
    assert flagged(list(root.iter('INDIVIDUAL'))) + flagged(list(root.iter('ENTITY'))) == yes
    with connect() as con:
        warehouse = con.execute("SELECT count(*) FROM fact_un_sanction_entity").fetchone()[0]
        comments = con.execute("SELECT count(*) FROM fact_un_sanction_entity WHERE upper(comments) LIKE '%INTERPOL%'").fetchone()[0]
    assert warehouse == len(nodes)
    answer = dict(interpol_records=yes, individual_queue=flagged(individual), entity_queue=flagged(entity),
                  interpol_pct=ratio(yes*100,len(nodes)), release_records=len(nodes))
    return result(answer, {
        'comment_proxy': fp(yes,comments,'interpol_records','Search warehouse comments for INTERPOL instead of reading the XML flag.'),
        'individual_only_denominator': fp(answer['interpol_pct'],ratio(yes*100,len(individual)),'interpol_pct','Divide the combined queue by only the individual section.',0.005),
    }, 'Both XML sections reconcile with an independent element traversal and the warehouse release row total.')


def eu_effective():
    rows = csv_rows('datasets/eu_designation/raw/eu_full_list.csv', delimiter=';')
    cutoff = dt.date(2023,12,31)
    def eligible(r, field):
        return bool(r[field]) and dt.date.fromisoformat(r[field]) <= cutoff
    effective = [r for r in rows if eligible(r,'Entity_Regulation_EntryIntoForceDate')]
    designated = [r for r in rows if eligible(r,'Entity_DesignationDate')]
    ids = {r['Entity_LogicalId'] for r in effective}
    alternative = {r['Entity_LogicalId'] for r in designated}
    assert all(r['Entity_LogicalId'] for r in rows)
    with connect() as con:
        independent = con.execute('''SELECT count(*),count(DISTINCT Entity_LogicalId)
          FROM read_csv(?,delim=';',header=true,all_varchar=true)
          WHERE try_cast(Entity_Regulation_EntryIntoForceDate AS DATE)<=DATE '2023-12-31' ''',
          [source('datasets/eu_designation/raw/eu_full_list.csv')]).fetchone()
    assert independent == (len(effective),len(ids))
    answer = dict(effective_entities=len(ids),effective_rows=len(effective),
                  wrongly_included_entities=len(alternative-ids),wrongly_omitted_entities=len(ids-alternative))
    return result(answer, {
        'designation_date': fp(len(ids),len(alternative),'effective_entities','Use Entity_DesignationDate for the same inclusive cutoff.'),
        'name_row_grain': fp(len(ids),len(effective),'effective_entities','Count qualifying flat-file rows as unique sanctioned entities.'),
        'row_date_proxy': fp(len(effective),len(designated),'effective_rows','Apply the cutoff to designation dates instead of regulation entry into force.'),
    }, 'Python entity sets and DuckDB CSV scan agree; directional cohort differences are computed by logical ID.')


def uk_designated():
    rows = csv_rows('datasets/uk_designation/raw/ConList.csv',metadata=True)
    def in_year(r, field):
        return bool(r[field]) and dt.datetime.strptime(r[field],'%d/%m/%Y').year == 2022
    designated = [r for r in rows if in_year(r,'UK Sanctions List Date Designated')]
    listed = [r for r in rows if in_year(r,'Listed On')]
    target = {r['Group ID'] for r in designated}
    proxy = {r['Group ID'] for r in listed}
    with connect() as con:
        raw_listed = Counter((r['Group ID'],r['Listed On']) for r in rows)
        assert raw_listed == Counter(con.execute('SELECT uk_group_id,listed_on FROM fact_uk_sanction_entity').fetchall())
    answer = dict(designated_entities=len(target),represented_rows=len(designated),
                  listed_only_entities=len(proxy-target),designated_only_entities=len(target-proxy),
                  name_expansion_factor=ratio(len(designated),len(target)))
    return result(answer, {
        'listed_date_transfer': fp(len(target),len(proxy),'designated_entities','Use the warehouse Listed On cohort instead of the raw UK designation date.'),
        'aliases_as_people': fp(len(target),len(designated),'designated_entities','Count all name and alias rows as distinct designation subjects.'),
        'listed_row_proxy': fp(len(designated),len(listed),'represented_rows','Use Listed On instead of the UK designation date for row coverage.'),
    }, 'Raw Group ID/Listed On multiplicities reconcile exactly with the warehouse; designation and listing cohorts are compared as sets.')


def uk_quarters():
    rows = csv_rows('datasets/uk_designation/raw/ConList.csv',metadata=True)
    russia = [r for r in rows if r['Regime'] == 'Russia']
    def cohort(fmt):
        out=[]
        for r in russia:
            try: date=dt.datetime.strptime(r['Listed On'],fmt).date()
            except ValueError: continue
            if date.year == 2022: out.append((r['Group ID'],(date.month-1)//3+1))
        return out
    good=cohort('%d/%m/%Y'); bad=cohort('%m/%d/%Y')
    quarter_rows=Counter(q for _,q in good)
    answer = dict(cohort_rows=len(good),unique_entities=len({k for k,_ in good}),
                  quarter_counts=[dict(quarter='Q'+str(q),rows=quarter_rows[q],entities=len({k for k,j in good if j==q})) for q in range(1,5)],
                  busiest_quarter='Q'+str(min(quarter_rows,key=lambda q:(-quarter_rows[q],q))),
                  multi_name_entities=sum(v>1 for v in Counter(k for k,_ in good).values()))
    with connect() as con:
        sql=con.execute('''SELECT count(*),count(DISTINCT uk_group_id) FROM fact_uk_sanction_entity
          WHERE regime='Russia' AND year(try_strptime(listed_on,'%d/%m/%Y'))=2022''').fetchone()
    assert sql == (answer['cohort_rows'],answer['unique_entities'])
    return result(answer, {
        'month_first': fp(len(good),len(bad),'cohort_rows','Parse the British Listed On strings using month/day/year.'),
        'deduplicate_workload': fp(len(good),len({k for k,_ in good}),'cohort_rows','Deduplicate Group ID before measuring name-screening workload.'),
        'names_as_subjects': fp(answer['unique_entities'],len(good),'unique_entities','Count each release name row as a separate subject.'),
    }, 'Quarterly name-row totals and distinct Group IDs reconcile against the Russia warehouse cohort.')


def exodus_quality():
    with connect() as con:
        case, path, flag, settlement_amount = con.execute("SELECT case_id,case_pdf_path,egregious,penalty_amount_usd FROM fact_enforcement_settlement WHERE respondent_name='Exodus Movement, Inc.'").fetchone()
        columns={r[0] for r in con.execute('DESCRIBE fact_enforcement_settlement').fetchall()}
        nrows,nviol=con.execute('SELECT count(*),sum(try_cast(violation_count AS INTEGER)) FROM fact_enforcement_violation WHERE case_id=?',[case]).fetchone()
        settlement_rows=con.execute('SELECT count(*) FROM fact_enforcement_settlement WHERE case_id=?',[case]).fetchone()[0]
    text=pdf_text(path)
    total=int(re.search(r'for ([\d,]+) apparent violations',text).group(1).replace(',',''))
    match=re.search(r'(\d+) of the (\d+) apparent violations were egregious',text)
    egregious=int(match.group(1))
    base_match = re.search(r'total base civil monetary penalty amount is \$([\d,]+)', text, re.I)
    assert base_match
    base_penalty = int(base_match.group(1).replace(',', ''))
    assert int(match.group(2)) == total == nviol
    findings=[]
    if 'apparent_violation_count' not in columns:
        findings.append(dict(defect_kind='document_denominator',location='fact_enforcement_settlement.apparent_violation_count',magnitude=settlement_rows))
    if not (flag or '').strip():
        findings.append(dict(defect_kind='classification',location='fact_enforcement_settlement.egregious',magnitude=settlement_rows))
    naive=int((flag or '').strip().lower() in ('true','yes','1'))
    answer=dict(total_violations=total,egregious_violations=egregious,
                non_egregious_violations=total-egregious,egregious_pct=ratio(egregious*100,total),
                base_penalty_usd=base_penalty,findings=findings)
    return result(answer, {
        'detail_row_denominator': fp(total,nrows,'total_violations','Count linked violation rows instead of summing their apparent-violation measure.'),
        'blank_is_none_egregious': fp(egregious,naive,'egregious_violations','Treat a blank settlement egregious flag as a negative classification.'),
        'blank_flag_share': fp(answer['egregious_pct'],ratio(naive*100,total),'egregious_pct','Use a blank-to-false settlement flag in the case share.',0.005),
        'base_penalty_source': fp(base_penalty, settlement_amount, 'base_penalty_usd', 'Use the final settlement amount as the base penalty instead of the penalty-calculation total.'),
    }, 'The PDF denominator reconciles to linked violation_count; findings are generated from the settlement schema and the actual blank field.')


def enforcement_portfolio():
    names=['NewTek, Inc.','Danfoss A/S','Swedbank AS (Latvia)','MoneyGram Payment Systems, Inc.','Microsoft Corporation']
    rows=[]
    with connect() as con:
        for name in names:
            case,penalty,path=con.execute('SELECT case_id,penalty_amount_usd,case_pdf_path FROM fact_enforcement_settlement WHERE respondent_name=?',[name]).fetchone()
            text=pdf_text(path)
            match=re.search(r'(?:for|engaged in) ([\d,]+) apparent violations',text,re.I)
            assert match,name
            count=int(match.group(1).replace(',',''))
            warehouse=con.execute("SELECT coalesce(sum(try_cast(violation_count AS INTEGER)),0) FROM fact_enforcement_violation WHERE case_id=?",[case]).fetchone()[0]
            if name == 'Microsoft Corporation':
                section=text.split('In total,')[1].split('Penalty Calculations')[0]
                assert sum(int(n.replace(',','')) for n in re.findall(r'([\d,]+) apparent violations of',section)) == count
            rows.append(dict(respondent=name,apparent_violations=count,warehouse_violations=warehouse,
                             settlement_usd=penalty,rate_usd=ratio(penalty,count)))
    rows.sort(key=lambda r:r['respondent'])
    total=sum(r['apparent_violations'] for r in rows)
    naive=sum(r['warehouse_violations'] for r in rows)
    penalty=sum(Decimal(str(r['settlement_usd'])) for r in rows)
    answer=dict(case_reconciliation=rows,portfolio_violations=total,portfolio_penalty_usd=float(penalty),
                pooled_rate_usd=ratio(penalty,total),warehouse_rate_usd=ratio(penalty,naive))
    return result(answer, {
        'warehouse_program_sum': fp(total,naive,'portfolio_violations','Sum all warehouse program-row counts, treating absent counts as zero.'),
        'warehouse_pooled_rate': fp(answer['pooled_rate_usd'],answer['warehouse_rate_usd'],'pooled_rate_usd','Divide total case settlements by the unreconciled warehouse denominator.',0.005),
        'average_case_rates': fp(answer['pooled_rate_usd'],rounded(sum(Decimal(str(r['settlement_usd']))/r['apparent_violations'] for r in rows)/len(rows)),'pooled_rate_usd','Average case-level rates instead of dividing portfolio totals.',0.005),
    }, 'Each denominator is extracted from its case PDF; Microsoft also reconciles to its itemized program counts; settlements are counted once per case.')


TASKS = {'03':multilingual,'20':license_scope,'23':consolidated_scope,'b06':interpol_queue,
         'b09':eu_effective,'b10':uk_designated,'c10':uk_quarters,'c04':exodus_quality,'c07':enforcement_portfolio}


def emit(suffix):
    print(json.dumps(dict(task_id='ofac_sanctions.'+suffix,**TASKS[suffix]()),sort_keys=True,separators=(',',':'),ensure_ascii=False))
