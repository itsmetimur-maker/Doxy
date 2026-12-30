import datetime as dt, json, tempfile, unittest
from pathlib import Path
import adapter, background as bg
from migrate import migrate
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"storage";bg.prepare(self.work)
        self.t=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc)
    def tearDown(self):self.temp.cleanup()
    def test_job_report_queue_recovery(self):
        source=self.root/"input.txt";source.write_text("ГОСТ 99999-2020\n1.1 Требование.",encoding="utf-8")
        job=bg.enqueue(self.work,[source]);r=self.work/"jobs/running"/job
        (self.work/"jobs/pending"/job).rename(r);bg.recover(self.work)
        called=[];self.assertTrue(bg.process_one(self.work,lambda *a:called.append(a)))
        self.assertFalse(bg.process_one(self.work))
        report=adapter.read(self.work/"reports"/f"import_{job}.json")
        self.assertEqual(report["summary"]["processed"],1)
        self.assertTrue((self.work/"reports"/f"import_{job}.html").exists())
        self.assertEqual(len(called),1)
        self.assertEqual(report["normative_release"],"blocked")
        self.assertTrue((self.work/"jobs/done"/job).is_dir())
    def test_weekly_persisted_schedule(self):
        calls=[]
        def poll(*a):calls.append(a);return [{"id":"x","result":"unchanged"}]
        kwargs={"poller":poll,"send":lambda *_:None}
        self.assertFalse(bg.monitor_tick(self.work,self.t,**kwargs))
        self.assertFalse(bg.monitor_tick(self.work,self.t+dt.timedelta(days=6,hours=23),**kwargs))
        self.assertTrue(bg.monitor_tick(self.work,self.t+dt.timedelta(days=7),**kwargs))
        self.assertFalse(bg.monitor_tick(self.work,self.t+dt.timedelta(days=7,minutes=1),**kwargs))
        self.assertTrue(bg.monitor_tick(self.work,self.t+dt.timedelta(days=14),**kwargs))
        self.assertEqual(len(calls),2)
    def test_manual_and_configurable_interval(self):
        calls=[]
        def poll(*a):calls.append(a);return []
        kwargs={"poller":poll,"send":lambda *_:None}
        bg.monitor_tick(self.work,self.t,**kwargs)
        cfg=bg.settings(self.work);cfg["monitor_interval_days"]=10;adapter.jsonwrite(self.work/"settings.json",cfg)
        self.assertFalse(bg.monitor_tick(self.work,self.t+dt.timedelta(days=7),**kwargs))
        (self.work/"monitor/check_now.request").touch()
        self.assertTrue(bg.monitor_tick(self.work,self.t+dt.timedelta(days=7),**kwargs))
        self.assertFalse(bg.monitor_tick(self.work,self.t+dt.timedelta(days=10),**kwargs))
        self.assertTrue(bg.monitor_tick(self.work,self.t+dt.timedelta(days=17),**kwargs))
        self.assertEqual(len(calls),2)
    def test_error_report(self):
        src=self.root/"broken.pdf";src.write_bytes(b"broken")
        j=bg.enqueue(self.work,[src]);bg.process_one(self.work,lambda *_:None)
        self.assertEqual(adapter.read(self.work/"reports"/f"import_{j}.json")["summary"]["errors"],1)
    def test_migration_and_conflict(self):
        old=self.root/"old";old.mkdir();(old/"a.txt").write_text("data")
        result=migrate(old,self.work);self.assertEqual(result["copied"],1);self.assertTrue((old/"a.txt").exists())
        self.assertEqual(migrate(old,self.work)["already_present"],1)
        (old/"a.txt").write_text("different")
        with self.assertRaises(ValueError):migrate(old,self.work)
        self.assertEqual((self.work/"a.txt").read_text(),"data")
    def test_inbox_once(self):
        p=self.work/"inbox"/"new.txt";p.write_text("ГОСТ 99999-2020",encoding="utf-8")
        a=bg.inbox_tick(self.work,{})
        self.assertFalse(list((self.work/"jobs/pending").iterdir()))
        a=bg.inbox_tick(self.work,a);a=bg.inbox_tick(self.work,a)
        self.assertEqual(len(list((self.work/"jobs/pending").iterdir())),1)
    def test_single_worker(self):
        with bg.WorkerLock(self.work):
            with self.assertRaises(RuntimeError):
                with bg.WorkerLock(self.work): pass
        with bg.WorkerLock(self.work):pass
if __name__=="__main__":unittest.main(verbosity=2)
