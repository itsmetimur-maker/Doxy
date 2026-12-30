"""Transactional code refresh for three existing components. No GitHub writes."""
from __future__ import annotations
import argparse,contextlib,ctypes,datetime as dt,hashlib,json,os,re,shutil,subprocess,sys,tempfile,uuid
from pathlib import Path
COMMIT="7be646d58947122eacaac286741cb2077ffbadde"
PREFIXES=("tools/ntd_adapter_v11/","tools/ntd_curated_v1/","tools/doxy_core_v02/","tools/doxy_completion/")
def require(x,msg):
    if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def normalized(b):return sha(b.replace(b"\r\n",b"\n"))
def read(path):return json.loads(Path(path).read_text(encoding="utf-8-sig"))
def write(path,data):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_name("."+p.name+"."+uuid.uuid4().hex)
    try:q.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");os.replace(q,p)
    finally:
        if q.exists():q.unlink()
def location(root,rel):
    require(isinstance(rel,str) and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*",rel) and all(t not in (".","..") for t in rel.split("/")),f"Unsafe path: {rel}")
    root=Path(root).resolve();p=root/rel
    for part in [p,*p.parents]:
        if part==root:break
        require(not part.is_symlink() and not getattr(part,"is_junction",lambda:False)(),f"Symlink or junction: {part}")
    require(p.resolve().is_relative_to(root),"Path escape")
    return p
def verify_release(release):
    release=Path(release);m=read(release/"manifest.json");require(m["schema"]=="doxy.completion.1","Unknown release schema")
    seen=set()
    for entry in m["files"]:
        rel=entry["path"];require(rel.startswith(PREFIXES) and rel not in seen,"Unexpected/duplicate payload path")
        seen.add(rel);p=location(release/"payload",rel);require(p.is_file() and sha(p.read_bytes())==entry["sha256"],"Payload hash mismatch: "+rel)
    actual={p.relative_to(release/"payload").as_posix() for p in (release/"payload").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    require(actual==seen,"Unexpected payload files")
    source_names=set()
    for item in m["private_sources"]:
        name=item["path"];require(re.fullmatch(r"[A-Za-z0-9_.-]+\.pdf",name) and name not in source_names,"Unexpected private source")
        source_names.add(name);p=location(release/"private_sources",name)
        require(p.is_file() and sha(p.read_bytes())==item["sha256"],"Source hash mismatch: "+name)
    require({p.name for p in (release/"private_sources").iterdir()}==source_names,"Unexpected private files")
    return m
def git(repo,*args):
    return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.STDOUT,timeout=90)
def repo_check(repo):
    require(git(repo,"rev-parse","--is-inside-work-tree").strip()==b"true","Not a Git worktree")
    require(Path(git(repo,"rev-parse","--show-toplevel").decode().strip()).resolve()==Path(repo).resolve(),"Root is not Git repository root")
    git(repo,"cat-file","-e",COMMIT+"^{commit}")
def plan(repo,m):
    rows=[]
    for f in m["files"]:
        p=location(repo,f["path"]);require(not p.exists() or p.is_file(),"Not a file: "+f["path"])
        data=p.read_bytes() if p.exists() else None
        if data is None:state="create"
        elif sha(data)==f["sha256"] or normalized(data)==f["lf_sha256"]:state="unchanged"
        elif sha(data)==f.get("before_sha256") or normalized(data)==f.get("before_lf_sha256"):state="replace"
        else:state="conflict"
        rows.append({"path":f["path"],"state":state,"original_sha256":sha(data) if data is not None else None,"sha256":f["sha256"]})
    return rows
def assert_no_conflicts(rows):
    conflicts=[r["path"] for r in rows if r["state"]=="conflict"]
    require(not conflicts,"STOP unrecognized local changes (not overwritten): "+", ".join(conflicts))
def pid_alive(pid):
    require(type(pid)==int and pid>0,"Invalid process ID")
    if os.name=="nt":
        from ctypes import wintypes
        k=ctypes.WinDLL("kernel32",use_last_error=True);k.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD);k.OpenProcess.restype=wintypes.HANDLE
        k.WaitForSingleObject.argtypes=(wintypes.HANDLE,wintypes.DWORD);k.WaitForSingleObject.restype=wintypes.DWORD;k.CloseHandle.argtypes=(wintypes.HANDLE,)
        h=k.OpenProcess(0x00100000,False,pid)
        if not h:
            error=ctypes.get_last_error()
            if error==87:return False
            raise RuntimeError(f"Cannot safely inspect PID {pid}: {error}")
        try:return k.WaitForSingleObject(h,0)!=0
        finally:k.CloseHandle(h)
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True
def quiet(ntd,work):
    for p,label in ((Path(ntd)/"worker_status.json","NTD worker"),(Path(work)/"service.json","Doxy Core")):
        if p.exists():
            obj=read(p)
            if obj.get("state")=="running" and pid_alive(obj.get("pid")):raise ValueError(f"{label} is running. Stop it normally and retry.")
def disjoint(*paths):
    dirs=[Path(p).resolve() for p in paths]
    for i,p in enumerate(dirs):
        for q in dirs[i+1:]:require(not p.is_relative_to(q) and not q.is_relative_to(p),"Repository, NTD and Work must be separate")
