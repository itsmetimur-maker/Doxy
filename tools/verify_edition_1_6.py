"""Reproduce the derived 1–6 edition without altering historical data."""
import argparse, hashlib, json, re
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--root',default='.')
p.add_argument('--amendment-pdf',type=Path,help='Optional independently supplied PDF for byte verification')
args=p.parse_args();root=Path(args.root)
def read(p):return json.loads((root/p).read_text(encoding='utf-8-sig'))
def digest(b):return hashlib.sha256(b).hexdigest()
def normalized(p):return (root/p).read_text(encoding='utf-8-sig').encode('utf-8')
def ck(v,m):
 if not v:raise SystemExit('FAIL: '+m)
status=read('references/normative_status_registry.json');g=status['primary']['edition_gap']
ed=read(g['derived_edition_manifest']);a=read(ed['amendment_path'])
ck(ed['schema']=='ntd.derived_edition.v1' and a['schema']=='ntd.amendment_overlay.v1','schemas')
ck(a['base_edition_id']==ed['base_edition_id'] and a['base_document_id']==ed['base_document_id'],'base identity')
ck(ed['assembled_changes']==g['assembled_changes']==[1,2,3,4,5,6] and g['source_changes']==[1,2,3,4,5],'version separation')
ck(ed['amendment_pdf_sha256']==g['amendment_source_sha256']==a['source']['sha256']=='afefcc065b765b9a40c3a62fb48d331274b11394979d9fceb91f8044696d52d0','amendment PDF identity')
ck(a['source']['filename'].startswith('Извещение БВАИ 039.2024'),'amendment filename')
if args.amendment_pdf:ck(digest(args.amendment_pdf.read_bytes())==a['source']['sha256'],'supplied PDF bytes')
ck(digest(normalized(ed['base_document_path']))==ed['base_text_sha256'],'historical text hash')
lines=normalized(ed['base_document_path']).decode().splitlines();pg=0;pages={}
for i,line in enumerate(lines,1):
 m=re.match(r'^<!-- source_pdf_page: (\d+) -->$',line)
 if m:pg=int(m[1])
 pages[i]=pg
ck([(o['target'],o['operation'],o['anchor']['after_base_line']) for o in a['operations']]==[('2','append',49),('18.4.2.1','append',1627)],'append operations')
byline={o['anchor']['after_base_line']:o for o in a['operations']}
for n,o in byline.items():
 v=o['anchor'];ck(v['base_document_path']==ed['base_document_path'] and pages[n]==v['base_pdf_page'] and digest(lines[n-1].encode())==v['base_line_sha256'],'insertion anchor '+o['id'])
result=['<!-- derived_edition: changes_1_6; source PDF pages refer to historical edition; amendment paragraphs refer to notice БВАИ 039.2024 page 1; not official edition -->'];loc={};pars={}
for i,line in enumerate(lines,1):
 result.append(line)
 if i in byline:
  o=byline[i]
  for para in o['paragraphs']:
   p=para['id'];ck(p not in loc and para['page']==1,'paragraph ID/provenance')
   result.extend(['',f'<!-- amendment:6 paragraph:{p} target:{o["target"]} notice_page:1 -->',para['text']]);loc[p]=len(result);pars[p]=para['text']
  result.append('')
result_bytes=('\n'.join(result)+'\n').encode()
ck(loc==ed['paragraph_lines'] and len(loc)==5,'derived paragraph lines')
ck(digest(result_bytes)==ed['derived_text_sha256'] and result_bytes==normalized(ed['derived_text_path']),'reproduced text bytes')
def ids(items):
 d={x['id']:x for x in items};ck(len(d)==len(items),'duplicate IDs');return d
historic=read('references/document_registry.json')
base_docs=ids(historic['documents']);new_docs=ids(a['external_documents'])
base_occ=ids(read('references/reference_occurrences.json')['occurrences']);new_occ=ids(a['reference_occurrences'])
base_edges=ids(read('references/reference_relationships.json')['relationships']);new_edges=ids(a['relationships'])
base_sym=ids(read('symbols/symbol_dictionary.json')['symbols']+read('symbols/table_scoped_symbol_extension_v7.json')['symbols']);new_sym=ids(a['symbols'])
for b,n in ((base_docs,new_docs),(base_occ,new_occ),(base_edges,new_edges),(base_sym,new_sym)):ck(not set(b)&set(n),'ID collision')
ck(ed['base_pdf_sha256']==historic['source_pdf_sha256'],'historical PDF identity')
ck(set(new_edges)=={r['relationship_id'] for r in new_occ.values()},'edge coverage')
for x in new_occ.values():
 t=pars[x['paragraph_id']]; e=new_edges[x['relationship_id']]
 ck(0<=x['char_start']<x['char_end_exclusive']<=len(t) and t[x['char_start']:x['char_end_exclusive']]==x['as_cited'],'reference span')
 ck(x['source_page']==1 and x['external_document_id'] in set(base_docs)|set(new_docs),'reference target')
 ck((e['source_id'],e['target_id'],e['occurrence_id'],e['type'])==(x['paragraph_id'],x['external_document_id'],x['id'],x['reference_type']),'edge identity')
ck({x['notation'] for x in new_sym.values()}=={'SR_B','SNR_N'},'symbol identities')
for x in new_sym.values():
 t=pars[x['paragraph_id']];ck(t[x['char_start']:x['char_end_exclusive']]==x['notation'] and x['external_document_id'] in new_docs,'symbol span')
ck({(e['source_id'],e['target_id']) for e in a['symbol_relationships']}=={(x['id'],x['paragraph_id']) for x in new_sym.values()},'symbol edges')
ck((len(base_docs),len(base_occ),len(base_edges),len(base_sym))==(137,358,369,136),'historical counts')
ck(ed['counts']=={'external_documents':140,'reference_occurrences':363,'reference_relationships':374,'symbol_records':138,'amendment_paragraphs':5,'internal_objects':181},'manifest counts')
ck((len(new_docs),len(new_occ),len(new_edges),len(new_sym))==(3,5,5,2),'added counts')
ck(status['release_gate']['state']=='blocked','release gate')
print('PASS: derived text reproduced; 2 insertion anchors; 5 paragraphs; 140 documents, 363 references, 374 relationships, 138 symbol records; historical edition retained.')
