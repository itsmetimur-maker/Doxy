#!/usr/bin/env python3
"""Repeatable technical acceptance; never certifies official validity."""
import argparse, collections, hashlib, json, os, shutil, subprocess, sys, threading
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
p=argparse.ArgumentParser()
p.add_argument('--root',default='.')
p.add_argument('--source-dir',type=Path,help='Directory containing the five supplied PDFs (optional)')
p.add_argument('--browser',help='auto or absolute Chrome/Edge/Chromium executable path (requires Python Playwright)')
p.add_argument('--json',type=Path,help='Optional output report outside repository')
a=p.parse_args();root=Path(a.root).resolve()
os.environ['PYTHONDONTWRITEBYTECODE']='1';sys.dont_write_bytecode=True
results=[]
def read(p):return json.loads((root/p).read_text(encoding='utf-8-sig'))
def sha(b):return hashlib.sha256(b).hexdigest()
def ck(v,m):
 if not v:raise ValueError(m)
def run(name,fn):
 try:
  detail=fn();results.append({'id':name,'status':'PASS','detail':detail});print('PASS',name)
 except Exception as e:
  results.append({'id':name,'status':'FAIL','detail':str(e)});print('FAIL',name,str(e))
def skip(name,reason):
 results.append({'id':name,'status':'SKIP','detail':reason});print('SKIP',name,reason)
def cmd(*args):
 r=subprocess.run(list(args),cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180,env=dict(os.environ,PYTHONIOENCODING='utf-8'))
 ck(r.returncode==0,r.stdout+'\n'+r.stderr)
 return r.stdout.strip()
def baseline():
 m=read('reports/STAGE9_7_BASELINE.json');ck(m['schema']=='ntd.stage97.baseline.v1','baseline schema')
 files=m['files'];ck(len(files)==len({x['path'] for x in files})==m['file_count'],'file list')
 for x in files:
  f=(root/x['path']).resolve();ck(f.is_relative_to(root) and f.is_file(),'missing/unsafe '+x['path'])
  b=f.read_bytes();ck(sha(b) in x['accepted_sha256'],'hash mismatch '+x['path'])
 return f"{len(files)} working files, exact or approved LF/CRLF"
def actions():
 s=read('references/normative_status_registry.json');r=read('references/document_registry.json');am=read('references/amendment_06.json');q=read('references/normative_release_actions.json')
 hist={x['id']:x for x in r['documents']};ex={x['id']:x for x in am['external_documents']};reg={x['document_id']:x for x in s['documents']}
 xs=q['actions'];ck(len(xs)==len({x['document_id'] for x in xs})==140,'action coverage')
 ck({x['document_id'] for x in xs}==set(hist)|set(ex),'entity coverage')
 for x in xs:
  i=x['document_id']
  if i in hist:
   expected=hist[i]['occurrence_ids']+[o['id'] for o in am['reference_occurrences'] if o['external_document_id']==i];ck(x['status_for_examined_edition']==reg[i]['status_for_examined_edition'],'status projection '+i)
  else:
   expected=[o['id'] for o in am['reference_occurrences'] if o['external_document_id']==i]
   ck(x['status_for_examined_edition']==('active' if ex[i]['status']=='active_on_2026-12-29' else 'not_verified'),'amendment status projection')
  ck(x['occurrence_ids']==expected and x['applicability_to_source_requirements']=='not_assessed' and x['action'],'action identity '+i)
 ck(sum(len(x['occurrence_ids']) for x in xs)==q['occurrence_count']==363,'all references')
 ck(dict(collections.Counter(x['status_for_examined_edition'] for x in xs))==q['status_counts']==s['stage9_7']['status_counts_for_examined_editions'],'status counts')
 ck(dict(collections.Counter(x['action'] for x in xs))==q['action_counts'],'action counts')
 ck(s['release_gate']['state']==q['gate']==s['stage9_7']['normative_release']=='blocked','normative gate')
 return '140 actions, 363 occurrences; blocked normative gate'
