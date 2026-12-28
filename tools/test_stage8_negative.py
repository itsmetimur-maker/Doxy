#!/usr/bin/env python3
"""Inject faults only into a disposable local clone and assert that the verifier rejects them."""
import argparse, json, shutil, tempfile, subprocess, sys
from pathlib import Path
from verify_stage8 import TX
def run(root):
    root=Path(root).resolve();verifier=root/'tools/verify_stage8.py'
    def invoke(base,out):return subprocess.run([sys.executable,str(verifier),'--root',str(base),'--json',str(out)],capture_output=True,text=True)
    tests=[]
    with tempfile.TemporaryDirectory() as d:
      tmp=Path(d)/'copy';shutil.copytree(root,tmp,ignore=shutil.ignore_patterns('.git','*.backup*','contact_sheets','__pycache__'))
      report=Path(d)/'test.json';r=invoke(tmp,report)
      if r.returncode:raise RuntimeError('Baseline must pass first: '+r.stdout+r.stderr)
      a=report.read_bytes();r=invoke(tmp,report);assert r.returncode==0 and a==report.read_bytes(),'non-deterministic report'
      tests.append('repeatability')
      def mutate(rel,operation,expected):
        file=tmp/rel;b=file.read_bytes()
        try:
          operation(file);r=invoke(tmp,report);result=json.loads(report.read_text(encoding='utf-8'))
          if r.returncode==0 or not any(x['status']=='FAIL' and expected in x['detail'] for x in result):raise RuntimeError('Not detected: '+rel+' '+str(result))
          tests.append(rel+' : '+expected)
        finally:file.write_bytes(b)
      def json_mutate(p,fn):
        q=json.loads(p.read_text(encoding='utf-8-sig'));fn(q);p.write_text(json.dumps(q,ensure_ascii=False),encoding='utf-8')
      mutate('figures/F5_1.png',lambda p:p.unlink(),'missing')
      mutate('figures/F5_1.png',lambda p:p.write_bytes(p.read_bytes()+b'BROKEN'),'hash mismatch')
      rel=TX+'/objects_index.json'
      mutate(rel,lambda p:json_mutate(p,lambda q:q['objects'].append(q['objects'][0])),'duplicate')
      mutate(TX+'/document.md',lambda p:p.write_text(p.read_text(encoding='utf-8-sig').replace('[[OBJECT_REF:TABLE:STO-CKTI-10.002-2007-T3_1]]','[[OBJECT_REF:TABLE:UNKNOWN-ID]]',1),encoding='utf-8'),'unknown ID')
      mutate(TX+'/document.md',lambda p:p.write_text(p.read_text(encoding='utf-8-sig').replace('[[OBJECT_REF:TABLE:STO-CKTI-10.002-2007-T3_1]]','[[OBJECT_REF:FIGURE:STO-CKTI-10.002-2007-T3_1]]',1),encoding='utf-8'),'type mismatch')
      mutate('references/reference_occurrences.json',lambda p:p.write_text('{BAD',encoding='utf-8'),'Expecting property name')
      # Corrupt source line without changing the markers. External reference integrity must detect it.
      mutate(TX+'/document.md',lambda p:p.write_text(p.read_text(encoding='utf-8-sig').replace('N 263','N 264',1),encoding='utf-8'),'context changed')
      mutate('tables/T03_01.json',lambda p:json_mutate(p,lambda q:q['table'].__setitem__('row_count',0)),'row count')
    return tests
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',default='.');a=p.parse_args()
    for x in run(a.root):print('PASS',x)
