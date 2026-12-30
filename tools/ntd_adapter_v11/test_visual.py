import datetime as dt, json, tempfile, unittest
from unittest.mock import patch
from pathlib import Path
import fitz
import adapter, audit, background as bg, visual, vision_review, report_ru

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"data";bg.prepare(self.work)
    def tearDown(self):self.temp.cleanup()
    def pdf(self,rot=0):
        p=self.root/"source.pdf"
        with fitz.open() as doc:
            page=doc.new_page(width=450,height=600)
            page.insert_text((40,60),"GOST 1234-2020\n1. A = 25.\n2. A >= 5.\nAdditional source text to avoid OCR.")
            page.set_rotation(rot);doc.save(p)
        m=adapter.package(self.work,p)
        return self.work/"packages"/m["source_sha256"]
    def txt(self):
        p=self.root/"source.txt";p.write_text("ГОСТ 99999-2020\n1. A = 25.\n2. B = 27.",encoding="utf-8")
        m=adapter.package(self.work,p);return self.work/"packages"/m["source_sha256"]
    def immutable(self,path):return {p.relative_to(path).as_posix():adapter.sha(p.read_bytes()) for p in path.rglob("*") if p.is_file()}
    def test_pdf_evidence_immutable_and_report(self):
        pkg=self.pdf();audit.analyze(pkg,self.work)
        base=self.immutable(pkg);sem=self.immutable(self.work/"semantic/v11"/pkg.name);a=self.immutable(self.work/"audit/v11"/pkg.name)
        m=visual.analyze(pkg,self.work);layer=self.work/"visual/v11"/pkg.name
        self.assertGreater(m["metrics"]["visual_evidence_prepared"],0)
        self.assertEqual(m,visual.analyze(pkg,self.work));self.assertEqual(m["normative_release"],"blocked")
        self.assertEqual(base,self.immutable(pkg));self.assertEqual(sem,self.immutable(self.work/"semantic/v11"/pkg.name));self.assertEqual(a,self.immutable(self.work/"audit/v11"/pkg.name))
        for r in adapter.read(layer/"evidence.json"):
            if r["image"]:
                self.assertEqual(adapter.sha((layer/r["image"]).read_bytes()),r["image_sha256"])
                self.assertTrue((layer/r["image"]).read_bytes().startswith(b"\x89PNG"))
                self.assertGreater(r["pixel_size"][0],0)
        self.assertIn("Визуальные доказательства",(layer/"gallery.html").read_text(encoding="utf-8"))
        self.assertFalse(bg.visual_upgrade_one(self.work,lambda *_:None))
        r={"filename":"source.pdf","state":"audit_structural_pass_unverified"}
        bg.attach_visual(self.work,pkg.name,r);_,payload=bg.report(self.work,"test",[r],"visual")
        self.assertIn("gallery.html",report_ru.render(payload))
    def test_rotation(self):
        a=self.pdf(90);m=visual.analyze(a,self.work)
        rows=adapter.read(self.work/"visual/v11"/a.name/"evidence.json")
        self.assertGreater(m["metrics"]["visual_evidence_prepared"],0)
        for r in rows:
            if r["state"]=="evidence_prepared":
                self.assertEqual(r["source_page_rotation"],90)
                self.assertGreater(r["pixel_size"][0],r["pixel_size"][1])
                self.assertLessEqual(r["render_bbox"][2],450)
    def test_unrendered_text_explicit(self):
        p=self.txt();m=visual.analyze(p,self.work)
        self.assertGreater(m["metrics"]["visual_no_locator"],0);self.assertEqual(m["metrics"]["visual_evidence_prepared"],0)
        cfg={"model":"demo","revision":"r1"};x=vision_review.step(self.work,p.name,cfg,lambda *_:self.fail("no image"))
        self.assertEqual(x["state"],"completed");self.assertEqual(x["metrics"]["vision_reviewed"],0)
    def test_tampering(self):
        p=self.pdf();visual.analyze(p,self.work);layer=self.work/"visual/v11"/p.name
        f=next((layer/"images").glob("*.png"));f.write_bytes(b"bad")
        with self.assertRaises(ValueError):visual.analyze(p,self.work)
    def test_review_resume_and_report(self):
        p=self.pdf();m=visual.analyze(p,self.work);cfg={"model":"demo","revision":"r1"}
        adapter.jsonwrite(self.work/"vision_settings.json",{"enabled":True,**cfg})
        calls=[]
        def mock(model,row,img):
            self.assertTrue(img.startswith(b"\x89PNG"));calls.append(row["id"])
            return {"assessment":"discrepancy","observation_ru":"Возможное отличие.","candidate_transcription":None},"mock_digest"
        for _ in range(m["metrics"]["visual_evidence_prepared"]):self.assertTrue(bg.vision_tick(self.work,lambda *_:None,mock))
        self.assertFalse(bg.vision_tick(self.work,lambda *_:None,mock));self.assertEqual(len(calls),len(set(calls)))
        status=vision_review.state(self.work,p.name,cfg)
        self.assertEqual(status["state"],"completed");self.assertEqual(status["metrics"]["vision_reviewed"],len(calls))
        self.assertEqual(status["normative_release"],"blocked")
        self.assertTrue(list((self.work/"reports").glob("vision_*.html")))
    def test_backoff_and_validation(self):
        p=self.pdf();visual.analyze(p,self.work);cfg={"model":"demo","revision":"r1"}
        now=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc);calls=[]
        def fail(*_):calls.append(1);raise ConnectionError("offline")
        for i in range(3):
            s=vision_review.step(self.work,p.name,cfg,fail,now+dt.timedelta(minutes=i*15))
            self.assertEqual(s["state"],"paused" if i==2 else "waiting_for_model")
            self.assertIsNone(vision_review.step(self.work,p.name,cfg,fail,now+dt.timedelta(minutes=i*15+1)))
        self.assertEqual(len(calls),3)
        with self.assertRaises(ValueError):vision_review.validate({"assessment":"verified","observation_ru":"bad"})
        adapter.jsonwrite(self.work/"vision_settings.json",{"enabled":True,"model":"abc:cloud","revision":"r"})
        with self.assertRaises(ValueError):vision_review.config(self.work)
    def test_local_transport_contract(self):
        import base64
        calls=[]
        def fake(path,body=None,timeout=75):
            calls.append((path,body))
            if path=="/api/tags":return {"models":[{"name":"demo:latest","digest":"local-digest"}]}
            return {"message":{"content":json.dumps({"assessment":"insufficient_context","observation_ru":"Нужна проверка","candidate_transcription":None},ensure_ascii=False)}}
        c={"kind":"formula","page":1,"source_excerpt":"A = 25","excerpt_truncated":False}
        with patch("vision_review.request",fake):
            answer,digest=vision_review.call("demo",c,b"image")
        self.assertEqual(digest,"local-digest")
        self.assertEqual(calls[0][0],"/api/tags");self.assertEqual(calls[1][0],"/api/chat")
        self.assertEqual(base64.b64decode(calls[1][1]["messages"][1]["images"][0]),b"image")
        self.assertEqual(vision_review.validate(answer)["assessment"],"insufficient_context")
        with patch("vision_review.request",lambda *a,**kw:{"models":[]}):
            with self.assertRaises(ConnectionError):vision_review.call("demo",c,b"image")
    def test_install_upgrade_without_reinput(self):
        p=self.pdf();audit.analyze(p,self.work)
        self.assertTrue(bg.visual_upgrade_one(self.work,lambda *_:None));self.assertFalse(bg.visual_upgrade_one(self.work,lambda *_:None))
        self.assertTrue((self.work/"visual/v11"/p.name/"manifest.json").is_file())
if __name__=="__main__":unittest.main(verbosity=2)
