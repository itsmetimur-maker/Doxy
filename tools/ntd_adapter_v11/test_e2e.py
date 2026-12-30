"""Cross-layer and real child-process acceptance tests. No network or user workspace writes."""
import os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import adapter, background as bg, knowledge, revisions, diagnostics

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"storage";bg.prepare(self.work)
        cfg=bg.settings(self.work);cfg["monitor_enabled"]=False;adapter.jsonwrite(self.work/"settings.json",cfg)
    def tearDown(self):self.temp.cleanup()
    def source(self,name,txt):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(txt,encoding="utf-8");return p
    def doc(self,n,body=None):
        return self.source(f"{n}.txt",f"ГОСТ {n}-2020 (без изменений)\n"+(body or "1. Контроль должен выполняться.\n2. Требование."))
    def drain(self):
        while bg.process_one(self.work,lambda *_:None):pass
        bg.knowledge_tick(self.work,lambda *_:None);bg.revision_tick(self.work,lambda *_:None)
    def test_batch_evidence_revision_and_duplicate(self):
        a=self.doc(20001,"1. Толщина 10 мм должна быть проверена.\n2. См. ГОСТ 20002-2020.")
        b=self.doc(20002)
        n=self.source("amend.txt","Извещение об изменении № 1 ГОСТ 20001-2020\nСОДЕРЖАНИЕ ИЗМЕНЕНИЯ\n1. В пункте 1 слова «10 мм» заменить словами «12 мм».")
        dupe=self.source("other/copy.txt",a.read_text(encoding="utf-8"))
        before={str(p):adapter.sha(p.read_bytes()) for p in (a,b,n,dupe)}
        j=bg.enqueue(self.work,[a,b,n,dupe]);self.drain()
        self.assertEqual(len(knowledge.inventory(self.work)),3)
        p,m=knowledge.snapshot(self.work,check_current=True);r,rm=revisions.snapshot(self.work,check_current=True)
        self.assertEqual(m["metrics"]["knowledge_exact_candidates"],1)
        self.assertEqual(rm["metrics"]["revision_drafts"],1)
        v=knowledge.search(self.work,"толщина",document="ГОСТ 20001-2020",kind="requirement")
        self.assertEqual(len(v["results"]),1)
        e=knowledge.evidence(self.work,v["results"][0]["id"],v["generation"]);self.assertIn("10 мм",e["entry"]["text"]);self.assertEqual(e["integrity"],"source_and_layers_hash_verified")
        self.assertEqual(before,{str(p):adapter.sha(p.read_bytes()) for p in (a,b,n,dupe)})
        self.assertTrue((self.work/"jobs/done"/j/"progress.json").exists())
    def test_graceful_stop_resume_checkpoint(self):
        a=self.doc(20001);b=self.doc(20002);j=bg.enqueue(self.work,[a,b]);stop=self.work/"stop.request"
        real=bg.attach_visual
        def stop_after(root,digest,result):
            r=real(root,digest,result);stop.touch();return r
        with patch("background.attach_visual",stop_after):
            self.assertTrue(bg.process_one(self.work,lambda *_:None,stop=stop))
        running=self.work/"jobs/running"/j
        self.assertTrue(running.exists());self.assertEqual(len(adapter.read(running/"progress.json")["completed"]),1)
        stop.unlink();bg.recover(self.work)
        real_package=adapter.package;calls=[]
        def record(*a,**kw):calls.append(a[1]);return real_package(*a,**kw)
        with patch("adapter.package",record):self.assertTrue(bg.process_one(self.work,lambda *_:None))
        self.assertEqual(len(calls),1)
        self.assertEqual(adapter.read(self.work/"reports"/f"import_{j}.json")["summary"]["total"],2)
    def test_queue_tamper_and_rejected_descriptor(self):
        p=self.doc(20001);j=bg.enqueue(self.work,[p])
        folder=self.work/"jobs/pending"/j;f=adapter.read(folder/"job.json")["files"][0]["file"]
        (folder/f).write_text("tampered",encoding="utf-8")
        bg.process_one(self.work,lambda *_:None)
        r=adapter.read(self.work/"reports"/f"import_{j}.json");self.assertEqual(r["summary"]["errors"],1)
        self.assertEqual(len(knowledge.inventory(self.work)),0)
        bad=self.work/"jobs/pending"/("a"*32);bad.mkdir();(bad/"job.json").write_text("{broken",encoding="utf-8")
        good=bg.enqueue(self.work,[p]);self.drain()
        self.assertEqual(len(list((self.work/"jobs/rejected").iterdir())),1)
        self.assertTrue((self.work/"jobs/done"/good).exists())
    def test_legacy_queue_and_conflict_recovery(self):
        p=self.doc(20001);j=bg.enqueue(self.work,[p]);pending=self.work/"jobs/pending"/j
        job=adapter.read(pending/"job.json");job["files"][0].pop("source_sha256");adapter.jsonwrite(pending/"job.json",job)
        conflict=self.work/"jobs/running"/j;conflict.mkdir();(conflict/"keep.txt").write_text("keep",encoding="utf-8")
        bg.recover(self.work,send=lambda *_:None);self.assertEqual(len(list((self.work/"jobs/rejected").iterdir())),1)
        self.drain();self.assertTrue((self.work/"jobs/done"/j).exists())
        self.assertEqual(len(knowledge.inventory(self.work)),1)
    def test_checkpoint_invalidated_if_generated_layer_corrupt(self):
        a=self.doc(20001);b=self.doc(20002);j=bg.enqueue(self.work,[a,b]);stop=self.work/"stop.request";real=bg.attach_visual
        def after(root,digest,result):
            m=real(root,digest,result);stop.touch();return m
        with patch("background.attach_visual",after):bg.process_one(self.work,lambda *_:None,stop=stop)
        d=adapter.sha(a.read_bytes());p=self.work/"packages"/d/"document.txt";p.write_text("corrupt",encoding="utf-8")
        stop.unlink();bg.recover(self.work);self.drain()
        self.assertEqual(adapter.read(self.work/"reports"/f"import_{j}.json")["summary"]["errors"],2) # file + registry failure
        self.assertEqual(knowledge.snapshot(self.work)[1]["metrics"]["knowledge_integrity_errors"],1)
    def test_batch_error_isolated_and_diagnostics(self):
        good=self.doc(20001);bad=self.root/"bad.pdf";bad.write_bytes(b"not PDF");unknown=self.source("unknown.txt","1. Неизвестный документ.\n2. Контроль.")
        j=bg.enqueue(self.work,[good,bad,unknown]);self.drain()
        r=adapter.read(self.work/"reports"/f"import_{j}.json")
        self.assertEqual(r["summary"]["errors"],1);self.assertEqual(r["summary"]["processed"],1);self.assertEqual(r["summary"]["quarantined"],1)
        d=diagnostics.inspect(self.work);self.assertIn(d["state"],("PASS_WITH_REVIEW","PASS"));self.assertEqual(d["normative_release"],"blocked")
        h,j=diagnostics.save(self.work,d);self.assertTrue(h.exists());self.assertTrue(j.exists())
    def test_docx_table_and_visual_candidate(self):
        from docx import Document
        import fitz
        p=self.root/"table.docx";d=Document();d.add_paragraph("ГОСТ 20001-2020");d.add_paragraph("1. Контроль.");d.add_paragraph("2. Требование.")
        t=d.add_table(rows=2,cols=2);t.cell(0,0).text="Толщина";t.cell(0,1).text="10";t.cell(1,0).text="Давление";t.cell(1,1).text="0";d.save(p)
        pdf=self.root/"formula.pdf"
        with fitz.open() as f:
            page=f.new_page();page.insert_text((50,50),"Formula A = 12. Additional text for extraction without OCR.");f.save(pdf)
        bg.enqueue(self.work,[p,pdf]);self.drain()
        v=knowledge.search(self.work,"давление",kind="table_row",include_quarantine=True)
        self.assertTrue(v["results"]);e=knowledge.evidence(self.work,v["results"][0]["id"]);self.assertEqual(e["entry"]["locator"]["cells"],["Давление","0"])
        pm=adapter.read(self.work/"visual/v11"/adapter.sha(pdf.read_bytes())/"manifest.json");self.assertGreater(pm["metrics"]["visual_evidence_prepared"],0)
    def test_real_child_worker_restart_and_lock(self):
        p=self.doc(20001);j=bg.enqueue(self.work,[p])
        code="import sys;from pathlib import Path;import background as bg;bg.run(Path(sys.argv[1]),send=lambda *_:None,sleep_seconds=0.1)"
        def start():return subprocess.Popen([sys.executable,"-c",code,str(self.work)],cwd=Path(__file__).parent,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        def until(predicate,proc,timeout=20):
            end=time.monotonic()+timeout
            while time.monotonic()<end:
                if predicate():return
                if proc.poll() is not None:raise AssertionError(f"Worker exited: {proc.returncode}")
                time.sleep(.1)
            raise AssertionError("Worker timeout")
        proc=start();second=None
        try:
            until(lambda:(self.work/"jobs/done"/j).exists() and (self.work/"revisions/v11/current.json").exists(),proc)
            second=start();self.assertEqual(second.wait(timeout=10),0)
            self.assertIsNone(proc.poll());(self.work/"stop.request").touch();self.assertEqual(proc.wait(timeout=15),0)
            self.assertEqual(adapter.read(self.work/"worker_status.json")["state"],"stopped")
            j2=bg.enqueue(self.work,[self.doc(20002)]);proc=start()
            until(lambda:(self.work/"jobs/done"/j2).exists() and revisions.snapshot(self.work,check_files=False)[1]["metrics"]["revision_sources"]==2,proc)
            (self.work/"stop.request").touch();self.assertEqual(proc.wait(timeout=15),0)
            self.assertEqual(adapter.read(self.work/"worker_status.json")["state"],"stopped")
        finally:
            for x in (proc,second):
                if x is not None and x.poll() is None:x.terminate();x.wait(timeout=10)
    def test_snapshot_tamper_detected_by_diagnostics(self):
        bg.enqueue(self.work,[self.doc(20001)]);self.drain()
        p,_=knowledge.snapshot(self.work);(p/"knowledge.sqlite3").write_bytes(b"broken")
        d=diagnostics.inspect(self.work);self.assertEqual(d["state"],"FAIL")
    def test_multi_job_identity_and_scope(self):
        a=self.doc(20001);j=bg.enqueue(self.work,[a])
        other=self.source("other/20001.txt",a.read_text(encoding="utf-8"));j2=bg.enqueue(self.work,[other])
        self.drain();self.assertEqual(len(knowledge.inventory(self.work)),1)
        self.assertTrue((self.work/"jobs/done"/j).exists());self.assertTrue((self.work/"jobs/done"/j2).exists())
        self.assertEqual(knowledge.snapshot(self.work)[1]["metrics"]["knowledge_sources"],1)
if __name__=="__main__":unittest.main(verbosity=2)
