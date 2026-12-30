import base64,io,json,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
import core,server
class Fake:
    def preflight(self):return {"state":"PASS_WITH_REVIEW","normative_release":"blocked"}
    def search(self,q,limit=6):return [] if q=="empty" else [{"ref":"S1","layer":"curated","entry_id":"1","generation":"g","designation":"СТО","edition":"derived","text":"text","label":"clause","locator":"a.md:1","kind":"derived_text"}]
    def evidence(self,*a):return {"locator":"a.md:1","text":"verified text","source_sha256":"a"*64}
    def citations(self,text):return [{"designation":"ГОСТ 1","state":"mentioned_only"}] if "ГОСТ" in text else []
    def local_model(self,name):return "sha256:demo"
    def model_call(self,name,q,sources):return {"observations":[{"text":"проект","refs":["S1"]}],"limitations":"review"},"sha256:demo"
class CoreTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.n=Fake();self.s=core.Store(self.root)
    def tearDown(self):self.tmp.cleanup()
    def test_consult(self):self.assertEqual(core.consult(self.n,"вопрос","слово")["mode"],"evidence_only")
    def test_ai(self):self.assertEqual(core.consult(self.n,"вопрос","слово","model")["mode"],"ai_draft_unverified")
    def test_no_hits(self):self.assertEqual(core.consult(self.n,"вопрос","empty","model")["mode"],"evidence_only")
    def test_bad_ai(self):
        self.n.model_call=lambda *a:({"observations":[{"text":"x","refs":["S99"]}],"limitations":""},"d")
        self.assertIn("model_error",core.consult(self.n,"вопрос","слово","model"))
    def test_check(self):
        r=core.check_document(self.n,"ГОСТ 1 [указать дату] ____");self.assertEqual(r["state"],"review_required");self.assertFalse(r["uploaded_text_retained"]);self.assertGreaterEqual(len(r["findings"]),3)
    def test_txt(self):self.assertEqual(core.extract_upload("a.txt",base64.b64encode("Привет".encode()).decode())[0],"Привет")
    def test_docx(self):
        from docx import Document
        d=Document();d.add_paragraph("Проверка");b=io.BytesIO();d.save(b);self.assertIn("Проверка",core.extract_upload("a.docx",base64.b64encode(b.getvalue()).decode())[0])
    def test_pdf(self):
        import fitz
        with fitz.open() as d:
            p=d.new_page();p.insert_text((30,30),"Test PDF");b=d.tobytes()
        self.assertIn("Test PDF",core.extract_upload("a.pdf",base64.b64encode(b).decode())[0])
    def test_invalid_upload(self):
        for name,data in [("a.exe","YWJj"),("a.txt","!!")]:
            with self.assertRaises(ValueError):core.extract_upload(name,data)
    def test_draft(self):
        for k in ("memo","letter","act","checklist"):
            r=core.make_draft(k,"Тема","","","","Получить\nПроверить");self.assertIn("[указать дату]",r["draft"]);self.assertEqual(len(r["steps"]),2)
    def test_draft_persistence(self):
        id=self.s.save_draft("name","text\n")["id"];self.assertEqual(core.Store(self.root).draft(id)["text"],"text\n")
    def test_task_persistence(self):
        id=self.s.task({"title":"task","due":"2026-12-31"})["id"];self.s.task({"id":id,"title":"task","state":"done"});self.assertEqual(core.Store(self.root).tasks()[0]["state"],"done")
    def test_bad_task(self):
        with self.assertRaises(ValueError):self.s.task({"title":"t","due":"2026-02-31"})
    def test_isolation(self):
        with self.assertRaises(ValueError):core.check_paths(self.root/"ntd",self.root/"repo",self.root/"ntd"/"work")
class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.app=server.App(Fake(),core.Store(self.tmp.name));self.h=server.create_server(self.app,0);self.th=threading.Thread(target=self.h.serve_forever,daemon=True);self.th.start();self.url=f"http://127.0.0.1:{self.h.server_port}"
    def tearDown(self):self.h.shutdown();self.h.server_close();self.th.join();self.tmp.cleanup()
    def req(self,path,body=None,token=True,headers=None):
        h=dict(headers or {})
        if body is not None:h.update({"Content-Type":"application/json"});h.update({"X-Doxy-Token":self.app.token} if token else {})
        r=urllib.request.Request(self.url+path,data=json.dumps(body).encode() if body is not None else None,headers=h)
        try:
            with urllib.request.urlopen(r,timeout=5) as res:return res.status,res.read()
        except urllib.error.HTTPError as e:return e.code,e.read()
    def test_routes(self):
        self.assertEqual(self.req("/health")[0],200);self.assertIn(self.app.token.encode(),self.req("/")[1]);self.assertEqual(self.req("/app.js")[0],200);self.assertEqual(self.req("/.git/config")[0],404)
    def test_token_host_origin(self):
        self.assertEqual(self.req("/api/status",{},False)[0],403);self.assertEqual(self.req("/health",headers={"Host":"evil.example"})[0],403);self.assertEqual(self.req("/api/status",{},headers={"Origin":"http://evil.example"})[0],403)
    def test_workflow(self):
        for path,body in [("status",{}),("consult",{"question":"Q","query":"q"}),("check",{"text":"ГОСТ"}),("draft",{"kind":"memo"}),("save-draft",{"title":"t","text":"x"}),("draft-list",{}),("task-save",{"title":"t"}),("tasks",{}),("model",{"model":None})]:
            with self.subTest(path=path):self.assertEqual(self.req("/api/"+path,body)[0],200)
    def test_rejected_post_body(self):
        # No auth bypass or side effects, including a large bounded request.
        payload={"title":"not saved","text":"x"*100000}
        for _ in range(5):
            self.assertEqual(self.req("/api/save-draft",payload,False)[0],403)
        self.assertEqual(self.req("/api/save-draft",payload,headers={"Origin":"http://evil.example"})[0],403)
        self.assertEqual(self.app.store.drafts(),[])
    def test_stop_secret(self):self.assertEqual(self.req("/admin/stop",{},False)[0],403)
if __name__=="__main__":unittest.main(verbosity=2)
