# Structural verification only; not a legal or engineering validation.
import argparse,json,collections
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',default='.');a=p.parse_args()
root=Path(a.root)
def read(f):return json.loads((root/f).read_text(encoding='utf-8-sig'))
r=read('references/document_registry.json');s=read('references/normative_status_registry.json')
def check(v,msg):
 if not v:raise SystemExit('FAIL: '+msg)
d={x['id']:x for x in r['documents']}; rows=s['documents']
check(s['schema']=='ntd.normative_status_registry.v1','schema')
check(s['primary']['document_id']==r['source_document_id'],'source id')
check(s['source_pdf_sha256']==r['source_pdf_sha256'],'source hash')
check(len(d)==len(r['documents'])==len(rows)==len({x['document_id'] for x in rows}),'unique IDs')
check(set(d)=={x['document_id'] for x in rows},'coverage')
for x in rows:
 y=d[x['document_id']]
 check(x['designation_as_registered']==y['designation'] and x['explicit_editions_as_cited']==y['explicit_editions'] and x['occurrence_count']==len(y['occurrence_ids']),'source identity '+x['document_id'])
 check(x['applicability_to_source_requirements']=='not_assessed','unexpected applicability')
 if x['status_for_examined_edition']!='not_verified':
  check(x['examined_edition'] and any(e['source_type']=='official_registry' for e in x['evidence']),'missing official evidence')
 if x['edition_match']=='exact_cited_edition':check(x['examined_edition'] in y['explicit_editions'],'edition mismatch')
 if x['review_state']=='pending':check(not x['evidence'] and x['status_for_examined_edition']=='not_verified','pending decision')
 for e in x['evidence']:check(e['url'].startswith('https://') and e['checked_on'],'evidence')
check(dict(collections.Counter(x['review_state'] for x in rows))==s['counts'],'counts')
print('PASS: primary and %d external entities; %s; source links preserved' %(len(rows),s['counts']))
