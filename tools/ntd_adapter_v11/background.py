"""Local durable jobs, reports and weekly monitor for Doxy NTD."""
from __future__ import annotations
import argparse, datetime as dt, html, json, os, re, shutil, subprocess, sys, tempfile, time, uuid
from pathlib import Path
import adapter, semantic, audit, ai_review, report_ru, visual, vision_review, knowledge, revisions, monitor_sources

DEFAULT_DAYS=7
DEFAULT_ROOT=r"D:\Doxy_NTD"
def workspace():return Path(os.environ.get("DOXY_NTD_WORKSPACE",DEFAULT_ROOT))
def settings(root):
    p=root/"settings.json"
    d=adapter.read(p) if p.exists() else {}
    days=d.get("monitor_interval_days",DEFAULT_DAYS)
    if type(days) is not int or not 1<=days<=365:raise ValueError("Monitor interval must be 1–365 whole days")
    return {"monitor_interval_days":days,"monitor_enabled":bool(d.get("monitor_enabled",True)),"ocr_language":str(d.get("ocr_language","rus+eng"))}
def prepare(root):
    for p in ("jobs/pending","jobs/running","jobs/done","jobs/staging","jobs/rejected","reports","logs","monitor","inbox","temp"):(root/p).mkdir(parents=True,exist_ok=True)
    if not (root/"settings.json").exists():adapter.jsonwrite(root/"settings.json",settings(root))
def enqueue(root,paths):
    prepare(root)
    job=uuid.uuid4().hex;tmp=root/"jobs/staging"/job;tmp.mkdir()
    try:
        entries=[]
        for i,p in enumerate(map(Path,paths)):
            if not p.is_file() or p.suffix.lower() not in adapter.SUPPORTED:raise ValueError("Unsupported input: "+p.name)
            if p.stat().st_size>adapter.LIMIT:raise ValueError("Source exceeds 100 MiB: "+p.name)
            # Preserve original filename; separate subdirectory prevents collisions.
            dest=tmp/f"{i:04d}"/p.name;dest.parent.mkdir();shutil.copy2(p,dest)
            entries.append({"file":str(dest.relative_to(tmp)),"original_name":p.name,"source_sha256":adapter.sha(dest.read_bytes())})
        if not entries:raise ValueError("No inputs")
        adapter.jsonwrite(tmp/"job.json",{"id":job,"submitted_at":adapter.now(),"files":entries})
        os.replace(tmp,root/"jobs/pending"/job);return job
    finally:
        if tmp.exists():shutil.rmtree(tmp)
def report(root,job,results,kind="import"):
    success=sum(r.get("state") in ("extracted_unverified","semantic_candidates_unverified","audit_structural_pass_unverified","unchanged","changed","first_observation","knowledge_indexed_unverified","revision_indexed_unverified") for r in results)
    errors=sum(r.get("state")=="error" for r in results)
    quarantined=sum(r.get("state") in ("quarantined","semantic_quarantine","audit_quarantine","knowledge_partial","revision_partial") for r in results)
    payload={"schema":"doxy.ntd.background_report.v1","job_id":job,"kind":kind,"completed_at":adapter.now(),"summary":{"total":len(results),"processed":success,"quarantined":quarantined,"errors":errors},"results":results,"normative_release":"blocked"}
    out=root/"reports";out.mkdir(exist_ok=True,parents=True)
    j=out/f"{kind}_{job}.json";h=j.with_suffix(".html")
    tmp=h.with_name("."+h.name+"."+uuid.uuid4().hex+".tmp")
    try:
        tmp.write_text(report_ru.render(payload),encoding="utf-8");os.replace(tmp,h)
    finally:
        if tmp.exists():tmp.unlink()
    adapter.jsonwrite(j,payload);return h,payload
def notify(root,h,payload):
    # Independent desktop popup: acknowledgement never blocks the worker.
    if os.name!="nt":return
    s=payload["summary"];message=f"Всего: {s['total']} | Обработано: {s['processed']} | Карантин: {s['quarantined']} | Ошибки: {s['errors']}"
    launch(root,[str(Path(__file__).with_name("notify.py")),str(h),message])
