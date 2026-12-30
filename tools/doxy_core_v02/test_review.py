import base64,io,json,re,tempfile,unittest,hashlib
from pathlib import Path
import core,review,server,backup_core
import test_core
from test_core import Fake
class NTD(Fake):
    designation_pattern=re.compile(r"ГОСТ\s+\d+(?:-\d+)?|ТР ТС \d+/\d+")
    def canonical_designation(self,t):return t
    def citations(self,text):
        return [{"designation":m,"state":"loaded_candidate" if m.startswith("ТР") else "mentioned_only","official_status":"not_verified"} for m in set(self.designation_pattern.findall(text))]
    def evidence(self,layer,entry,generation):
        if entry!="1" or generation!="g":raise ValueError("Invalid source")
        return {"locator":"file.json#/one","text":"Source text","source_sha256":"a"*64,"designation":"ГОСТ 1","kind":"clause","edition":"candidate","normative_release":"blocked"}
def encoded(raw):return base64.b64encode(raw).decode()
class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.n=NTD();self.store=review.ReviewStore(self.root)
    def tearDown(self):self.tmp.cleanup()
    def create(self,**kw):
        return self.store.create(review.analyze(self.n,{"profile":"ndt","text":"\nПротокол №42\nГОСТ 1 [указать дату]\nТР ТС 032/2013\n31.02.2026\n29.12.2026\nВИК","title":"Проверка",**kw}))
    def test_profiles(self):
        self.assertEqual(len(review.profiles()["profiles"]),5)
        for p in review.PROFILES:self.assertEqual(self.create(profile=p)["profile"],p)
    def test_coordinates(self):
        case=self.create();f=next(f for f in case["findings"] if f["rule"]=="placeholder")
        self.assertEqual(f["anchor"]["coordinate"],"Строка 3");self.assertEqual(f["anchor"]["start"],8);self.assertEqual(f["anchor"]["matched"],"[указать дату]")
        self.assertFalse(case["original_retained"]);self.assertEqual(case["normative_release"],"blocked")
    def test_exact_hash(self):
        case=self.create(text="  строка\r\n")
        self.assertEqual(case["source"]["sha256"],hashlib.sha256("  строка\r\n".encode()).hexdigest())
    def test_dates(self):
        c=self.create();self.assertEqual(next(f for f in c["findings"] if f["rule"]=="invalid_date")["anchor"]["coordinate"],"Строка 5");self.assertEqual(next(f for f in c["findings"] if f["rule"]=="date")["anchor"]["coordinate"],"Строка 6")
    def test_references(self):
        c=self.create();r=[f for f in c["findings"] if f["outcome"]=="reference"];self.assertEqual(len(r),2);self.assertEqual(r[1]["reference"]["state"],"loaded_candidate")
    def test_custom_literal(self):
        c=self.create(custom="Скобки | [указать дату]");self.assertEqual(next(f for f in c["findings"] if f["rule"]=="custom_1")["outcome"],"keyword_found")
        with self.assertRaises(ValueError):self.create(custom="invalid")
    def test_docx_table(self):
        from docx import Document
        d=Document();d.add_paragraph("ГОСТ 1");d.add_table(1,2).cell(0,1).text="TODO";d.add_paragraph("ВИК");b=io.BytesIO();d.save(b)
        c=self.create(text="",filename="test.docx",data=encoded(b.getvalue()));a=next(f["anchor"] for f in c["findings"] if f["rule"]=="placeholder")
        self.assertIn("Таблица 1, строка 1, ячейка 2",a["coordinate"])
    def test_pdf_pages(self):
        import fitz
        with fitz.open() as d:
            d.new_page();p=d.new_page();p.insert_text((50,50),"TODO");raw=d.tobytes()
        c=self.create(text="",filename="test.pdf",data=encoded(raw));self.assertIn("Стр. 2",next(f["anchor"]["coordinate"] for f in c["findings"] if f["rule"]=="placeholder"));self.assertTrue(any("Стр. 1" in w for w in c["warnings"]))
    def test_bad_inputs(self):
        for kw in [{"profile":"bad"},{"text":""},{"text":"x","filename":"x.txt","data":"eA=="},{"text":"","filename":"x.exe","data":"eA=="}]:
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.create(**kw)
    def test_update_history(self):
        c=self.create();f=c["findings"][0];d={"id":c["id"],"revision":1,"finding_id":f["id"],"status":"confirmed","note":"Проверено вручную"}
        c2=self.store.update(d);self.assertEqual(c2["revision"],2);self.assertEqual(c2["events"][0]["before"]["status"],"pending")
        with self.assertRaises(ValueError):self.store.update(d)
        self.assertEqual(review.ReviewStore(self.root).get(c["id"]),c2)
    def test_reason_required(self):
        c=self.create()
        with self.assertRaises(ValueError):self.store.update({"id":c["id"],"revision":1,"finding_id":"F001","status":"resolved","note":""})
    def test_manual(self):
        c=self.create();c=self.store.manual({"id":c["id"],"revision":1,"title":"Ручная проверка","detail":"Проверить","coordinate":"стр. 4"});self.assertTrue(c["findings"][-1]["anchor"]["manual"]);self.assertEqual(c["events"][-1]["action"],"manual")
    def test_links_validation(self):
        c=self.create();d={"id":c["id"],"revision":1,"finding_id":"F001","layer":"curated","entry_id":"1","generation":"g"};c=self.store.link(self.n,d);self.assertEqual(c["findings"][0]["links"][0]["source_sha256"],"a"*64)
        with self.assertRaises(ValueError):self.store.link(self.n,{**d,"revision":2})
        with self.assertRaises(ValueError):self.store.link(self.n,{**d,"revision":2,"entry_id":"bad"})
        self.assertEqual(self.store.get(c["id"])["revision"],2)
    def test_export(self):
        from docx import Document
        c=self.create()
        for fmt in ["md","docx","json"]:
            e=review.export(c,fmt);raw=base64.b64decode(e["base64"]);self.assertEqual(hashlib.sha256(raw).hexdigest(),e["sha256"])
            if fmt=="docx":self.assertIn("ПРОЕКТ",Document(io.BytesIO(raw)).paragraphs[0].text)
            elif fmt=="json":self.assertEqual(json.loads(raw),c)
            else:self.assertIn("Нормативный допуск",raw.decode())
    def test_legacy_db(self):
        s=core.Store(self.root);i=s.task({"title":"prior"})["id"];d=s.save_draft("old","old\n")["id"];digest=hashlib.sha256(s.db.read_bytes()).hexdigest()
        self.create();self.assertEqual(hashlib.sha256(s.db.read_bytes()).hexdigest(),digest);self.assertEqual(s.tasks()[0]["id"],i);self.assertEqual(s.draft(d)["text"],"old\n")
    def test_backup(self):
        import sqlite3
        s=core.Store(self.root);i=s.task({"title":"prior"})["id"];c=self.create();before=hashlib.sha256(s.db.read_bytes()).hexdigest()
        dest=backup_core.backup(self.root)
        self.assertEqual(hashlib.sha256(s.db.read_bytes()).hexdigest(),before)
        self.assertEqual(core.Store(dest).tasks()[0]["id"],i)
        self.assertEqual(review.ReviewStore(dest).get(c["id"]),c)
        self.assertEqual(core.json_read(dest/"manifest.json")["state"],"verified")
    def test_bound(self):
        c=self.create(text="\n".join(["TODO"]*300));self.assertLessEqual(len(c["findings"]),180);self.assertTrue(any("предел" in w for w in c["warnings"]))
