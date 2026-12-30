"""Verified nondestructive migration from existing storage; stdlib only."""
import argparse, hashlib, json, os, shutil, tempfile
from pathlib import Path
def hashfile(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
def migrate(source,dest):
    source=source.resolve();dest=dest.resolve()
    if source==dest or not source.exists():return {"copied":0,"already_present":0,"source_exists":source.exists()}
    if source.is_relative_to(dest) or dest.is_relative_to(source):raise ValueError("Storage directories overlap")
    files=[]
    for p in source.rglob("*"):
        if p.is_symlink():raise ValueError("Symlink in old storage: "+str(p))
        if p.is_file():files.append((p,dest/p.relative_to(source),hashfile(p)))
    conflicts=[str(q) for _,q,h in files if q.exists() and (not q.is_file() or hashfile(q)!=h)]
    if conflicts:raise ValueError("Existing destination differs; no files copied: "+str(conflicts[:20]))
    copied=0
    for p,q,h in files:
        if q.exists():continue
        q.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(prefix=".migrate-",dir=q.parent);os.close(fd);tmp=Path(tmp)
        try:
            shutil.copy2(p,tmp)
            if hashfile(tmp)!=h or hashfile(p)!=h:raise ValueError("Source changed during migration: "+str(p))
            if q.exists():
                if hashfile(q)!=h:raise ValueError("Destination changed: "+str(q))
            else:os.replace(tmp,q);copied+=1
        finally:
            if tmp.exists():tmp.unlink()
    if any(hashfile(q)!=h or hashfile(p)!=h for p,q,h in files):raise ValueError("Final verification failed")
    return {"copied":copied,"already_present":len(files)-copied,"source_exists":True,"verified_files":len(files),"source_retained":True}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("source",type=Path);p.add_argument("destination",type=Path);a=p.parse_args()
    print(json.dumps(migrate(a.source,a.destination)))