def launch(root,args):
    exe=Path(sys.executable)
    if os.name=="nt" and exe.with_name("pythonw.exe").exists():exe=exe.with_name("pythonw.exe")
    log=root/"logs"/"background.log";log.parent.mkdir(exist_ok=True,parents=True)
    with log.open("ab") as f:
        return subprocess.Popen([str(exe),*args],stdin=subprocess.DEVNULL,stdout=f,stderr=f,close_fds=True,creationflags=(subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP) if os.name=="nt" else 0,start_new_session=os.name!="nt",cwd=str(Path(__file__).parent))
class WorkerLock:
    def __init__(self,root):self.path=root/"worker.lock";self.f=None
    def __enter__(self):
        self.f=self.path.open("a+b");self.f.seek(0,2)
        if self.f.tell()==0:self.f.write(b"0");self.f.flush()
        self.f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt;msvcrt.locking(self.f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(self.f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:self.f.close();self.f=None;raise RuntimeError("Worker already running")
        return self
    def __exit__(self,*_):
        if self.f:
            self.f.close()
def reject_job(root,p,detail,send=notify):
    # Preserve malformed/conflicting queue material; never follow paths from a corrupt descriptor.
    dest=root/"jobs/rejected"/(p.name+"-"+uuid.uuid4().hex)
    os.replace(p,dest)
    result={"filename":p.name,"state":"error","detail":detail,"rejected_job":dest.name}
    h,payload=report(root,uuid.uuid4().hex,[result],"import")
    try:send(root,h,payload)
    except Exception as e:print("Notification failed:",e,flush=True)
def recover(root,send=notify):
    for p in sorted((root/"jobs/running").iterdir()):
        if not p.is_dir():
            reject_job(root,p,"Invalid running queue entry",send);continue
        if (root/"jobs/pending"/p.name).exists() or (root/"jobs/done"/p.name).exists():
            reject_job(root,p,"Conflicting queue ID; preserved for review",send)
        else:os.replace(p,root/"jobs/pending"/p.name)

def validated_job(running):
    if not re.fullmatch(r"[a-f0-9]{32}",running.name):raise ValueError("Invalid job ID")
    job=adapter.read(running/"job.json")
    if job.get("id")!=running.name or not isinstance(job.get("files"),list) or not job["files"]:raise ValueError("Invalid job descriptor")
    seen=set()
    for f in job["files"]:
        if not isinstance(f,dict) or not isinstance(f.get("file"),str) or not isinstance(f.get("original_name"),str):raise ValueError("Invalid job file entry")
        name=f["original_name"];rel=Path(f["file"]);path=(running/rel).resolve()
        if not name or Path(name).name!=name or rel.is_absolute() or not path.is_relative_to(running.resolve()) or path.name!=name or path in seen:raise ValueError("Invalid or duplicate job path")
        if f.get("source_sha256") is not None and not re.fullmatch(r"[a-f0-9]{64}",f["source_sha256"]):raise ValueError("Invalid job source hash")
        seen.add(path)
    return job

def resume_result(root,item,source_hash):
    # Reuse a completed result only if actual source and generated layers still match.
    if item.get("source_sha256")!=source_hash:return None
    r=item.get("result")
    if not isinstance(r,dict):return None
    if r.get("state")=="error":return None
    try:
        p=root/"packages"/source_hash;pm=adapter.verify(p)
        if pm["source_sha256"]!=source_hash or r.get("source_id")!=pm["source_id"]:return None
        sp=root/"semantic/v11"/source_hash;ap=root/"audit/v11"/source_hash;vp=root/"visual/v11"/source_hash
        bh=adapter.sha((p/"manifest.json").read_bytes());sh=adapter.sha((sp/"manifest.json").read_bytes());ah=adapter.sha((ap/"manifest.json").read_bytes())
        sm=semantic.verify(sp);am=audit.verify(ap,bh,sh);vm=visual.verify(vp,bh,sh,ah)
        if sm["base_package_sha256"]!=bh or r.get("state")!=am["state"] or r.get("visual_state")!=vm["state"]:return None
        return r
    except Exception:return None

def process_one(root,send=notify,stop=None):
    pending=sorted((root/"jobs/pending").iterdir(),key=lambda p:p.stat().st_mtime)
    if not pending:return False
    p=pending[0];running=root/"jobs/running"/p.name
    if running.exists() or (root/"jobs/done"/p.name).exists() or not p.is_dir():
        reject_job(root,p,"Invalid or conflicting pending queue entry",send);return True
    os.replace(p,running)
    try:job=validated_job(running)
    except Exception as e:reject_job(root,running,str(e),send);return True
    jobhash=adapter.sha((running/"job.json").read_bytes());checkpoint=running/"progress.json";completed={}
    if checkpoint.exists():
        try:
            progress=adapter.read(checkpoint)
            if progress.get("job_sha256")!=jobhash or not isinstance(progress.get("completed"),dict):raise ValueError("Checkpoint does not match job")
            completed=progress["completed"]
        except Exception:
            os.replace(checkpoint,running/("progress.invalid-"+uuid.uuid4().hex+".json"))
    results=[]
    for i,f in enumerate(job["files"]):
        if stop is not None and stop.exists():
            # Running directory and per-file checkpoints remain recoverable.
            return True
        path=(running/f["file"]).resolve();result={"filename":f["original_name"]};source_hash=None
        try:
            if not path.is_file() or path.stat().st_size>adapter.LIMIT:raise ValueError("Missing or oversized queued source")
            source_hash=adapter.sha(path.read_bytes())
            if f.get("source_sha256") and f["source_sha256"]!=source_hash:raise ValueError("Queued source changed after submission")
            previous=resume_result(root,completed.get(str(i),{}),source_hash)
            if previous is not None:
                result=previous
            else:
                m=adapter.package(root,path,settings(root)["ocr_language"])
                if m["source_sha256"]!=source_hash:raise ValueError("Source changed during processing")
                result.update(state=m["state"],designation=m["designation_candidate"],counts=m["counts"],source_id=m["source_id"],package=f"packages/{m['source_sha256']}",issues=m["issues"])
                sem=semantic.analyze(root/"packages"/m["source_sha256"],root)
                result.update(semantic_state=sem["state"],semantic_metrics=sem["metrics"],semantic_issues=sem["issues"])
                if sem["state"]=="semantic_quarantine":result["state"]="quarantined"
                checked=audit.analyze(root/"packages"/m["source_sha256"],root)
                attach_audit(result,checked);attach_visual(root,m["source_sha256"],result);attach_ai(root,m["source_sha256"],result)
        except Exception as e:result.update(state="error",detail=str(e))
        results.append(result);completed[str(i)]={"source_sha256":source_hash,"result":result}
        adapter.jsonwrite(checkpoint,{"schema":"doxy.ntd.job_progress.v1","job_sha256":jobhash,"completed":completed,"updated_at":adapter.now()})
    try:adapter.reconcile(root)
    except Exception as e:results.append({"filename":"registry.json","state":"error","detail":str(e)})
    h,payload=report(root,job["id"],results)
    os.replace(running,root/"jobs/done"/running.name)
    try:send(root,h,payload)
    except Exception as e:print("Notification failed:",e,flush=True)
    return True
def attach_audit(result,m):
    result.update(state=m["state"],audit_state=m["state"],audit_metrics=m["metrics"],audit_checks=m["checks"],audit_issues=m["issues"])
def ai_key(root,digest,cfg):
    h=adapter.sha((root/"audit/v11"/digest/"manifest.json").read_bytes())
    return adapter.sha(json.dumps([h,cfg],sort_keys=True).encode())
def attach_ai(root,digest,result):
    try:
        cfg=ai_review.config(root)
        if not cfg:return False
        key=ai_key(root,digest,cfg);p=root/"ai_reviews/v11"/digest/"attempts.json"
        old=adapter.read(p) if p.exists() else {}
        if key in old:return False
        response=ai_review.run(root,digest,cfg)
        old[key]={"time":adapter.now(),"errors":response["errors"]};adapter.jsonwrite(p,old)
        result["ai"]=response;return True
    except Exception as e:
        result["ai"]={"reviewed":0,"errors":1,"results":[{"state":"error","detail":str(e)}]};return False
def upgrade_one(root,send=notify):
    """Build missing v0.4 audit, retaining immutable extraction and v0.3 layers."""
    attempts=root/"audit"/"attempts_v11.json"
    old=adapter.read(attempts) if attempts.exists() else {}
    for pkg in sorted((root/"packages").glob("[0-9a-f]*")):
        if not (pkg/"manifest.json").is_file():continue
        fingerprint=adapter.sha((pkg/"manifest.json").read_bytes())
        target=root/"audit"/"v11"/pkg.name
        if target.exists() or old.get(pkg.name)==fingerprint:continue
        result={"filename":pkg.name}
        try:
            m=adapter.verify(pkg);result.update(filename=m["source_original_name"],designation=m["designation_candidate"],counts=m["counts"])
            if m["kind"] in ("catalog","catalog_page"):continue
            sem=semantic.analyze(pkg,root);result.update(semantic_state=sem["state"],semantic_metrics=sem["metrics"],semantic_issues=sem["issues"])
            checked=audit.analyze(pkg,root);attach_audit(result,checked);attach_visual(root,pkg.name,result);attach_ai(root,pkg.name,result)
        except Exception as e:result.update(state="error",detail=str(e))
        h,payload=report(root,uuid.uuid4().hex,[result],"audit")
        old[pkg.name]=fingerprint;adapter.jsonwrite(attempts,old)
        try:send(root,h,payload)
        except Exception as e:print("Notification failed:",e,flush=True)
        return True
    return False
def review_existing_one(root,send=notify):
    try:cfg=ai_review.config(root)
    except Exception as e:print("AI configuration:",str(e),flush=True);return False
    if not cfg:return False
    for target in sorted((root/"audit/v11").glob("[0-9a-f]*")):
        try:
            digest=target.name;p=root/"ai_reviews/v11"/digest/"attempts.json"
            if p.exists() and ai_key(root,digest,cfg) in adapter.read(p):continue
            pkg=root/"packages"/digest;m=adapter.verify(pkg);checked=audit.analyze(pkg,root)
            res={"filename":m["source_original_name"],"designation":m["designation_candidate"]}
            attach_audit(res,checked)
            if attach_ai(root,digest,res):
                h,payload=report(root,uuid.uuid4().hex,[res],"ai");send(root,h,payload);return True
        except Exception as e:print("AI review:",str(e),flush=True)
    return False

def attach_visual(root,digest,result):
    m=visual.analyze(root/"packages"/digest,root)
    result.update(visual_state=m["state"],visual_metrics=m["metrics"],visual_gallery=f"../visual/v11/{digest}/gallery.html")
    try:
        cfg=vision_review.config(root)
        result["vision_configured"]=bool(cfg)
        if cfg:
            st=vision_review.state(root,digest,cfg)
            if st:result["vision"]=st
    except Exception as e:result["vision_config_error"]=str(e)
    return m

def visual_upgrade_one(root,send=notify):
    attempts=root/"visual"/"attempts_v11.json";old=adapter.read(attempts) if attempts.exists() else {}
    for layer in sorted((root/"audit/v11").glob("[0-9a-f]*")):
        d=layer.name
        if not (layer/"manifest.json").is_file():continue
        fingerprint=adapter.sha((layer/"manifest.json").read_bytes())
        if (root/"visual/v11"/d).exists() or old.get(d)==fingerprint:continue
        result={"filename":d}
        try:
            pkg=root/"packages"/d;m=adapter.verify(pkg);result.update(filename=m["source_original_name"],designation=m["designation_candidate"])
            checked=audit.analyze(pkg,root);attach_audit(result,checked);attach_visual(root,d,result)
        except Exception as e:result.update(state="error",detail=str(e))
        h,payload=report(root,uuid.uuid4().hex,[result],"visual")
        old[d]=fingerprint;adapter.jsonwrite(attempts,old)
        try:send(root,h,payload)
        except Exception as e:print("Notification failed:",e,flush=True)
        return True
    return False

def vision_tick(root,send=notify,caller=vision_review.call):
    try:cfg=vision_review.config(root)
    except Exception as e:print("Vision configuration:",str(e),flush=True);return False
    if not cfg:return False
    for layer in sorted((root/"visual/v11").glob("[0-9a-f]*")):
        try:
            d=layer.name
            old=vision_review.state(root,d,cfg)
            if old and old["state"]=="completed":continue
            progress=vision_review.step(root,d,cfg,caller)
            if progress is None:continue
            if progress["state"] in ("completed","waiting_for_model","paused"):
                pkg=root/"packages"/d;m=adapter.verify(pkg);checked=audit.analyze(pkg,root)
                res={"filename":m["source_original_name"],"designation":m["designation_candidate"]}
                attach_audit(res,checked);attach_visual(root,d,res);res["vision"]=progress
                review_dir=vision_review.directory(root,d,cfg)
                res["vision_results"]=[adapter.read(p) for p in sorted(review_dir.glob("visual_*.json"))]
                h,payload=report(root,uuid.uuid4().hex,[res],"vision")
                try:send(root,h,payload)
                except Exception as e:print("Notification failed:",e,flush=True)
            return True
        except Exception as e:print("Vision review:",str(e),flush=True)
    return False

def knowledge_tick(root,send=notify,force=False):
    request=root/"knowledge"/"rebuild.request"
    if request.exists():
        force=True;request.unlink()
    failure=root/"knowledge"/"build_failure.json"
    try:fp=knowledge.fingerprint(knowledge.inventory(root))
    except Exception:fp="unavailable"
    if failure.exists() and not force:
        try:
            last=adapter.read(failure)
            if last["fingerprint"]==fp and dt.datetime.now(dt.timezone.utc)<dt.datetime.fromisoformat(last["retry_at"]):return False
        except Exception:pass
    try:
        m,changed=knowledge.build(root,force=force)
        if failure.exists():failure.unlink()
        if not changed:return False
        state="knowledge_partial" if m["metrics"]["knowledge_integrity_errors"] or m["metrics"]["knowledge_pending"] or m["metrics"]["knowledge_quarantined"] else "knowledge_indexed_unverified"
        result={"filename":"Междокументная база знаний","state":state,"knowledge_metrics":m["metrics"],"knowledge_reference_states":m["reference_states"],"knowledge_errors":m["errors"],"detail":"Снимок "+m["generation"]}
    except Exception as e:
        adapter.jsonwrite(failure,{"fingerprint":fp,"retry_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=15)).isoformat(),"detail":str(e)})
        result={"filename":"Междокументная база знаний","state":"error","detail":str(e)}
    h,payload=report(root,uuid.uuid4().hex,[result],"knowledge")
    try:send(root,h,payload)
    except Exception as e:print("Notification failed:",e,flush=True)
    return True

def revision_tick(root,send=notify,force=False):
    request=root/"revisions"/"rebuild.request"
    if request.exists():force=True;request.unlink()
    failure=root/"revisions"/"build_failure.json"
    try:
        # Knowledge snapshot must be current; no incorrect revision rebuild on a stale index.
        _,km=knowledge.snapshot(root,check_files=False,check_current=True)
        fp=revisions.h([km["inventory_sha256"],revisions.observation_inventory(root)])
    except Exception:return False
    if failure.exists() and not force:
        try:
            last=adapter.read(failure)
            if last["fingerprint"]==fp and dt.datetime.now(dt.timezone.utc)<dt.datetime.fromisoformat(last["retry_at"]):return False
        except Exception:pass
    try:
        m,changed=revisions.build(root,force=force)
        if failure.exists():failure.unlink()
        if not changed:return False
        v=m["metrics"]
        state="revision_partial" if v["revision_errors"] or v["revision_groups_held"] or v["revision_unidentified"] else "revision_indexed_unverified"
        result={"filename":"Редакции и изменения","state":state,"revision_metrics":v,"revision_gallery":f"../revisions/v11/generations/{m['generation']}/index.html","detail":"Снимок "+m["generation"]}
    except Exception as e:
        adapter.jsonwrite(failure,{"fingerprint":fp,"retry_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=15)).isoformat(),"detail":str(e)})
        result={"filename":"Редакции и изменения","state":"error","detail":str(e)}
    h,payload=report(root,uuid.uuid4().hex,[result],"revisions")
    try:send(root,h,payload)
    except Exception as e:print("Notification failed:",e,flush=True)
    return True

def schedule(root,now=None):
    now=now or dt.datetime.now(dt.timezone.utc)
    p=root/"monitor"/"schedule.json"
    st=adapter.read(p) if p.exists() else {"first_started_at":now.isoformat(),"last_attempt_at":None}
    anchor=dt.datetime.fromisoformat(st["last_attempt_at"] or st["first_started_at"])
    due=anchor+dt.timedelta(days=settings(root)["monitor_interval_days"])
    st["next_due_at"]=due.isoformat()
    adapter.jsonwrite(p,st)
    return st,now>=due
def monitor_tick(root,now=None,poller=adapter.poll,send=notify):
    now=now or dt.datetime.now(dt.timezone.utc);st,due=schedule(root,now)
    request=root/"monitor"/"check_now.request"
    if not settings(root)["monitor_enabled"] and not request.exists():return False
    if not due and not request.exists():return False
    if request.exists():request.unlink()
    # Persist attempted start BEFORE network access so restarts do not hammer sources.
    st["last_attempt_at"]=now.isoformat();adapter.jsonwrite(root/"monitor"/"schedule.json",st)
    schedule(root,now)
    try:
        event_dir=root/"monitor"/"events"
        before={p.name for p in event_dir.glob("*.json")}
        entries=poller(root,monitor_sources.merged(root))
        if not ({p.name for p in event_dir.glob("*.json")}-before):
            obs_id=uuid.uuid4().hex;adapter.jsonwrite(event_dir/(obs_id+".json"),{"schema":"doxy.ntd.monitor.observation.v1","id":obs_id,"created_at":adapter.now(),"results":entries})
        results=[{"id":r.get("id"),"state":r["result"],"detail":r.get("detail") or r.get("url",""),"evidence":r} for r in entries]
    except Exception as e:results=[{"id":"monitor","state":"error","detail":str(e)}]
    h,payload=report(root,uuid.uuid4().hex,results,"monitor")
    if any(r["state"]!="unchanged" for r in results):
        try:send(root,h,payload)
        except Exception as e:print("Notification failed:",e,flush=True)
    return True
def inbox_tick(root,observations):
    """Wait for two identical stat observations, queue once per file content."""
    ledger_path=root/"jobs"/"inbox_ledger.json"
    ledger=adapter.read(ledger_path) if ledger_path.exists() else {}
    current={}
    for p in (root/"inbox").iterdir():
        if not p.is_file() or p.suffix.lower() not in adapter.SUPPORTED:continue
        try:
            st=p.stat();signature=[st.st_size,st.st_mtime_ns];current[p.name]=signature
            if observations.get(p.name)!=signature:continue
            if ledger.get(p.name,{}).get("signature")==signature:continue
            if st.st_size>adapter.LIMIT:continue
            h=adapter.sha(p.read_bytes())
            if ledger.get(p.name,{}).get("sha256")!=h:
                job=enqueue(root,[p])
                ledger[p.name]={"signature":signature,"sha256":h,"job":job}
            else:ledger[p.name]["signature"]=signature
            adapter.jsonwrite(ledger_path,ledger)
        except Exception as e:print("Inbox:",p.name,repr(e),flush=True)
    return current
def run(root,send=notify,sleep_seconds=2):
    prepare(root)
    try:
        with WorkerLock(root):
            recover(root,send=send);stop=root/"stop.request";observations={};last_knowledge=-1e9;startup=True;knowledge_dirty=False
            if stop.exists():stop.unlink()
            try:
                while not stop.exists():
                    adapter.jsonwrite(root/"worker_status.json",{"state":"running","pid":os.getpid(),"adapter_version":"1.1","updated_at":adapter.now()})
                    try:
                        observations=inbox_tick(root,observations)
                        processed=process_one(root,send=send,stop=stop)
                        if processed:knowledge_dirty=True
                        if not stop.exists() and ((knowledge_dirty and not any((root/"jobs/pending").iterdir())) or time.monotonic()-last_knowledge>=30 or (root/"knowledge/rebuild.request").exists() or (root/"revisions/rebuild.request").exists()):
                            force=False
                            if startup:
                                try:knowledge.snapshot(root,check_files=True)
                                except Exception:force=True
                                startup=False
                            knowledge_tick(root,send=send,force=force);revision_tick(root,send=send,force=force);last_knowledge=time.monotonic();knowledge_dirty=False
                        if not processed and not stop.exists():
                            upgraded=upgrade_one(root,send=send)
                            if not upgraded and not stop.exists():upgraded=visual_upgrade_one(root,send=send)
                            if upgraded:knowledge_dirty=True
                            if not upgraded and knowledge_dirty and not stop.exists():
                                knowledge_tick(root,send=send);revision_tick(root,send=send);last_knowledge=time.monotonic();knowledge_dirty=False
                            if not upgraded and not stop.exists():
                                if not vision_tick(root,send=send) and not stop.exists():review_existing_one(root,send=send)
                        if not stop.exists() and monitor_tick(root,send=send):
                            knowledge_tick(root,send=send);revision_tick(root,send=send);last_knowledge=time.monotonic()
                    except Exception as e:print("Worker iteration:",repr(e),flush=True)
                    time.sleep(sleep_seconds)
            finally:
                adapter.jsonwrite(root/"worker_status.json",{"state":"stopped","adapter_version":"1.1","updated_at":adapter.now()})
    except RuntimeError as e: print(e,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,default=workspace());a=p.parse_args()
    run(a.workspace)