def pdfs():
 expected=read('reports/STAGE9_7_ACCEPTANCE.json')['sources'];d=a.source_dir.resolve()
 ck(d.is_dir(),'source directory does not exist')
 matches={sha(x.read_bytes()) for x in d.glob('*.pdf')}
 for x in expected:ck(x['sha256'] in matches,'source not found by hash: '+x['filename'])
 return '5 supplied PDFs verified'
def http():
 from serve_doxy import make_server
 tx='text/STO_CKTI_10_002_2007_text_scan_v8/'
 files=['tools/Doxy_Navigator.html','tools/doxy_navigation.js','references/amendment_06.json','references/normative_status_registry.json','references/normative_status_stage96.json','references/normative_release_actions.json',tx+'edition_changes_1_6.json',tx+'document_changes_1_6.md','figures/F5_1.png','tables/T03_01.json']
 with make_server(root,0) as s:
  t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{s.server_port}/'
  try:
   for x in files:
    with urlopen(url+x,timeout=10) as r:ck(r.status==200 and r.read()==(root/x).read_bytes() and r.headers.get('Cache-Control')=='no-store','HTTP mismatch '+x)
   with urlopen(url,timeout=10) as r:ck(r.geturl().endswith('/tools/Doxy_Navigator.html'),'root redirect')
   for req in [Request(url+'.git/config'),Request(url+'%2e%2e/README.md'),Request(url+'reports/STAGE9_7_ACCEPTANCE.json'),Request(url+'references/amendment_06.json',data=b'{}',method='POST')]:
    try:
     with urlopen(req,timeout=10) as r:raise ValueError('unexpected HTTP access '+req.full_url)
    except HTTPError as e:ck(e.code in (404,501),'unexpected denial '+str(e.code))
  finally:s.shutdown();t.join(timeout=3)
 return '10 resources byte-equal, redirect and 4 deny cases'
run('baseline',baseline)
run('release_actions',actions)
for name,script in [('edition_1_6','verify_edition_1_6.py'),('normative_status','verify_normative_status.py'),('external_references','verify_external_references.py'),('stage96','verify_stage96.py'),('stage8_static','verify_stage8.py'),('stage8_negative','test_stage8_negative.py')]:
 run(name,lambda script=script:cmd(sys.executable,str(root/'tools'/script),'--root',str(root)))
run('navigator_node',lambda:cmd('node',str(root/'tools/test_doxy_navigation.js'),str(root)))
run('http_read_only',http)
if a.source_dir:run('provided_pdfs',pdfs)
else:skip('provided_pdfs','--source-dir not provided; preparation-time hashes recorded separately')
def browser():
 exe=a.browser
 if exe=='auto':
  candidates=[shutil.which(x) for x in ('chrome','google-chrome','chromium','msedge')]
  for k in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA'):
   if os.environ.get(k):
    for sub in ('Google/Chrome/Application/chrome.exe','Microsoft/Edge/Application/msedge.exe'):candidates.append(str(Path(os.environ[k])/sub))
  exe=next((x for x in candidates if x and Path(x).is_file()),None)
  ck(exe,'Chrome/Edge/Chromium not found; supply --browser path')
 return cmd(sys.executable,str(root/'tools/test_stage95_browser.py'),'--root',str(root),'--browser',exe)
if a.browser:run('browser_1_6',browser)
else:skip('browser_1_6','not requested; use --browser auto with Python Playwright')
summary=dict(collections.Counter(x['status'] for x in results))
report={'schema':'ntd.stage97.local_test.v1','baseline_commit':read('reports/STAGE9_7_BASELINE.json')['base_commit'],'summary':summary,'tests':results,'normative_release':'blocked','browser_verified':any(x['id']=='browser_1_6' and x['status']=='PASS' for x in results)}
if a.json:
 dest=a.json.resolve();ck(not dest.is_relative_to(root),'save report outside repository')
 dest.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('SUMMARY',json.dumps(summary,ensure_ascii=False),'NORMATIVE_RELEASE=blocked')
sys.exit(1 if summary.get('FAIL') else 0)
