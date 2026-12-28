#!/usr/bin/env python3
"""Stage 8 data-layer acceptance checks, standard library only."""
import argparse, collections, hashlib, json, re, struct, sys, zlib, unicodedata
from pathlib import Path
from verify_external_references import verify as verify_external

TX='text/STO_CKTI_10_002_2007_text_scan_v8'
MARK=re.compile(r'\[\[(OBJECT(?:_REF)?):(TABLE|FIGURE|FORMULA|RELATION):([^\]]+)\]\]')
PAGE=re.compile(r'<!-- source_pdf_page: (\d+) -->')
def load(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def require(x,msg):
    if not x: raise ValueError(msg)
def unique(items,key='id'):
    r={x[key]:x for x in items};require(len(r)==len(items),'duplicate '+key);return r
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def png(p,wh,h):
    b=p.read_bytes()
    require(hashlib.sha256(b).hexdigest()==h,f'hash mismatch: {p}')
    require(b[:8]==b'\x89PNG\r\n\x1a\n',f'bad PNG: {p}')
    pos=8; chunks=[]; idat=[]
    while pos<len(b):
      require(pos+12<=len(b),f'truncated PNG {p}'); n=struct.unpack('>I',b[pos:pos+4])[0];typ=b[pos+4:pos+8];payload=b[pos+8:pos+8+n]
      require(pos+12+n<=len(b),f'truncated PNG chunk {p}')
      require(zlib.crc32(typ+payload)&0xffffffff==struct.unpack('>I',b[pos+8+n:pos+12+n])[0],f'bad CRC {p}')
      pos+=12+n;chunks.append(typ)
      if typ==b'IHDR':require(struct.unpack('>II',payload[:8])==tuple(wh),f'dimensions mismatch {p}')
      if typ==b'IDAT':idat.append(payload)
      if typ==b'IEND':break
    require(chunks[0]==b'IHDR' and chunks[-1]==b'IEND' and pos==len(b) and idat,f'incomplete PNG {p}')
    require(len(zlib.decompress(b''.join(idat)))>0,f'empty PNG pixels {p}')

def run(root):
    root=Path(root).resolve(); R=[]
    def record(id_,fn):
      try: detail=fn();R.append({'id':id_,'status':'PASS','detail':detail})
      except Exception as e:R.append({'id':id_,'status':'FAIL','detail':str(e)})
    M=load(root/TX/'manifest.json'); I=load(root/TX/'objects_index.json'); T=load(root/TX/'text_map.json')
    doc=(root/TX/'document.md').read_text(encoding='utf-8-sig'); objects=unique(I['objects'])
    figs=unique(load(root/'figures/figure_catalog.json')['figures'])
    f=load(root/'formulas/formula_registry_changes_1_5.json'); formulas=unique(f['formulas']+f['normative_relations'])
    tables={o['id']:load(root/o['file_path']) for o in objects.values() if o['status']=='available_json'}
    dictionary=load(root/'symbols/symbol_dictionary.json'); ext=load(root/'symbols/table_scoped_symbol_extension_v7.json'); occ=load(root/'symbols/symbol_occurrences.json')
    def data():
      for p in (root/'references').glob('*.json'):load(p)
      require(M['document']['id']==I['document_id']==T['document_id'],'document identity')
      require(M['edition']['id']==I['edition_id']==T['edition_id'],'edition identity')
      require(len(objects)==181 and len(tables)==59 and len(figs)==71 and len(formulas)==48,'counts')
      for k,p in M['support_files'].items():require((root/TX/p).exists(),f'missing support {k}')
      for o in objects.values():
        if o['status'] in ['available_json','available_file']:require((root/o['file_path']).is_file(),'missing '+o['id'])
        if o['status']=='excluded_in_source':require(not o.get('file_path'),'excluded path '+o['id'])
      return {'active_objects':178,'excluded_tables':3,'tables':59,'figures':71,'formulas_relations':48}
    record('E2E-01',data)
    def links():
      markers=[];page=None;ordinal=0
      for i,line in enumerate(doc.splitlines(),1):
        m=PAGE.search(line)
        if m:page=int(m.group(1));ordinal=0
        for mode,typ,id_ in MARK.findall(line):
          ordinal+=1;require(id_ in objects,'unknown ID '+id_)
          require(objects[id_]['type']==typ.lower(),'type mismatch '+id_)
          require(objects[id_]['status']!='excluded_in_source','excluded object marker '+id_)
          markers.append((page,i,ordinal,mode,typ,id_))
      expected=[(x['page'],x['document_line'],x['page_marker_ordinal'],x['marker_mode'],x['object_type'],x['object_id']) for x in I['document_markers']]
      require(markers==expected,'document marker index mismatch')
      require(len(markers)==354,'marker count')
      require(len(I['table_id_aliases'])==59,'alias count')
      for id_,t in tables.items():require(I['table_id_aliases'][t['table']['id']]==id_,'alias '+id_)
      edges=[]
      for id_,o in objects.items():
        for ch in o.get('nested_objects',[]):require(objects[ch]['nested_in']==id_,'nested '+id_);edges.append((id_,ch))
        if o.get('nested_in'):require(id_ in objects[o['nested_in']]['nested_objects'],'nested reverse '+id_)
      require(len(edges)==4,'nested count')
      for a in I['table_cross_references']:
        s=tables[a['source_object_id']]['table']['rows'][a['row_index']]['cells'][a['cell_index']]['text']
        require(s[a['text_char_start']:a['text_char_end_exclusive']]==a['source_text'],'note anchor mismatch')
        require(objects[a['target_object_id']]['type']==a['target_object_type'].lower(),'note target mismatch')
      blocks=unique(T['text_blocks'],'block_id')
      for a in I['document_markers']:
        if a.get('block_id'):
         b=blocks[a['block_id']];m=MARK.findall(b['text_markdown'])
         j=a['block_marker_ordinal']-1
         require(b['page']==a['page'] and 0<=j<len(m) and m[j]==(a['marker_mode'],a['object_type'],a['object_id']),'block marker '+a['object_id'])
      return {'markers':len(markers),'mode_counts':dict(collections.Counter(m[3] for m in markers)),'aliases':59,'nested_links':4,'note_links':len(I['table_cross_references']),'without_block':sum(not a.get('block_id') for a in I['document_markers'])}
    record('E2E-02',links)
    def text():
      pages=list(map(int,PAGE.findall(doc)));require(pages==list(range(1,104)),'page markers')
      chunks=sorted((root/TX/'chunks').glob('*.md'));require(len(chunks)==28,'chunk count')
      content='\n'.join(p.read_text(encoding='utf-8-sig') for p in chunks)
      require(MARK.findall(content)==MARK.findall(doc),'chunk markers do not match')
      require(len(T['text_blocks'])==1113,'text blocks')
      return {'pages':len(pages),'chunks':len(chunks),'blocks':1113,'chunk_markers':len(MARK.findall(content))}
    record('E2E-03',text)
    def grids():
      cells=0;segments=0;merged=0;differences=[]
      for id_,o in tables.items():
        t=o['table'];require(o['schema']=='tka.table.v3','table schema '+id_);rows=t['rows'];nr,nc=t['row_count'],t['column_count'];require(len(rows)==nr,'row count '+id_)
        occupied=set()
        for r,row in enumerate(rows):
          col=0
          for ci,c in enumerate(row['cells']):
            while (r,col) in occupied:col+=1
            rs=c.get('rowspan',1);cs=c.get('colspan',1);require(isinstance(rs,int) and isinstance(cs,int) and rs>=1 and cs>=1,'invalid span '+id_)
            require(r+rs<=nr and col+cs<=nc,'span outside grid '+id_)
            for rr in range(r,r+rs):
             for cc in range(col,col+cs):
              require((rr,cc) not in occupied,'overlap '+id_);occupied.add((rr,cc))
            if 'row_index' in c:require(c['row_index']==r,'row index '+id_)
            if 'column_start' in c:require(c['column_start']==col,'col index '+id_)
            if 'segments' in c:
             segments+=len(c['segments']);rendered=''.join(s.get('text','') for s in c['segments'])
             if rendered!=c.get('text',''):
              raw=c.get('text','')
              kind='formatted_notation' if id_.endswith('T3_1') and unicodedata.normalize('NFKC',raw).replace('_','')==rendered else 'whitespace_only' if raw.replace(' ','')==rendered.replace(' ','') else 'unexpected'
              differences.append({'id':id_,'row':r,'cell':ci,'text':raw,'segment_text':rendered,'kind':kind})
              require(kind!='unexpected','raw/segment mismatch '+id_+f' {r}/{ci}')
            cells+=1;merged+=rs>1 or cs>1;col+=cs
        require(len(occupied)==nr*nc,'grid holes '+id_)
      return {'tables':len(tables),'cells':cells,'segments':segments,'merged_cells':merged,'raw_segment_disagreements':differences}
    record('E2E-04',grids)
    def images():
      for o in figs.values():png(root/o['file'],(o['width_px'],o['height_px']),o['sha256'])
      groups=tables['STO-CKTI-10.002-2007-T3_2']['table']['symbol_assets']
      for o in groups:png(root/o['file'],(o['width'],o['height']),o['sha256'])
      return {'figure_pngs':len(figs),'symbol_pngs':len(groups),'hash_crc_dimensions':'verified'}
    record('E2E-05',images)
    def math():
      require(len(f['formulas'])==13 and len(f['normative_relations'])==35,'registry count')
      for id_,x in formulas.items():
        require(id_ in objects,'formula missing '+id_)
        require(objects[id_]['expression_original']==x['expression_original'],'expression mismatch '+id_)
        require(bool(x.get('expression_original')),'empty expression '+id_)
        require(objects[id_]['type']==('formula' if id_.startswith('formula:') else 'relation'),'formula type '+id_)
      return {'formulas':13,'relations':35,'original_expressions_equal':48,'latex_rendering':'NOT_TESTED'}
    record('E2E-06-data',math)
    def symbols():
      require(len(unique(dictionary['symbols']))==50,'base dictionary count')
      require(len(unique(ext['symbols']))==86,'extension count')
      require(len(unique(occ['occurrences']))==215,'occurrence count')
      matched=[]
      for x in ext['symbols']:
        for a in x.get('matches',[]):
          c=tables[a['table_id']]['table']['rows'][a['row_index']]['cells'][a['cell_index']]
          require(c['text']==a['raw_cell_text'],'raw match '+x['id'])
          for off in a['match_offsets']:
            u=a['rendered_cell_text'].encode('utf-16-le');needle=x['notation'].encode('utf-16-le')
            require(u[off*2:off*2+len(needle)]==needle,'UTF16 offset '+x['id'])
          matched.append((x['id'],a['table_id'],a['row_index'],a['cell_index']))
      required=[]
      for o in occ['occurrences']:
        require(o['source_object_id'] in objects,'occurrence source '+o['id'])
        if o['source_object_type']=='table':
          required.append((o['candidate_id'],o['table_id'],o['row_index'],o['cell_index']))
      require(collections.Counter(matched)==collections.Counter(required),'table occurrence correspondence')
      require(len(matched)==140,'table localizers count')
      return {'dictionary':50,'extension':86,'occurrences':215,'exact_locators':len(matched)}
    record('E2E-07-data',symbols)
    def external():
      verify_external(root)
      return {'entities':137,'occurrences':358,'edges':369}
    record('E2E-11-data',external)
    return R

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',default='.');p.add_argument('--json',help='write report to this path');a=p.parse_args()
    try: r=run(a.root)
    except Exception as e:r=[{'id':'LOAD','status':'FAIL','detail':str(e)}]
    if a.json:Path(a.json).write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for x in r:print(x['status'],x['id'],json.dumps(x['detail'],ensure_ascii=False))
    return int(any(x['status']=='FAIL' for x in r))
if __name__=='__main__':sys.exit(main())