class ReviewHTTPTests(unittest.TestCase):
    setUp=test_core.HTTPTests.setUp
    tearDown=test_core.HTTPTests.tearDown
    req=test_core.HTTPTests.req
    # Reuse loopback setup and request helper.
    def test_review_roundtrip(self):
        self.app.ntd=NTD()
        def post(path,body):
            code,raw=self.req("/api/"+path,body);self.assertEqual(code,200,raw);return json.loads(raw)
        c=post("review-create",{"text":"ТР ТС 032/2013 TODO","profile":"inspection"});i=c["id"]
        c=post("review-update",{"id":i,"revision":1,"finding_id":"F001","status":"confirmed","note":"Проверено"});self.assertEqual(c["revision"],2)
        c=post("review-link",{"id":i,"revision":2,"finding_id":"F001","layer":"curated","entry_id":"1","generation":"g"});self.assertEqual(c["revision"],3)
        self.assertEqual(post("review-get",{"id":i}),c);self.assertIn(i,[x["id"] for x in post("review-list",{})["reviews"]]);e=post("review-export",{"id":i,"format":"docx"});self.assertTrue(base64.b64decode(e["base64"]).startswith(b"PK"))
        self.assertEqual(self.req("/api/review-get",{"id":i},False)[0],403)
        self.assertEqual(self.req("/api/review-update",{"id":i,"revision":1,"finding_id":"F001","status":"confirmed","note":"x"})[0],400)
if __name__=="__main__":unittest.main(verbosity=2)
