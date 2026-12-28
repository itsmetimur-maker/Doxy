#!/usr/bin/env python3
"""Run real Chromium/Edge UI checks against a local Doxy checkout. Requires playwright."""
import argparse, json, os, pathlib, shutil, sys, tempfile, threading
from serve_doxy import make_server
from collections import defaultdict
def load(p):return json.loads(pathlib.Path(p).read_text(encoding='utf-8-sig'))
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',default='.');p.add_argument('--json',default='stage8_browser_report.json');p.add_argument('--browser',help='Path to chrome.exe or msedge.exe');a=p.parse_args()
 root=pathlib.Path(a.root).resolve()
 try:from playwright.sync_api import sync_playwright
 except ImportError:sys.exit('Install test dependency: python -m pip install playwright')
 candidates=[a.browser,shutil.which('msedge'),shutil.which('chrome'),shutil.which('chromium')]
 for env in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
  base=os.environ.get(env)
  if base:candidates += [str(pathlib.Path(base)/'Microsoft/Edge/Application/msedge.exe'),str(pathlib.Path(base)/'Google/Chrome/Application/chrome.exe')]
 exe=next((x for x in candidates if x and pathlib.Path(x).is_file()),None)
 report=[];dialogs=[];errors=[]
 def test(id_,fn):
  dialogs.clear();errors.clear()
  try:
   detail=fn()
   if errors:raise AssertionError('; '.join(errors))
   report.append({'test':id_,'status':'PASS','detail':detail,'dialogs':dialogs[:]})
  except Exception as e:report.append({'test':id_,'status':'FAIL','detail':str(e),'dialogs':dialogs[:],'errors':errors[:]})
  print(report[-1]['status'],id_,flush=True)
 with tempfile.TemporaryDirectory() as td,sync_playwright() as pw:
  try:br=pw.chromium.launch(executable_path=exe,headless=True,args=['--no-sandbox'])
  except Exception as e:sys.exit('Browser launch failed. Specify --browser, or run python -m playwright install chromium. '+str(e))
  context=None;page=None
  def dialog(d):dialogs.append(d.message);d.accept()
  def fresh():
   nonlocal context,page
   if context:context.close()
   context=br.new_context(accept_downloads=True)
   context.route('https://cdn.jsdelivr.net/**',lambda r:r.abort())
   page=context.new_page();page.set_default_timeout(10000)
   page.on('dialog',dialog);page.on('pageerror',lambda e:errors.append(str(e)))
  fresh()
  def open_(html):
   page.goto((root/'tools'/html).as_uri());page.wait_for_load_state('domcontentloaded')
  def imp(selector,rel):
   page.locator(selector).set_input_files(str(root/rel))
   # FileReader/Blob.text completes asynchronously; wait for handler's input reset.
   page.wait_for_function('(s)=>document.querySelector(s).value===""',arg=selector)
  def exp(selector):
   try:
    with page.expect_download(timeout=15000) as e:page.locator(selector).click()
    dest=pathlib.Path(td)/'export.json';e.value.save_as(dest);return load(dest)
   except Exception as exc:
    status=page.locator('#ioStatus').inner_text() if page.locator('#ioStatus').count() else 'нет ioStatus'
    raise RuntimeError(f'No completed download; UI status: {status}; {exc}') from exc
  def assert_equal(a,b,msg):
   if a!=b:raise AssertionError(msg)
  def formula():
   open_('Formula_Viewer.html');rel='formulas/formula_registry_changes_1_5.json';d=load(root/rel);imp('#fileInput',rel)
   assert_equal(page.evaluate('JSON.parse(document.getElementById("embedded-data").textContent)'),d,'embedded formula data stale')
   page.locator('[data-type="normative_relations"]').click()
   page.locator('#itemList [data-index]').last.click()
   page.locator('[data-type="formulas"]').click()
   page.locator('#itemList [data-index]').last.click()
   assert_equal(exp('#saveBtn'),d,'navigation/export changed canonical formula JSON')
   if not page.locator('#mathStatus').inner_text():raise AssertionError('missing formula render status')
   return {'formulas':len(d['formulas']),'relations':len(d['normative_relations']),'offline_math_status':page.locator('#mathStatus').inner_text(),'round_trip':'equal'}
  test('E2E-06/08-formula',formula)
  def base():
   open_('Symbol_Registry.html');rel='symbols/symbol_dictionary.json';d=load(root/rel);imp('#fileInput',rel)
   assert_equal(page.evaluate('JSON.parse(document.getElementById("occurrences").textContent)'),load(root/'symbols/symbol_occurrences.json'),'embedded occurrence index stale')
   assert_equal(exp('#exportBtn'),d,'dictionary round-trip changed JSON')
   return {'symbols':len(d['symbols']),'round_trip':'equal'}
  test('E2E-07/08-dictionary',base)
  def extension():
   fresh();open_('Symbol_Registry_with_table_extension_v5.html');rel='symbols/table_scoped_symbol_extension_v7.json';d=load(root/rel);imp('#extensionFileInput',rel)
   assert_equal(page.evaluate('JSON.parse(document.getElementById("tableScopedExtension").textContent)'),d,'embedded extension stale')
   page.locator('[data-tab=tableSymbols]').click()
   page.locator('#tableNoFilter').wait_for(state='visible')
   m=defaultdict(set)
   for x in d['symbols']:
    for match in x.get('matches',[]):m[str(match['table_number'])].add(x['id'])
   for n,ids in sorted(m.items()):
    page.locator('#tableNoFilter').select_option(n)
    actual=set(page.locator('[data-extension-id]').evaluate_all('(es)=>es.map(e=>e.dataset.extensionId)'))
    assert_equal(actual,ids,'incorrect exact symbol candidates in '+n)
   page.locator('#tableNoFilter').select_option('')
   assert_equal(exp('#exportExtensionBtn'),d,'extension round-trip changed JSON')
   return {'tables':len(m),'candidates':len(d['symbols']),'round_trip':'equal'}
  test('E2E-07/08-extension',extension)
  idx=load(root/'text/STO_CKTI_10_002_2007_text_scan_v8/objects_index.json')
  tables=[o['file_path'] for o in idx['objects'] if o['status']=='available_json']
  for rel in tables:
   def table(rel=rel):
    fresh();open_('TKA_Table_Editor.html');d=load(root/rel);imp('#importFile',rel)
    dim=page.locator('#dimensions').inner_text()
    if str(len(d['table']['rows']))+' строк' not in dim or str(d['table']['column_count'])+' столбцов' not in dim:raise AssertionError('render dimensions differ: '+dim)
    assert_equal(exp('#exportJson'),d,'unchanged import/export lost fields')
    return {'dimensions':dim,'round_trip':'equal'}
   test('E2E-04/08-'+rel,table)
  def draft():
   fresh();open_('TKA_Table_Editor.html');rel='tables/T14_05.json';d=load(root/rel);imp('#importFile',rel)
   page.locator('#tableTitle').fill(d['table']['title']+' (тестовый черновик)')
   q=exp('#exportJson')
   if q['table']['id']!=d['table']['id'] or q['provenance']['stage8_draft']['canonical_replacement_allowed'] is not False or q['table']['review']['status']!='not_reviewed':raise AssertionError('draft not protected')
   assert_equal(load(root/rel),d,'original file changed')
   return {'original':'unchanged','draft':'not_reviewed'}
  test('E2E-08-draft-protection',draft)
  def navigation():
   fresh()
   with make_server(root,0) as server:
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    try:
     page.goto(f'http://127.0.0.1:{server.server_port}/tools/Doxy_Navigator.html')
     page.wait_for_function("document.getElementById('status').textContent.includes('Данные загружены')")
     refs=load(root/'references/reference_occurrences.json')['occurrences']
     docs=load(root/'references/document_registry.json')['documents']
     docmap={d['id']:d for d in docs}
     for ref in [next(r for r in refs if 'document' in r['local_anchors']),next(r for r in refs if 'table_cell' in r['local_anchors'])]:
      page.locator('#kind').select_option('external');page.locator('#query').fill(ref['external_document_id'])
      page.locator('#results button').click()
      page.locator('#detail .warning').wait_for()
      if 'not_loaded' not in page.locator('#detail .warning').inner_text() and docmap[ref['external_document_id']]['content_status']=='not_loaded':raise AssertionError('missing unavailable content status')
      page.locator('[data-occurrence="'+ref['id']+'"] button').click()
      page.locator('[data-xref="'+ref['id']+'"]').wait_for()
      page.locator('[data-xref="'+ref['id']+'"]').click()
      page.locator('[data-occurrence="'+ref['id']+'"]').wait_for()
     page.locator('#kind').select_option('figure');page.locator('#query').fill('STO-CKTI-10.002-2007-F5_1');page.locator('#results button').click()
     page.wait_for_function("document.querySelector('#detail img')?.naturalWidth > 0")
     page.locator('#kind').select_option('formula');page.locator('#query').fill('formula:sto-ckti-10-002-2007:9-3-2-01');page.locator('#results button').click();page.locator('#detail .expr').wait_for()
     return {'text_and_table_reference_round_trip':'equal','figure':'loaded','formula':'rendered_as_source_text','external_unavailable':'explicit'}
    finally:server.shutdown();th.join(timeout=3)
  test('E2E-11-navigation',navigation)
  br.close()
 report.append({'test':'E2E-06-online-MathJax','status':'SKIP','detail':'CDN intentionally blocked; online rendering needs a separate manual check'})
 out={'browser':exe or 'Playwright Chromium','tests':report,'summary':{s:sum(r['status']==s for r in report) for s in ('PASS','FAIL','SKIP')}}
 pathlib.Path(a.json).write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(out['summary'],'report:',a.json)
 return int(out['summary']['FAIL']>0)
if __name__=='__main__':sys.exit(main())
