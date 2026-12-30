"""Loopback-only Doxy Core, no external browser resources, no arbitrary file serving."""
import argparse, html, hmac, json, os, secrets, sys, threading, time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import core,review
MAX_BODY=16*1024*1024
class App:
    def __init__(self,ntd,store):
        self.ntd=ntd;self.store=store;self.token=secrets.token_urlsafe(32);self.admin=secrets.token_urlsafe(32)
        self.model_file=store.root/"model.json";self.reviews=review.ReviewStore(store.root)
    def config(self):
        if not self.model_file.exists():return {"model":None}
        return core.json_read(self.model_file)
    def action(self,path,data):
        n=self.ntd;s=self.store
        if path=="/api/review-profiles":return review.profiles()
        if path=="/api/review-create":return self.reviews.create(review.analyze(n,data))
        if path=="/api/review-list":return {"reviews":self.reviews.list()}
        if path=="/api/review-get":return self.reviews.get(data.get("id"))
        if path=="/api/review-update":return self.reviews.update(data)
        if path=="/api/review-manual":return self.reviews.manual(data)
        if path=="/api/review-link":return self.reviews.link(n,data)
        if path=="/api/review-export":return review.export(self.reviews.get(data.get("id")),data.get("format"))
        if path=="/api/status":return {"integration":n.preflight(),"model":self.config(),"warning":core.WARNING}
        if path=="/api/search":return {"sources":n.search(data.get("query",""),data.get("limit",6)),"warning":core.WARNING}
        if path=="/api/evidence":return n.evidence(data.get("layer"),data.get("entry_id"),data.get("generation"))
        if path=="/api/consult":return core.consult(n,data.get("question",""),data.get("query",""),self.config().get("model") if data.get("use_ai") is True else None)
        if path=="/api/check":return core.check_document(n,data.get("text",""),data.get("filename"),data.get("data"),data.get("query",""))
        if path=="/api/draft":return core.make_draft(data.get("kind"),data.get("title",""),data.get("recipient",""),data.get("purpose",""),data.get("observations",""),data.get("steps",""))
        if path=="/api/save-draft":return s.save_draft(data.get("title",""),data.get("text",""))
        if path=="/api/draft-list":return {"drafts":s.drafts()}
        if path=="/api/get-draft":return s.draft(data.get("id",""))
        if path=="/api/tasks":return {"tasks":s.tasks()}
        if path=="/api/task-save":return s.task(data)
        if path=="/api/model":
            model=data.get("model")
            digest=n.local_model(model) if model else None
            value={"model":model or None,"digest":digest,"provider":"ollama_local_only"}
            core.json_write(self.model_file,value);return value
        raise KeyError("Маршрут не найден")
class Handler(BaseHTTPRequestHandler):
    server_version="DoxyCore/0.2"
    def log_message(self,*a):pass
    def host_ok(self):
        return self.headers.get("Host","") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")
    def send(self,status,data,mime="application/json; charset=utf-8"):
        if isinstance(data,dict):data=json.dumps(data,ensure_ascii=False).encode("utf-8")
        elif isinstance(data,str):data=data.encode("utf-8")
        self.send_response(status);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.send_header("X-Frame-Options","DENY");self.send_header("Referrer-Policy","no-referrer");self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'");self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if not self.host_ok():return self.send(403,{"error":"Недопустимый Host"})
        path=urlsplit(self.path).path
        if path=="/health":return self.send(200,{"app":"Doxy Core","version":core.VERSION,"state":"running","pid":os.getpid()})
        assets={"/":("index.html","text/html; charset=utf-8"),"/style.css":("style.css","text/css; charset=utf-8"),"/app.js":("app.js","application/javascript; charset=utf-8")}
        if path not in assets:return self.send(404,{"error":"Not found"})
        name,mime=assets[path];data=(Path(__file__).parent/name).read_text(encoding="utf-8")
        if path=="/":data=data.replace("__CSRF_TOKEN__",html.escape(self.server.app.token,quote=True))
        self.send(200,data,mime)
    def reject_post(self,status,error):
        # Windows may reset a socket closed with unread inbound POST data.
        # Consume only bounded, normally framed bodies, without parsing or
        # dispatching unauthorized requests. Do not wait for Expect: 100-continue.
        self.close_connection=True
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if len(lengths)==1 and not self.headers.get("Transfer-Encoding") and not self.headers.get("Expect"):
                remaining=int(lengths[0])
                if 0<remaining<=MAX_BODY:
                    deadline=time.monotonic()+3
                    while remaining:
                        budget=deadline-time.monotonic()
                        if budget<=0:break
                        self.connection.settimeout(budget)
                        n=len(self.rfile.read1(min(remaining,65536)))
                        if not n:break
                        remaining-=n
        except (ValueError,OSError):pass
        self.send(status,{"error":error})
    def do_POST(self):
        if not self.host_ok():return self.reject_post(403,"Недопустимый Host")
        path=urlsplit(self.path).path;app=self.server.app
        if path=="/admin/stop":
            if not hmac.compare_digest(self.headers.get("X-Doxy-Admin",""),app.admin):return self.reject_post(403,"Forbidden")
            self.send(200,{"state":"stopping"});threading.Thread(target=self.server.shutdown,daemon=True).start();return
        origin=self.headers.get("Origin")
        if origin and origin!=f"http://{self.headers.get('Host')}":return self.reject_post(403,"Недопустимый origin")
        if not hmac.compare_digest(self.headers.get("X-Doxy-Token",""),app.token):return self.reject_post(403,"Неверный токен локальной сессии")
        if self.headers.get("Content-Type","").split(";")[0]!="application/json":return self.reject_post(415,"Требуется JSON")
        try:
            length=int(self.headers.get("Content-Length","0"));core.require(0<length<=MAX_BODY,"Объём запроса превышен")
            self.connection.settimeout(20);raw=self.rfile.read(length);core.require(len(raw)==length,"Неполный запрос")
            data=json.loads(raw);core.require(isinstance(data,dict),"Требуется объект")
            result=app.action(path,data);self.send(200,result)
        except KeyError:self.send(404,{"error":"Запись или маршрут не найден"})
        except (ValueError,TypeError) as e:self.send(400,{"error":str(e)[:400]})
        except Exception as e:self.send(503,{"error":"Операция недоступна: "+type(e).__name__+": "+str(e)[:300]})
def create_server(app,port):
    s=ThreadingHTTPServer(("127.0.0.1",port),Handler);s.app=app;return s
def main():
    p=argparse.ArgumentParser();p.add_argument("--ntd",type=Path,required=True);p.add_argument("--repo",type=Path,required=True);p.add_argument("--work",type=Path,required=True);p.add_argument("--port",type=int,default=8765);p.add_argument("--launch-id",default="manual")
    a=p.parse_args();core.require(1024<=a.port<=65535,"Invalid port")
    core.check_paths(a.ntd,a.repo,a.work)
    n=core.NTD(a.ntd,a.repo);pre=n.preflight();s=core.Store(a.work);app=App(n,s)
    with create_server(app,a.port) as httpd:
        status=s.root/"service.json";core.json_write(status,{"app":"Doxy Core","version":core.VERSION,"port":httpd.server_port,"pid":os.getpid(),"state":"running","launch_id":a.launch_id,"admin_token":app.admin})
        try:httpd.serve_forever()
        finally:
            # no credentials persist after shutdown
            core.json_write(status,{"app":"Doxy Core","version":core.VERSION,"state":"stopped"})
if __name__=="__main__":main()