def backup_and_apply(repo,release,rows,backup):
    repo=Path(repo);release=Path(release);backup=Path(backup);backup.mkdir(parents=True,exist_ok=False)
    changes=[r for r in rows if r["state"]!="unchanged"];assert_no_conflicts(changes)
    # Back up known files and ensure plan has not changed before touching repository.
    for r in changes:
        dest=location(repo,r["path"]);actual=sha(dest.read_bytes()) if dest.exists() else None
        require(actual==r["original_sha256"],"Local file changed after preview: "+r["path"])
        if actual:
            q=location(backup,r["path"]);q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,q);require(sha(q.read_bytes())==actual,"Backup mismatch")
    write(backup/"manifest.json",{"state":"verified","files":changes})
    applied=[]
    try:
        for r in changes:
            dest=location(repo,r["path"]);source=location(release/"payload",r["path"]);data=source.read_bytes()
            require(sha(data)==r["sha256"],"Payload changed")
            dest.parent.mkdir(parents=True,exist_ok=True)
            actual=sha(dest.read_bytes()) if dest.exists() else None;require(actual==r["original_sha256"],"Local file changed: "+r["path"])
            # exclusive create for new files, atomic replace for verified predecessors
            q=dest.with_name("."+dest.name+"."+uuid.uuid4().hex)
            try:
                q.write_bytes(data)
                if r["state"]=="create":
                    if os.name=="nt":os.rename(q,dest) # Windows fails if destination exists
                    else:os.link(q,dest)
                else:os.replace(q,dest)
                applied.append(r)
            finally:
                if q.exists():q.unlink()
            require(sha(dest.read_bytes())==r["sha256"],"Install hash mismatch")
    except Exception:
        for r in reversed(applied):
            dest=location(repo,r["path"])
            if not dest.is_file() or sha(dest.read_bytes())!=r["sha256"]:continue
            if r["state"]=="create":dest.unlink()
            else:
                src=location(backup,r["path"]);require(sha(src.read_bytes())==r["original_sha256"],"Backup changed")
                shutil.copy2(src,dest)
        raise
    write(backup/"result.json",{"state":"installed","changes":changes})
    return backup
def subprocess_run(args,env,cwd=None):
    subprocess.run([str(x) for x in args],check=True,cwd=cwd,env=env)
def main():
    p=argparse.ArgumentParser();p.add_argument("--release",type=Path,required=True);p.add_argument("--repo",type=Path,required=True);p.add_argument("--ntd",type=Path,required=True);p.add_argument("--work",type=Path,required=True);p.add_argument("--apply",action="store_true");p.add_argument("--rebuild-runtime",action="store_true");a=p.parse_args()
    for k in ("release","repo","ntd","work"):setattr(a,k,getattr(a,k).resolve())
    disjoint(a.repo,a.ntd,a.work);repo_check(a.repo);m=verify_release(a.release);rows=plan(a.repo,m)
    for r in rows:print(f"{r['state'].upper():10} {r['path']}",flush=True)
    assert_no_conflicts(rows)
    print("PREVIEW:",{s:sum(r["state"]==s for r in rows) for s in ("create","replace","unchanged")},flush=True)
    if not a.apply:print("PREVIEW PASSED; no repository or NTD changes");return
    quiet(a.ntd,a.work)
    adapter=a.release/"payload/tools/ntd_adapter_v11";bridge=a.release/"payload/tools/ntd_curated_v1";core=a.release/"payload/tools/doxy_core_v02"
    sys.path.insert(0,str(adapter))
    import runtime_setup as runtime
    exe=runtime.prepare(a.ntd,sys.executable,adapter/"requirements.txt",rebuild=a.rebuild_runtime)
    env=runtime.environment(a.ntd)
    runtime.test_adapter(exe,adapter,a.ntd)
    subprocess_run([exe,"-m","unittest","-v","test_core","test_review"],env,core)
    subprocess_run([exe,"-m","unittest","-v","test_completion"],env,Path(__file__).parent)
    # Private input files remain outside repository. Existing archive is never regenerated.
    archive=a.ntd/"curated/CKTI10002"/COMMIT[:7]
    quiet(a.ntd,a.work)
    if not archive.exists():
        require(not (a.ntd/"curated/registry.json").exists(),"Archive missing while curated registry exists; do not reconstruct automatically")
        subprocess_run([exe,bridge/"curated_bridge.py","--workspace",a.ntd,"--adapter",adapter,"install","--repo",a.repo,"--sources",a.release/"private_sources"],env)
    subprocess_run([exe,Path(__file__).parent/"verify_components.py","--repo",a.repo,"--ntd",a.ntd,"--work",a.work,"--adapter",adapter,"--bridge",bridge,"--core",core],env)
    quiet(a.ntd,a.work)
    a.work.mkdir(parents=True,exist_ok=True)
    # SQLite backup uses the existing Core helper and does not copy service secrets.
    subprocess_run([exe,core/"backup_core.py","--work",a.work],env)
    backup=a.work/"backups"/("completion_"+uuid.uuid4().hex)
    backup_and_apply(a.repo,a.release,rows,backup)
    final=plan(a.repo,m);require(all(x["state"]=="unchanged" for x in final),"Final code check failed")
    subprocess_run([exe,a.repo/"tools/doxy_core_v02/check_core.py","--repo",a.repo,"--ntd",a.ntd,"--work",a.work],env)
    print("SUCCESS: ALL THREE COMPONENTS VERIFIED AND INSTALLED; NORMATIVE_RELEASE=blocked",flush=True);print("CODE BACKUP:",backup,flush=True)
if __name__=="__main__":
    try:main()
    except Exception as e:print("STOP:",str(e),file=sys.stderr);raise SystemExit(1)
