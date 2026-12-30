import tempfile, unittest, json
from pathlib import Path
import fitz
from adapter import package, reconcile, verify, poll, scan, sha

class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"work"
    def tearDown(self):self.temp.cleanup()
    def file(self,name,txt):
        p=self.root/name;p.write_text(txt,encoding="utf-8");return p
    def test_base_amendment_duplicate_and_literal_proposal(self):
        base=self.file("base.txt","ГОСТ 99999-2020\n1.1 Требование: старое значение.\nСм. ГОСТ 12345-2019\nL = 20\nТаблица 1\n")
        notice=self.file("am6.txt","Извещение об изменении № 6 ГОСТ 99999-2020\nСлова «старое значение» заменить словами «новое значение»\n")
        a=package(self.work,notice);b=package(self.work,base)
        self.assertEqual(a["kind"],"amendment")
        self.assertEqual(b["source_id"],package(self.work,base)["source_id"])
        self.assertEqual(len(list((self.work/"packages").iterdir())),2)
        g=next(iter(reconcile(self.work)["groups"].values()))
        self.assertEqual(g["integration_state"],"amendment_evidence_attached_not_applied")
        self.assertEqual(g["amendment_proposals"][0]["state"],"unique_literal_proposal")
        self.assertFalse(g["amendment_proposals"][0]["applied"])
        self.assertIsNone(g["active_normative_edition"])
    def test_unidentified_and_tamper(self):
        m=package(self.work,self.file("unknown.txt","No normative identifier"))
        self.assertEqual(m["state"],"quarantined")
        p=self.work/"packages"/m["source_sha256"]
        (p/"document.txt").write_text("changed",encoding="utf-8")
        with self.assertRaises(ValueError):verify(p)
    def test_pdf(self):
        p=self.root/"sample.pdf"
        with fitz.open() as d:
            page=d.new_page();page.insert_text((50,50),"GOST example text with sufficient characters for extraction")
            d.save(p)
        m=package(self.work,p)
        self.assertEqual(m["counts"]["pages"],1)
        self.assertEqual(m["state"],"quarantined")
        self.assertTrue((self.work/"packages"/m["source_sha256"]/"pages/0001.png").exists())
    def test_docx(self):
        from docx import Document
        d=Document();d.add_paragraph("ГОСТ 99998-2020");table=d.add_table(rows=1,cols=2);table.cell(0,0).text="x";table.cell(0,1).text="1"
        p=self.root/"sample.docx";d.save(p);m=package(self.work,p)
        self.assertEqual(m["counts"]["table_candidates"],1)
        self.assertEqual(m["normative_release"],"blocked")
    def test_poll(self):
        def pdf(text):
            with fitz.open() as d:
                p=d.new_page();p.insert_text((50,50),text);return d.tobytes()
        old=pdf("Catalogue text for the original version with a complete text line")
        new=pdf("Catalogue text for a new updated version with a complete text line")
        cfg=self.file("sources.json",json.dumps({"sources":[{"id":"test","host":"example.invalid","url":"https://example.invalid/catalog","format":"pdf","kind":"catalog"}]}))
        for blob,expected in [(old,"first_observation"),(old,"unchanged"),(new,"changed")]:
            result=poll(self.work,cfg,lambda *_:blob)[0]
            self.assertEqual(result["result"],expected)
        self.assertIn("text_diff",result)
        self.assertEqual(len(list((self.work/"monitor/evidence").iterdir())),2)
        self.assertEqual(len(list((self.work/"monitor/events").iterdir())),3)
        broken=poll(self.work,cfg,lambda *_:b"not a pdf")[0]
        self.assertEqual(broken["result"],"error")
        self.assertEqual(json.loads((self.work/"monitor/state.json").read_text())["test"]["sha256"],sha(new))
    def test_scan_isolated_error(self):
        inbox=self.work/"inbox";inbox.mkdir(parents=True)
        (inbox/"broken.pdf").write_bytes(b"bad")
        (inbox/"good.txt").write_text("ГОСТ 99999-2020\n1.1 Требование",encoding="utf-8")
        states={x["filename"]:x["result"] for x in scan(self.work)}
        self.assertEqual(states,{"broken.pdf":"error","good.txt":"extracted_unverified"})

if __name__=="__main__":unittest.main(verbosity=2)
