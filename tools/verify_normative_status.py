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
  check(x['examined_edition'] and any(e['source_type'] in ('official_registry','official_regulator_notice','official_act_government_copy') for e in x['evidence']),'missing official evidence')
 if x['edition_match']=='exact_cited_edition':check(x['examined_edition'] in y['explicit_editions'],'edition mismatch')
 if x['review_state']=='pending':check(not x['evidence'] and x['status_for_examined_edition']=='not_verified','pending decision')
 for e in x['evidence']:check(e['url'].startswith('https://') and e['checked_on'],'evidence')
check(dict(collections.Counter(x['review_state'] for x in rows))==s['counts'],'counts')
g=s['primary']['edition_gap']
check(sorted(set(g['issuer_listed_changes'])-set(g['source_changes']))==g['missing_changes'],'amendment gap')
check(g['missing_changes']==[6] and g['change_text_loaded'],'historical amendment gap preserved')
check(s['release_gate']['state']=='blocked' and s['release_gate']['reason']=='pending_normative_review_and_final_acceptance','release gate')
catalogs={c['filename']:c for c in s['issuer_catalogs']}
check(len(catalogs)==3,'issuer catalogs')
for x in [s['primary']]+rows:
 for e in x['evidence']:
  if e['source_type']=='issuer_catalog_pdf':
   check(e['filename'] in catalogs and e['pdf_sha256']==catalogs[e['filename']]['sha256'] and e['page']>0 and e['position']>0,'catalog evidence')
a3=s['stage9_3']; byid={x['document_id']:x for x in rows}
occ=read('references/reference_occurrences.json')['occurrences']
check(len(a3['audited_ids'])==len(set(a3['audited_ids']))==63,'stage 9.3 coverage')
check(len(a3['changed_status_ids'])==len(set(a3['changed_status_ids']))==21,'stage 9.3 obsolete count')
check(set(a3['changed_status_ids'])<=set(a3['audited_ids'])<=set(byid),'stage 9.3 ids')
nc=ne=0
for i in a3['changed_status_ids']:
 x=byid[i]; check(x['status_for_examined_edition'] in ('replaced','withdrawn_in_rf','cancelled'),'status')
 expected=[(o['id'],o['pdf']['page'],o['source_object_id'],'exact_date_as_cited' if o['explicit_edition_designation']==x['examined_edition'] else 'undated_or_other_reference',o['reference_type']) for o in occ if o['external_document_id']==i]
 current=[(c['occurrence_id'],c['page'],c['source_object_id'],c['citation_match'],c['reference_type']) for c in x['review_candidates']]
 check(current==expected,'review candidates '+i)
 nc+=len(current);ne+=sum(c[3]=='exact_date_as_cited' for c in current)
check((nc,ne,nc-ne)==(a3['review_candidate_occurrences'],a3['exact_date_occurrences'],a3['other_occurrences']),'candidate counts')
print('PASS: primary and %d external entities; %s; source links preserved' %(len(rows),s['counts']))

am=read(g['amendment_overlay'])
check(am['source']['sha256']==g['amendment_source_sha256'],'amendment source hash')
check(am['effective_date']==g['change_effective_date'] and am['approval_order']==g['change_approval_order'],'amendment provenance')
check(am['base_document_id']==r['source_document_id'] and am['number']==6,'amendment identity')
check(am['state']=='integrated_derived_edition_pending_final_acceptance','overlay state')
check([(x['operation'],x['target'],len(x['paragraphs'])) for x in am['operations']]==[('append','2',1),('append','18.4.2.1',4)],'amendment operations')
pars={p['id']:p for o in am['operations'] for p in o['paragraphs']}
ids={x['id'] for x in am['external_documents']}
check(len(ids)==3 and not (ids & set(d)),'new document ids')
check(len(am['reference_occurrences'])==5,'new references')
for x in am['reference_occurrences']:
 check(x['external_document_id'] in ids|set(d) and x['as_cited'] in pars[x['paragraph_id']]['text'],'overlay citation')
check({x['notation'] for x in am['symbols']}=={'SR_B','SNR_N'},'overlay symbols')
for x in am['symbols']:
 check(x['notation'] in pars[x['paragraph_id']]['text'] and x['external_document_id'] in ids,'symbol context')
print('PASS: amendment 6 overlay, 2 operations, 5 paragraphs, 5 references, 2 symbols; derived edition integrated; release remains blocked')
