#!/usr/bin/env python3
"""Read-only loopback server for Doxy's canonical data and navigator."""
import argparse, http.server, pathlib, urllib.parse
from functools import partial
class DoxyHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self,*args,directory,**kw):
        self.root=pathlib.Path(directory).resolve()
        super().__init__(*args,directory=str(self.root),**kw)
    def allowed(self):
        p=urllib.parse.unquote(urllib.parse.urlsplit(self.path).path).lstrip('/')
        if not p or any(i.startswith('.') or i=='' for i in p.split('/')) or '\\' in p:return False
        path=(self.root/p).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():return False
        if p in ('tools/Doxy_Navigator.html','tools/doxy_navigation.js'):return True
        return p.split('/')[0] in ('text','tables','figures','formulas','symbols','references') and path.suffix.lower() in ('.json','.md','.png') and not any('backup' in i.lower() for i in p.split('/'))
    def do_GET(self):
        if self.path=='/':
            self.send_response(302);self.send_header('Location','/tools/Doxy_Navigator.html');self.end_headers();return
        if not self.allowed():self.send_error(404);return
        super().do_GET()
    def do_HEAD(self):
        if not self.allowed():self.send_error(404);return
        super().do_HEAD()
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        super().end_headers()
def make_server(root,port=8765):
    root=pathlib.Path(root).resolve()
    if not (root/'tools/Doxy_Navigator.html').is_file():raise ValueError('Navigator not found in '+str(root))
    return http.server.ThreadingHTTPServer(('127.0.0.1',port),partial(DoxyHandler,directory=root))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',default='.');p.add_argument('--port',type=int,default=8765);a=p.parse_args()
    with make_server(a.root,a.port) as s:
        print(f'Open http://127.0.0.1:{s.server_port}/tools/Doxy_Navigator.html',flush=True)
        try:s.serve_forever()
        except KeyboardInterrupt:pass
