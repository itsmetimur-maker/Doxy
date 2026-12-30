import json,tempfile,unittest,sqlite3,contextlib
from pathlib import Path
import adapter,audit,visual,knowledge,background as bg
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"data";bg.prepare(self.work);self.count=0
    def tearDown(self):self.temp.cleanup()
    def make(self,name,body="1. Требование должно выполняться.\n2. Разрешается контроль.",kind=None,analyze=True):
        self.count+=1;p=self.root/f"{self.count}.txt";p.write_text(name+"\n"+body,encoding="utf-8")
        m=adapter.package(self.work,p,kind_hint=kind);pkg=self.work/"packages"/m["source_sha256"]
        if analyze:audit.analyze(pkg,self.work);visual.analyze(pkg,self.work)
        return pkg
    def refs(self,source):
        return knowledge.references(self.work,source.name,limit=1000)["results"]
    def test_exact_year_and_family(self):
        a=self.make("ГОСТ 10001-2020","1. См. ГОСТ 10002-2020.\n2. См. ГОСТ 10002.\n3. См. ГОСТ 10002-2021.\n4. См. ГОСТ 10001-2020.")
        b=self.make("ГОСТ 10002-2020")
        m,changed=knowledge.build(self.work);self.assertTrue(changed)
        r={x["designation_candidate"]:x for x in self.refs(a)}
        self.assertEqual(r["ГОСТ 10002-2020"]["state"],"unique_exact_designation_candidate")
        self.assertEqual(r["ГОСТ 10002-2020"]["candidate_source_sha256"],[b.name])
        self.assertIsNone(r["ГОСТ 10002-2020"]["selected_source_sha256"])
        self.assertEqual(r["ГОСТ 10002"]["state"],"year_unspecified_candidates")
        self.assertEqual(r["ГОСТ 10002-2021"]["state"],"target_not_loaded")
        self.assertEqual(r["ГОСТ 10001-2020"]["state"],"self_reference_candidate")
        self.assertEqual(m["normative_release"],"blocked")
        g=knowledge.neighborhood(self.work,r["ГОСТ 10002-2020"]["id"])
        self.assertTrue(any(x["target"]==knowledge.source_id(b.name) for x in g["edges"]))
    def test_multiple_amendments_and_pending(self):
        a=self.make("ГОСТ 10001-2020","1. См. ГОСТ 10002-2020.\n2. См. ГОСТ 10003-2020.\n3. См. ГОСТ 10004-2020.")
        b=self.make("ГОСТ 10002-2020")
        b2=self.make("ГОСТ 10002-2020","1. Другие требования.\n2. Контроль.")
        n=self.make("ГОСТ 10002-2020","1. Извещение.\n2. Замена.",kind="amendment")
        n2=self.make("ГОСТ 10003-2020","1. Извещение.\n2. Замена.",kind="amendment")
        p=self.make("ГОСТ 10004-2020",analyze=False)
        knowledge.build(self.work)
        refs={x["designation_candidate"]:x for x in self.refs(a)}
        self.assertEqual(refs["ГОСТ 10002-2020"]["state"],"multiple_source_candidates")
        self.assertEqual(set(refs["ГОСТ 10002-2020"]["candidate_source_sha256"]),{b.name,b2.name})
        self.assertNotIn(n.name,refs["ГОСТ 10002-2020"]["candidate_source_sha256"])
        self.assertEqual(refs["ГОСТ 10003-2020"]["state"],"amendment_only")
        self.assertEqual(refs["ГОСТ 10003-2020"]["amendment_source_sha256"],[n2.name])
        self.assertEqual(refs["ГОСТ 10004-2020"]["state"],"target_not_indexed")
        self.assertEqual(refs["ГОСТ 10004-2020"]["candidate_source_sha256"],[p.name])
    def test_search_evidence_source_and_filter(self):
        p=self.make("ГОСТ 10001-2020","1. Контроль сварных соединений должен выполняться.\n2. Допускается метод.")
        knowledge.build(self.work)
        x=knowledge.search(self.work,"КОНТРОЛЬ СВАРНЫХ",document="ГОСТ 10001-2020",kind="requirement")
        self.assertEqual(len(x["results"]),1)
        r=x["results"][0];e=knowledge.evidence(self.work,r["id"],x["generation"])
        self.assertEqual(e["source_sha256"],p.name);self.assertEqual(e["integrity"],"source_and_layers_hash_verified")
        self.assertIn("Контроль сварных",e["source_lines"][0]["text"])
        self.assertEqual(e["page_images"],[]);self.assertEqual(e["normative_release"],"blocked")
        self.assertEqual(knowledge.search(self.work,"nonexistent OR select")["results"],[])
        with self.assertRaises(ValueError):knowledge.search(self.work,"%",limit=101)
    def test_incremental_snapshot_and_old_retained(self):
        p=self.make("ГОСТ 10001-2020")
        m,_=knowledge.build(self.work);old=knowledge.snapshot(self.work)[0]
        fingerprint=knowledge.digest(old/"knowledge.sqlite3")
        self.assertFalse(knowledge.build(self.work)[1])
        q=self.make("ГОСТ 10002-2020")
        with self.assertRaises(ValueError):knowledge.search(self.work,"контроль")
        new,changed=knowledge.build(self.work);self.assertTrue(changed);self.assertNotEqual(m["generation"],new["generation"])
        self.assertEqual(knowledge.digest(old/"knowledge.sqlite3"),fingerprint)
        self.assertEqual(new["metrics"]["knowledge_sources"],2)
    def test_quarantine_and_amendment_filters(self):
        p=self.make("ГОСТ 10001-2020","1. Уникальноеконтрольное требование.\n3. Проверка.")
        n=self.make("ГОСТ 10002-2020","1. Уникальноеизвещение.\n2. Извещение.",kind="amendment")
        m,_=knowledge.build(self.work)
        self.assertEqual(m["metrics"]["knowledge_quarantined"],1)
        self.assertFalse(knowledge.search(self.work,"уникальноеконтрольное")["results"])
        self.assertTrue(knowledge.search(self.work,"уникальноеконтрольное",include_quarantine=True)["results"])
        self.assertFalse(knowledge.search(self.work,"уникальноеизвещение")["results"])
        self.assertTrue(knowledge.search(self.work,"уникальноеизвещение",include_amendments=True)["results"])
    def test_integrity_failure_and_release_block(self):
        p=self.make("ГОСТ 10001-2020");knowledge.build(self.work)
        result=knowledge.search(self.work,"контроль")["results"][0]
        (p/"document.txt").write_text("corrupted",encoding="utf-8")
        with self.assertRaises(ValueError):knowledge.evidence(self.work,result["id"])
        m,_=knowledge.build(self.work,force=True);self.assertEqual(m["metrics"]["knowledge_integrity_errors"],1)
        self.assertFalse(knowledge.search(self.work,"контроль")["results"])
        path,_=knowledge.snapshot(self.work)
        (path/"external_references.json").write_text("[] ",encoding="utf-8")
        with self.assertRaises(ValueError):knowledge.search(self.work,"контроль")
    def test_background_index_tick(self):
        self.make("ГОСТ 10001-2020")
        self.assertTrue(bg.knowledge_tick(self.work,lambda *_:None))
        self.assertFalse(bg.knowledge_tick(self.work,lambda *_:None))
        reports=list((self.work/"reports").glob("knowledge_*.html"));self.assertEqual(len(reports),1)
        self.assertIn("Междокументная база знаний",reports[0].read_text(encoding="utf-8"))
    def test_failed_build_backoff(self):
        from unittest.mock import patch
        self.make("ГОСТ 10001-2020")
        with patch("knowledge.build",side_effect=ValueError("test failure")) as mocked:
            self.assertTrue(bg.knowledge_tick(self.work,lambda *_:None))
            self.assertFalse(bg.knowledge_tick(self.work,lambda *_:None))
            self.assertEqual(mocked.call_count,1)
        self.assertTrue(bg.knowledge_tick(self.work,lambda *_:None,force=True))
        self.assertFalse((self.work/"knowledge/build_failure.json").exists())
    def test_no_mixed_namespace_and_graph_integrity(self):
        a=self.make("ГОСТ 10001-2020");b=self.make("ГОСТ 10002-2020")
        knowledge.build(self.work);p,m=knowledge.snapshot(self.work)
        with contextlib.closing(sqlite3.connect(p/"knowledge.sqlite3")) as c:
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
            n=c.execute("SELECT COUNT(*) FROM nodes").fetchone()[0];self.assertEqual(n,m["metrics"]["knowledge_nodes"])
            for d in (a.name,b.name):self.assertGreater(c.execute("SELECT COUNT(*) FROM nodes WHERE digest=?",(d,)).fetchone()[0],1)
    def test_table_row_exact_null_and_visual_anchor(self):
        from docx import Document
        p=self.root/"t.docx";doc=Document();doc.add_paragraph("ГОСТ 10001-2020");doc.add_paragraph("1. Требование.");doc.add_paragraph("2. Контроль.")
        t=doc.add_table(rows=2,cols=2);t.cell(0,0).text="Параметр";t.cell(0,1).text="ГОСТ 10002-2020";t.cell(1,0).text="Толщина";t.cell(1,1).text="0";doc.save(p)
        m=adapter.package(self.work,p);d=m["source_sha256"];pkg=self.work/"packages"/d;audit.analyze(pkg,self.work);visual.analyze(pkg,self.work)
        knowledge.build(self.work)
        v=knowledge.search(self.work,"толщина",kind="table_row",include_quarantine=True)
        self.assertEqual(len(v["results"]),1);e=knowledge.evidence(self.work,v["results"][0]["id"])
        self.assertEqual(e["entry"]["locator"]["cells"],["Толщина","0"]);self.assertEqual(e["entry"]["locator"]["precision"],"table_fragment")
        refs=self.refs(pkg);self.assertTrue(any(x["designation_candidate"]=="ГОСТ 10002-2020" and x["source"]["precision"]=="table_cell" for x in refs))
if __name__=="__main__":unittest.main(verbosity=2)
