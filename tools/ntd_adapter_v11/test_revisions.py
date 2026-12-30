import tempfile,unittest,json
from pathlib import Path
import adapter,audit,visual,knowledge,revisions,background as bg,monitor_sources
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"data";bg.prepare(self.work);self.count=0
    def tearDown(self):self.temp.cleanup()
    def make(self,title,body,kind="document"):
        self.count+=1;p=self.root/f"{self.count}.txt";p.write_text(title+"\n"+body,encoding="utf-8")
        m=adapter.package(self.work,p,kind_hint=kind);pkg=self.work/"packages"/m["source_sha256"]
        audit.analyze(pkg,self.work);visual.analyze(pkg,self.work);return pkg
    def base(self,edition="с изменениями № 1–2",body="1. Толщина 10 мм должна быть проверена.\n2. Контроль 20 мм."):
        return self.make("ГОСТ 10001-2020 ("+edition+")",body)
    def notice(self,n,ops):
        return self.make(f"Извещение об изменении № {n} ГОСТ 10001-2020","СОДЕРЖАНИЕ ИЗМЕНЕНИЯ\n"+ops,"amendment")
    def build(self,force=False):
        knowledge.build(self.work);m,_=revisions.build(self.work,force=force);p,_=revisions.snapshot(self.work,check_current=True)
        return p,m,adapter.read(p/"revision_registry.json")["groups"][0]
    def test_literal_draft_and_immutable_source(self):
        p=self.base();n=self.notice(3,"1. В пункте 1 слова «10 мм» заменить словами «12 мм».")
        before={x.relative_to(p).as_posix():adapter.sha(x.read_bytes()) for x in p.rglob("*") if x.is_file()}
        path,m,g=self.build()
        self.assertEqual(g["baseline_integrated_numbers_candidate"],[1,2])
        self.assertEqual(g["pending_notice_numbers"],[3]);self.assertTrue(g["sequence_candidate_complete"])
        self.assertEqual(g["operations"][0]["state"],"literal_project_candidate")
        self.assertEqual(m["metrics"]["revision_drafts"],1)
        d=g["drafts"][0];o=adapter.read(path/d["overlay_path"])
        self.assertEqual(o["overlay"][0]["notice_sha256"],n.name)
        self.assertIn("12 мм",(path/d["text_path"]).read_text(encoding="utf-8"))
        self.assertEqual(o["normative_release"],"blocked");self.assertIsNone(g["active_normative_edition"])
        self.assertEqual(before,{x.relative_to(p).as_posix():adapter.sha(x.read_bytes()) for x in p.rglob("*") if x.is_file()})
    def test_consecutive_multiple_nonoverlap(self):
        self.base();self.notice(3,"1. В пункте 1 слова «10 мм» заменить словами «12 мм».");self.notice(4,"1. В пункте 2 слова «20 мм» заменить словами «25 мм».")
        p,m,g=self.build();self.assertEqual(g["pending_notice_numbers"],[3,4]);self.assertEqual(m["metrics"]["revision_drafts"],1)
        self.assertEqual(g["drafts"][0]["changed_lines"],2)
    def test_gap_duplicate_and_already_mentioned(self):
        self.base();self.notice(2,"1. В пункте 1 слова «10 мм» заменить словами «11 мм».");self.notice(4,"1. В пункте 2 слова «20 мм» заменить словами «25 мм».");self.notice(4,"1. В пункте 1 слова «10 мм» заменить словами «15 мм».")
        _,m,g=self.build();self.assertFalse(g["sequence_candidate_complete"]);self.assertEqual(m["metrics"]["revision_drafts"],0)
        self.assertTrue(any("notice_number_already_in_title_candidate" in o["flags"] for o in g["operations"]))
        self.assertTrue(any("ambiguous_notice_number" in o["flags"] for o in g["operations"]))
    def test_conflict_and_ambiguous_match(self):
        self.base(body="1. Значения 10 мм и 10 мм.\n2. Контроль 20 мм.")
        self.notice(3,"1. В пункте 1 слова «10 мм» заменить словами «12 мм».\n2. В пункте 2 слова «20 мм» заменить словами «21 мм».\n3. В пункте 2 слова «Контроль» заменить словами «Проверка».")
        _,m,g=self.build();self.assertEqual(m["metrics"]["revision_drafts"],0)
        self.assertIn("literal_ambiguous",g["operations"][0]["flags"]);self.assertIn("overlapping_line_changes",g["flags"])
    def test_nonliteral_and_missing_glyph(self):
        self.base();self.notice(3,"1. Пункт 1 дополнить словами:\nТребование ( \ue03d )\nПримечание изготовителя базы данных.\n2. Пункт 2 изложить в следующей редакции:\nКонтроль.")
        _,m,g=self.build()
        self.assertEqual(m["metrics"]["revision_targets_mapped"],2);self.assertEqual(m["metrics"]["revision_drafts"],0)
        self.assertIn("possible_missing_glyph",g["operations"][0]["flags"]);self.assertIn("editorial_note_present",g["operations"][0]["flags"])
        self.assertEqual(g["operations"][1]["kind"],"replace_object")
    def test_unknown_baseline_and_unsupported(self):
        self.base("редакция не указана");self.notice(3,"1. Перенумеровать приложение.\n2. В пункте 1 слова «10 мм» заменить словами «12 мм».")
        _,m,g=self.build();self.assertEqual(m["metrics"]["revision_drafts"],0);self.assertIn("baseline_change_sequence_unknown",g["flags"]);self.assertEqual(g["operations"][0]["kind"],"unsupported")
    def test_multiple_physical_editions_diff(self):
        a=self.base();b=self.base(body="1. Толщина 11 мм должна быть проверена.\n2. Контроль 20 мм.\n3. Дополнительный контроль.")
        self.notice(3,"1. В пункте 1 слова «10 мм» заменить словами «12 мм».")
        _,m,g=self.build();self.assertEqual(m["metrics"]["revision_comparisons"],1);self.assertGreaterEqual(m["metrics"]["revision_comparison_changes"],2)
        self.assertEqual(g["comparisons"][0]["order"],"sha_order_not_chronology");self.assertIn("multiple_base_sources",g["flags"]);self.assertEqual(m["metrics"]["revision_drafts"],0)
    def test_snapshot_stale_and_integrity(self):
        self.base();p,m,g=self.build();self.assertFalse(revisions.build(self.work)[1])
        self.notice(3,"1. В пункте 1 слова «10 мм» заменить словами «12 мм».")
        with self.assertRaises(ValueError):revisions.snapshot(self.work,check_current=True)
        p2,_,_=self.build();self.assertNotEqual(p,p2);self.assertTrue(p.exists())
        (p2/"revision_registry.json").write_text("{}",encoding="utf-8")
        with self.assertRaises(ValueError):revisions.snapshot(self.work)
    def test_background_monitor_and_config(self):
        self.base()
        monitor_sources.add(self.work,"example-doc","https://publisher.example/standard.pdf","document","ГОСТ 10001-2020")
        with self.assertRaises(ValueError):monitor_sources.add(self.work,"bad","http://publisher.example/x","document","ГОСТ 10001-2020")
        with self.assertRaises(ValueError):monitor_sources.add(self.work,"example-doc","https://publisher.example/other.pdf","document","ГОСТ 10001-2020")
        (self.work/"monitor/check_now.request").touch()
        def poller(root,config):
            self.assertTrue(any(x["id"]=="example-doc" for x in adapter.read(config)["sources"]))
            return [{"id":"example-doc","result":"changed","url":"https://publisher.example/standard.pdf","checked_at":adapter.now()}]
        self.assertTrue(bg.monitor_tick(self.work,poller=poller,send=lambda *_:None))
        knowledge.build(self.work);self.assertTrue(bg.revision_tick(self.work,lambda *_:None))
        p,m=revisions.snapshot(self.work);self.assertEqual(m["metrics"]["revision_monitor_observations"],1)
        self.assertFalse(bg.revision_tick(self.work,lambda *_:None))
    def test_monitor_mismatch_blocks_draft(self):
        self.base();n=self.notice(3,"1. В пункте 1 слова «10 мм» заменить словами «12 мм».")
        adapter.jsonwrite(self.work/"monitor/observations/test.json",{"id":"test","results":[{"source_id":"src:"+n.name,"designation_matches_expected":False,"result":"changed"}]})
        _,m,g=self.build();self.assertEqual(m["metrics"]["revision_drafts"],0);self.assertIn("monitor_identity_mismatch",g["flags"])
    def test_explicit_zero_and_deletion(self):
        self.base("без изменений");self.notice(1,"1. В пункте 1 слова «10 мм» исключить.")
        p,m,g=self.build();self.assertEqual(g["baseline_integrated_numbers_candidate"],[]);self.assertEqual(m["metrics"]["revision_drafts"],1)
        self.assertEqual(g["operations"][0]["kind"],"delete_literal")
    def test_direct_pdf_mismatch_observed(self):
        import fitz
        with fitz.open() as pdf:
            page=pdf.new_page();page.insert_text((50,50),"This is a different document with sufficient text for extraction.")
            blob=pdf.tobytes()
        monitor_sources.add(self.work,"direct","https://publisher.example/standard.pdf","document","ГОСТ 10001-2020")
        p=monitor_sources.merged(self.work)
        # Existing default catalogs are not part of this test.
        cfg=self.root/"one.json";adapter.jsonwrite(cfg,{"sources":[x for x in adapter.read(p)["sources"] if x["id"]=="direct"]})
        r=adapter.poll(self.work,cfg,lambda *_:blob)[0]
        self.assertEqual(r["result"],"first_observation");self.assertFalse(r["designation_matches_expected"])
        knowledge.build(self.work);revisions.build(self.work)
        snap,m=revisions.snapshot(self.work);rows=adapter.read(snap/"monitor_history.json")
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]["evidence_state"],"evidence_hash_verified")
    def test_title_and_historical_mention(self):
        raw=[{"id":f"l{i}","page":1,"text":t} for i,t in enumerate(["СТО ЦКТИ 10.002-2007 (с Изменениями N 1-5)","Предисловие","ПЕРЕИЗДАН с изменениями N 1 от 18.06.2009"])];d={"source_sha256":"x","kind":"document","state":"indexed_unverified"}
        m=revisions.metadata(d,raw);self.assertEqual(m["integrated_number_candidates"],[1,2,3,4,5]);self.assertEqual(len(m["metadata_evidence"]),2)
if __name__=="__main__":unittest.main(verbosity=2)
