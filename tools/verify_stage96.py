"""Audit coverage and exact source locators, not certification of normative validity."""
import argparse,collections,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',default='.');args=p.parse_args();root=Path(args.root)
def read(p):return json.loads((root/p).read_text(encoding='utf-8-sig'))
def ck(v,m):
 if not v:raise SystemExit('FAIL: '+m)
s=read('references/normative_status_registry.json');a=read('references/normative_status_stage96.json');am=read('references/amendment_06.json')
r=read('references/document_registry.json');o=read('references/reference_occurrences.json')['occurrences']
rows={x['document_id']:x for x in s['documents']};reviews={x['document_id']:x for x in a['reviews']}
ck(len(reviews)==len(a['reviews'])==55,'review uniqueness and count')
ck(a['schema']=='ntd.normative_status_stage96.v1' and a['source_pdf_sha256']==s['source_pdf_sha256'] and a['amendment_pdf_sha256']==am['source']['sha256'],'source identity')
hist={x['id'] for x in r['documents']};extra={x['id'] for x in am['external_documents']}
ck(len(hist)==137 and len(extra)==3 and not hist&extra and set(reviews)<=hist|extra,'source ids')
ck(len(set(reviews)&hist)==53 and len(set(reviews)&extra)==2,'scope')
ck(collections.Counter(x['prior_review_state'] for x in a['reviews'])=={'pending':50,'secondary_evidence':5},'prior state')
ck(all(rows[i]['review_state']=='official_evidence' for i in hist-set(reviews)) and len(hist-set(reviews))==84,'prior coverage')
for i,x in reviews.items():
 ck(x['search_completed'] and x['applicability_to_source_requirements']=='not_assessed' and x['finding'],'record review')
 if x['review_state']=='source_only':ck(not x['evidence'] and x['search_result'],'source-only')
 else:ck(x['evidence'] and all(e['url'].startswith('https://') and e['checked_on']==a['checked_on'] and e['finding'] for e in x['evidence']),'evidence')
 if i in hist:
  q=rows[i];ck(q['review_state']==x['review_state'] and q['note']==x['finding'] and q['stage9_6_assessment']==x['assessment'] and q['evidence']==x['evidence'] and q['status_for_examined_edition']==x['status_for_examined_edition'],'status projection')
  expect=[(v['id'],v['pdf']['page'],v['source_object_id'],v['pdf'].get('raw'),v['local_anchors']) for v in o if v['external_document_id']==i]
 else:
  expect=[(v['id'],v['source_page'],v['paragraph_id'],v['as_cited'],{'amendment':{k:v[k] for k in ('paragraph_id','char_start','char_end_exclusive')}}) for v in am['reference_occurrences'] if v['external_document_id']==i]
 got=[(v['occurrence_id'],v['page'],v['source_object_id'],v['raw'],v['local_anchors']) for v in x['occurrences']]
 ck(got==expect and len(got)==x['occurrence_count'],'occurrence coverage '+i)
 if x['status_for_examined_edition']!='not_verified':ck(any(e['source_type'] in ('official_act_government_copy','official_regulator_notice') for e in x['evidence']),'definitive status evidence')
g=s['stage9_6'];ck(a['summary']=={k:v for k,v in g.items() if k!='amendment_reviews'},'summary')
ck(dict(collections.Counter(x['review_state'] for x in reviews.values()))==g['review_counts'],'review counts')
ck(dict(collections.Counter(x['assessment'] for x in reviews.values()))==g['assessment_counts'],'assessment counts')
ck(sum(x['occurrence_count'] for x in reviews.values())==g['reviewed_occurrences']==158,'occurrence count')
counts=collections.Counter(x['review_state'] for x in rows.values());counts.update(x['review_state'] for i,x in reviews.items() if i in extra);counts['official_evidence']+=1
ck(dict(counts)==g['combined_status_counts'] and sum(counts.values())==140 and 'pending' not in counts,'combined counts')
ck({x['document_id'] for x in g['amendment_reviews']}==extra&set(reviews),'amendment review projection')
ck(s['release_gate']['state']=='blocked' and not g['all_current_validity_verified'],'release guard')
ck(reviews['ext:9a0fb0f556eb1276a805']['watch_date']=='2027-01-01' and reviews['ext:9a0fb0f556eb1276a805']['status_for_examined_edition']=='not_verified','FNP future date guard')
print('PASS: 55 reviews, 158 exact occurrence locators, 140 classified external entities; release remains blocked.')
