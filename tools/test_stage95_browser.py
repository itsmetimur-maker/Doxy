"""Optional Chromium/Playwright acceptance of the 1–6 navigator."""
import argparse, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from serve_doxy import make_server
p=argparse.ArgumentParser();p.add_argument('--root',default='.');p.add_argument('--browser',help='Path to Chromium executable, e.g. /usr/bin/chromium')
a=p.parse_args()
with make_server(Path(a.root),0) as server:
 t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(headless=True,**({'executable_path':a.browser} if a.browser else {}))
   page=br.new_page(); errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(f'http://127.0.0.1:{server.server_port}/tools/Doxy_Navigator.html')
   page.wait_for_function("document.getElementById('status').textContent.includes('Данные загружены')")
   assert '1–6' in page.locator('#revision-status').inner_text()
   def search(kind,q):
    page.locator('#kind').select_option(kind);page.locator('#query').fill(q)
   def result(i):page.locator(f'#results [data-id="{i}"]').click()
   page.locator('#amendment').click()
   assert page.locator('#page').input_value()=='67'
   assert page.locator('[data-amendment]').count()==4
   assert 'Вероятно, ошибка оригинала' in page.locator('[data-amendment="am6:p:2"]').inner_text()
   page.locator('[data-xref="am6:ref:4"]').click()
   assert 'ГОСТ ISO 17636-2-2017' in page.locator('#detail h2').inner_text()
   assert page.locator('[data-occurrence="am6:ref:1"]').count()==1
   assert page.locator('[data-occurrence="am6:ref:4"]').count()==1
   page.locator('[data-occurrence="am6:ref:1"] button').click()
   assert page.locator('#page').input_value()=='5'
   assert page.locator('[data-amendment="am6:p:1"]').count()==1
   page.locator('#back').click()
   assert 'ГОСТ ISO 17636-2-2017' in page.locator('#detail h2').inner_text()
   page.locator('[data-occurrence="am6:ref:4"] button').click()
   assert page.locator('#page').input_value()=='67'
   page.locator('[data-am-symbol="am6:sym:SR_B"]').click()
   assert page.locator('#detail h2').inner_text()=='SR_B'
   page.get_by_role('button',name='Открыть текст',exact=True).click()
   assert page.locator('[data-amendment="am6:p:3"]').count()==1
   page.locator('[data-xref="am6:ref:3"]').click()
   assert page.locator('[data-occurrence]').count()==3
   search('symbol','SNR_N');result('am6:sym:SNR_N')
   assert page.locator('#detail h2').inner_text()=='SNR_N'
   search('amendment','аттестованной');result('am6:p:4')
   assert page.locator('[data-amendment="am6:p:4"]').count()==1
   page.locator('[data-xref="am6:ref:5"]').click()
   assert page.locator('#detail h2').inner_text()=='СДАНК-01-2020'
   search('external','приказ Ростехнадзора № 468');result('am6:ext:rtn-468-2018')
   assert '2018-10-27' in page.locator('#detail').inner_text() and '2018-09-27' in page.locator('#detail').inner_text()
   # Regression: one historical text and one table reference.
   import json
   refs=json.loads((Path(a.root)/'references/reference_occurrences.json').read_text(encoding='utf-8-sig'))['occurrences']
   for r in [next(r for r in refs if 'document' in r['local_anchors']),next(r for r in refs if 'table_cell' in r['local_anchors'])]:
    search('external',r['external_document_id']);result(r['external_document_id'])
    page.locator(f'[data-occurrence="{r["id"]}"] button').click()
    page.locator(f'[data-xref="{r["id"]}"]').click()
    assert page.locator(f'[data-occurrence="{r["id"]}"]').count()==1
   assert not errors,errors
   print('PASS: browser 1–6 banner, source labels, text search, external & symbol round trips, shared ГОСТ identity, date provenance, historical text/table regression')
   br.close()
 finally:server.shutdown();t.join(timeout=3)
