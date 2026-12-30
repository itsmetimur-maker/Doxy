"""Non-destructive online SQLite backup; no service credentials."""
import argparse,contextlib,sqlite3,shutil,uuid
from pathlib import Path
import core
def backup(work):
    work=Path(work).resolve();files=[work/n for n in ("core.sqlite3","reviews.sqlite3") if (work/n).is_file()]
    if not files:return None
    target=work/"backups"/("core_v02_"+uuid.uuid4().hex)
    target.mkdir(parents=True,exist_ok=False)
    for p in files:
        dest=target/p.name
        with contextlib.closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=10)) as src,contextlib.closing(sqlite3.connect(dest)) as out:
            src.backup(out)
            core.require(out.execute("PRAGMA quick_check").fetchall()==[("ok",)],"Backup integrity failed")
    if (work/"model.json").is_file():shutil.copy2(work/"model.json",target/"model.json")
    core.json_write(target/"manifest.json",{"created":core.now(),"files":{p.name:core.source_hash(p) for p in target.iterdir() if p.is_file()},"state":"verified"})
    return target
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--work",required=True);a=p.parse_args()
    print("BACKUP:",backup(a.work) or "No prior database")
