import hashlib,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import install_completion as i
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ntd_curated_v1"))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ntd_adapter_v11"))
import curated_bridge as b
import runtime_setup as runtime
class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.repo=self.root/"repo";self.repo.mkdir()
        self.release=self.root/"release";(self.release/"private_sources").mkdir(parents=True)
        self.rel="tools/doxy_completion/test.txt";self.old=b"old\n";self.new=b"new\n"
        self.payload=self.release/"payload"/self.rel;self.payload.parent.mkdir(parents=True);self.payload.write_bytes(self.new)
        self.entry={"path":self.rel,"sha256":i.sha(self.new),"lf_sha256":i.normalized(self.new),"before_sha256":i.sha(self.old),"before_lf_sha256":i.normalized(self.old)}
        self.m={"schema":"doxy.completion.1","files":[self.entry],"private_sources":[]}
        i.write(self.release/"manifest.json",self.m)
        self.dest=self.repo/self.rel;self.dest.parent.mkdir(parents=True)
    def test_release(self):self.assertEqual(i.verify_release(self.release),self.m)
    def test_tamper(self):
        self.payload.write_bytes(b"tamper")
        with self.assertRaises(ValueError):i.verify_release(self.release)
    def test_extra_file(self):
        (self.payload.parent/"extra").touch()
        with self.assertRaises(ValueError):i.verify_release(self.release)
    def test_plan_and_backup(self):
        self.dest.write_bytes(b"old\r\n");rows=i.plan(self.repo,self.m);self.assertEqual(rows[0]["state"],"replace")
        backup=self.root/"backup";i.backup_and_apply(self.repo,self.release,rows,backup)
        self.assertEqual((backup/self.rel).read_bytes(),b"old\r\n")
        self.assertEqual(i.plan(self.repo,self.m)[0]["state"],"unchanged")
    def test_create(self):
        rows=i.plan(self.repo,self.m);self.assertEqual(rows[0]["state"],"create")
        i.backup_and_apply(self.repo,self.release,rows,self.root/"backup");self.assertEqual(self.dest.read_bytes(),self.new)
    def test_conflict(self):
        self.dest.write_bytes(b"local edit")
        with self.assertRaises(ValueError):i.assert_no_conflicts(i.plan(self.repo,self.m))
        self.assertEqual(self.dest.read_bytes(),b"local edit")
    def test_race(self):
        rows=i.plan(self.repo,self.m);self.dest.write_bytes(b"late edit")
        with self.assertRaises(ValueError):i.backup_and_apply(self.repo,self.release,rows,self.root/"backup")
        self.assertEqual(self.dest.read_bytes(),b"late edit")
    def test_rollback(self):
        rel2="tools/doxy_completion/second.txt";p=self.release/"payload"/rel2;p.write_bytes(b"2")
        self.m["files"].append({"path":rel2,"sha256":i.sha(b"2"),"lf_sha256":i.normalized(b"2")})
        self.dest.write_bytes(self.old);rows=i.plan(self.repo,self.m);p.write_bytes(b"broken")
        with self.assertRaises(ValueError):i.backup_and_apply(self.repo,self.release,rows,self.root/"backup")
        self.assertEqual(self.dest.read_bytes(),self.old);self.assertFalse((self.repo/rel2).exists())
    def test_paths(self):
        with self.assertRaises(ValueError):i.location(self.repo,"../test")
        with self.assertRaises(ValueError):i.disjoint(self.repo,self.repo/"ntd")
    def test_runtime(self):self.assertGreaterEqual(runtime.probe(sys.executable)["version"][:2],[3,10])
    def test_runtime_localized_stderr(self):
        result=subprocess.CompletedProcess([],0,b'{"version":[3,12,10],"bits":64}',b"\xcd\xad")
        with patch.object(runtime.subprocess,"run",return_value=result) as run:
            self.assertEqual(runtime.probe(sys.executable)["bits"],64)
            self.assertNotIn("text",run.call_args.kwargs)
    def test_git_raw_blobs(self):
        def git(*args):return subprocess.check_output(["git","-C",str(self.repo),*args],stderr=subprocess.STDOUT)
        git("init");git("config","user.name","Test");git("config","user.email","test@example.invalid")
        (self.repo/".gitattributes").write_bytes(b"*.txt text eol=crlf\n*.txt export-subst\n")
        (self.repo/"raw.txt").write_bytes(b"$Format:%H$\n");git("add","--",".gitattributes","raw.txt");git("commit","-m","fixture")
        commit=git("rev-parse","HEAD").decode().strip();out=self.root/"archive";tree=b.archive_commit(self.repo,out,commit)
        self.assertEqual(tree,b.pinned_tree(self.repo,commit));self.assertEqual((out/"raw.txt").read_bytes(),b"$Format:%H$\n")
if __name__=="__main__":unittest.main()
