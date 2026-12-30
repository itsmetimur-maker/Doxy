"""Immutable stage-9.7 archive and federated Doxy retrieval; never activates normative text."""
import argparse,collections,hashlib,json,os,re,shutil,subprocess,sys,tempfile,uuid
from pathlib import Path
COMMIT="7be646d58947122eacaac286741cb2077ffbadde"
BASELINE_HASH="8ded9caa7ea8bd20f6eb9a8cd0105aa785ee728bb229729ce155c71181ad7772"
DOC="СТО ЦКТИ 10.002-2007"
TX="text/STO_CKTI_10_002_2007_text_scan_v8/"
SOURCE_HASHES={
 "STO_CKTI_10_002_2007.pdf":"9f1569965a0046f7e5d8785c0dc99d9059afee8fa6128d7a5635faab949006d8",
 "Amendment_06.pdf":"afefcc065b765b9a40c3a62fb48d331274b11394979d9fceb91f8044696d52d0",
 "standarty-organizacii-sto-2026.pdf":"0508b81f9ffb7c389b40a42b40193cced770aa4f15ef05841d03b8a44ca2bce2",
 "novye-dokumenty-izmeneniya-popravki.pdf":"ab8fc9a22bda702114ef3d7e1e3cd8170492504e6bfb6aff75f5a0d4c97838f5",
 "izmeneniya-05.2026.pdf":"ac3972eadbda04df99544fd10c9de22d78e7458562f300271ef3d03009c867e2"}
def check(v,msg):
    if not v:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def write(p,obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name("."+p.name+"."+uuid.uuid4().hex)
    try:t.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8");os.replace(t,p)
    finally:
        if t.exists():t.unlink()
def safe(root,rel):
    root=Path(root).resolve();p=Path(rel)
    check(not p.is_absolute() and ".." not in p.parts and "\\" not in str(rel) and ":" not in str(rel),"unsafe path: "+str(rel))
    q=(root/p).resolve();check(q.is_relative_to(root),"path escape");return q
def target(root):return Path(root)/"curated"/"CKTI10002"/COMMIT[:7]
def git(repo,*args):
    return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.PIPE,timeout=120)
def pinned_tree(repo,commit=COMMIT):
    check(git(repo,"rev-parse",commit+"^{commit}").decode().strip()==commit,"commit not available")
    tree={}
    for x in git(repo,"ls-tree","-r","-z",commit).split(b"\0"):
        if not x:continue
        info,name=x.split(b"\t",1);mode,kind,blob=info.decode().split();rel=name.decode("utf-8")
        check(kind=="blob" and mode in ("100644","100755"),"unsupported git tree entry "+rel)
        check(rel not in tree,"duplicate tree entry")
        tree[rel]=blob
    return tree
def archive_commit(repo,out,commit=COMMIT):
    tree=pinned_tree(repo,commit)
    # Read raw blobs by object ID: git archive can apply EOL or export-subst,
    # even with a correct tree. Never use filters, checkout or archive conversion.
    out.mkdir()
    blobs=list(dict.fromkeys(tree.values()))
    check(all(re.fullmatch(r"[a-f0-9]{40}",h) for h in blobs),"unexpected Git object ID")
    request=("".join(h+"\n" for h in blobs)).encode("ascii")
    proc=subprocess.run(["git","-C",str(repo),"cat-file","--batch"],input=request,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180,check=True)
    stream=proc.stdout;cursor=0;data_by_blob={}
    for expected in blobs:
        eol=stream.find(b"\n",cursor)
        check(eol>=cursor,"truncated Git batch response")
        header=stream[cursor:eol].split()
        check(len(header)==3 and header[0]==expected.encode("ascii") and header[1]==b"blob" and header[2].isdigit(),"unexpected Git batch header for "+expected)
        size=int(header[2]);start=eol+1;end=start+size
        check(end<len(stream) and stream[end:end+1]==b"\n","truncated Git blob "+expected)
        raw=stream[start:end];cursor=end+1
        check(hashlib.sha1(b"blob "+str(size).encode()+b"\0"+raw).hexdigest()==expected,"Git raw blob mismatch "+expected)
        data_by_blob[expected]=raw
    check(cursor==len(stream),"unexpected trailing Git batch data")
    seen=set()
    for rel,expected in tree.items():
        q=safe(out,rel)
        check(not q.exists(),"path collision: "+rel)
        q.parent.mkdir(parents=True,exist_ok=True)
        q.write_bytes(data_by_blob[expected])
        raw=q.read_bytes()
        check(hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==expected,"Git blob write verification failed: "+rel)
        seen.add(rel)
    check(seen==set(tree),"Git extraction did not include complete tree")
    return tree
def validate_repo(repo):
    p=repo/"reports/STAGE9_7_BASELINE.json";check(sha(p)==BASELINE_HASH,"published baseline hash mismatch")
    b=read(p);check(b["file_count"]==231==len({x["path"] for x in b["files"]}),"baseline size")
    for x in b["files"]:check(sha(safe(repo,x["path"])) in x["accepted_sha256"],"baseline mismatch: "+x["path"])
    edition=read(repo/(TX+"edition_changes_1_6.json"));check(edition["assembled_changes"]==[1,2,3,4,5,6],"edition")
    check(edition["base_pdf_sha256"]==SOURCE_HASHES["STO_CKTI_10_002_2007.pdf"] and edition["amendment_pdf_sha256"]==SOURCE_HASHES["Amendment_06.pdf"],"source link")
    status=read(repo/"references/normative_release_actions.json");check(status["gate"]=="blocked","release gate")
    return b,edition
def norm(t):return re.sub(r"\s+"," ",str(t).casefold().replace("ё","е")).strip()
def index_repo(repo,b):
    rows=[];filehash={x["path"]:sha(safe(repo,x["path"])) for x in b["files"]}
    def add(rel,kind,label,text,pointer=None,start=None,end=None,edition="historical_1_5"):
        if not str(text).strip():return
        item={"id":f"curated:{len(rows)+1:06d}","designation":DOC,"kind":kind,"label":str(label),"text":str(text),"edition_layer":edition,"file":rel,"file_sha256":filehash[rel],"json_pointer":pointer,"line_start":start,"line_end":end,"provenance":"stage97_curated_snapshot","normative_release":"blocked","official_status":"not_verified"}
        rows.append(item)
    def arr(rel,key,kind,edition="historical_1_5"):
        j=read(repo/rel)
        for i,x in enumerate(j[key]):
            label=next((x.get(k) for k in ("notation","designation","designation_as_registered","title","label","id","block_id","document_id") if isinstance(x,dict) and x.get(k)),kind)
            t=json.dumps(x,ensure_ascii=False,sort_keys=True)
            add(rel,kind,label,t,f"/{key}/{i}",edition=edition)
    # Historical text_map exact locators; derived text line ranges preserve source markers and amendment paragraph IDs.
    arr(TX+"text_map.json","text_blocks","historical_text_block")
    rel=TX+"document_changes_1_6.md";ls=(repo/rel).read_text(encoding="utf-8-sig").splitlines()
    for i,line in enumerate(ls,1):
        if line.strip():add(rel,"derived_text",f"Редакция 1–6, строка {i}",line,start=i,end=i,edition="derived_1_6")
    for rel in sorted(x for x in filehash if x.startswith("tables/") and x.endswith(".json")):
        j=read(repo/rel);t=j["table"]
        for i,row in enumerate(t["rows"]):
            add(rel,"table_row",f"Таблица {t['number']} — {t.get('title','')}, строка {i+1}",json.dumps(row,ensure_ascii=False,sort_keys=True),f"/table/rows/{i}")
    for rel,key,kind in [
        ("formulas/formula_registry_changes_1_5.json","formulas","formula"),
        ("formulas/formula_registry_changes_1_5.json","normative_relations","normative_relation"),
        ("symbols/symbol_dictionary.json","symbols","symbol"),
        ("symbols/table_scoped_symbol_extension_v7.json","symbols","table_symbol"),
        ("symbols/symbol_occurrences.json","occurrences","symbol_occurrence"),
        ("references/document_registry.json","documents","external_document"),
        ("references/reference_occurrences.json","occurrences","reference_occurrence"),
        ("references/reference_relationships.json","relationships","reference_relationship"),
        ("references/normative_status_registry.json","documents","historical_status"),
        ("references/normative_release_actions.json","actions","release_action"),
        ("references/normative_status_stage96.json","reviews","status_review")]:
        arr(rel,key,kind,"status_audit_2026_12_29" if kind in ("historical_status","release_action","status_review") else "historical_1_5")
    for key,kind in (("operations","amendment_operation"),("transcription_notes","amendment_editor_note"),("symbols","amendment_symbol"),("external_documents","amendment_external_document"),("reference_occurrences","amendment_reference"),("relationships","amendment_relationship"),("symbol_relationships","amendment_symbol_relationship")):
        arr("references/amendment_06.json",key,kind,"amendment_06")
    # Index object/figure catalog entries with exact pointers, not guessed captions.
    for rel in (TX+"objects_index.json","figures/figure_catalog.json"):
        j=read(repo/rel)
        for k,v in j.items():
            if k in ("objects","figures") and isinstance(v,list):arr(rel,k,"object" if k=="objects" else "figure")
    return rows
def archive_manifest(path,tree,fixture=False):
    repo=path/"repo";b,e=validate_repo(repo)
    rows=index_repo(repo,b);write(path/"index.json",rows)
    files={p.relative_to(path).as_posix():sha(p) for p in path.rglob("*") if p.is_file()}
    manifest={"schema":"doxy.curated.snapshot.v1","commit":COMMIT,"designation":DOC,"baseline_sha256":BASELINE_HASH,"archive_scope":"verified_baseline_fixture" if fixture else "complete_pinned_git_tree","baseline_count":b["file_count"],"git_blob_count":len(tree),"git_tree":tree,"evidence_source_hashes":SOURCE_HASHES,"edition_counts":e["counts"],"search_records":len(rows),"record_counts":dict(collections.Counter(x["kind"] for x in rows)),"files":files,"normative_release":"blocked","official_status":"not_verified"}
    write(path/"manifest.json",manifest);return manifest
def verify_archive(path):
    path=Path(path);m=read(path/"manifest.json")
    check(m["schema"]=="doxy.curated.snapshot.v1" and m["commit"]==COMMIT and m["baseline_sha256"]==BASELINE_HASH and m["normative_release"]=="blocked","manifest identity")
    check(m.get("archive_scope") in ("complete_pinned_git_tree","verified_baseline_fixture"),"unknown archive scope")
    actual={p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file() and p!=path/"manifest.json"}
    check(actual==set(m["files"]),"archive file inventory differs")
    for rel,h in m["files"].items():check(sha(safe(path,rel))==h,"archive hash mismatch: "+rel)
    for name,h in SOURCE_HASHES.items():check(sha(path/"evidence"/name)==h,"PDF hash mismatch")
    b,e=validate_repo(path/"repo")
    if m["archive_scope"]=="complete_pinned_git_tree":
        tree=m["git_tree"];check(set(tree)=={p.relative_to(path/"repo").as_posix() for p in (path/"repo").rglob("*") if p.is_file()},"Git tree missing file")
        for rel,h in tree.items():
            data=safe(path/"repo",rel).read_bytes();check(hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()==h,"Git blob changed "+rel)
    rows=read(path/"index.json");check(rows==index_repo(path/"repo",b),"derived index differs from sources")
    return m,rows
def prepare_archive(root,sources,repo=None,fixture=None):
    dest=target(root)
    if dest.exists():
        m,_=verify_archive(dest);check(fixture is not None or m["archive_scope"]=="complete_pinned_git_tree","fixture cannot be production source")
        if fixture is None:check(m["git_tree"]==pinned_tree(repo),"archive does not match pinned Git tree")
        return m,False
    dest.parent.mkdir(parents=True,exist_ok=True);tmp=Path(tempfile.mkdtemp(prefix=".work-",dir=dest.parent))
    try:
        if fixture is not None:
            b,e=validate_repo(fixture);(tmp/"repo").mkdir()
            for rel in [x["path"] for x in b["files"]]+["reports/STAGE9_7_BASELINE.json"]:
                q=safe(tmp/"repo",rel);q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(safe(fixture,rel),q)
            tree={}
        else:tree=archive_commit(repo,tmp/"repo")
        validate_repo(tmp/"repo");(tmp/"evidence").mkdir()
        for filename,h in SOURCE_HASHES.items():
            f=safe(sources,filename);check(sha(f)==h,"supplied source mismatch "+filename);shutil.copy2(f,tmp/"evidence"/filename)
        m=archive_manifest(tmp,tree,fixture is not None);verify_archive(tmp);os.replace(tmp,dest);return m,True
    finally:
        if tmp.exists():shutil.rmtree(tmp)
def search_curated(path,query,limit=20):
    m,rows=verify_archive(path);tokens=re.findall(r"\w+",norm(query));check(tokens and len(query)<=500 and 1<=limit<=100,"invalid query")
    matches=[]
    for x in rows:
        t=norm(x["label"]+" "+x["text"])
        if all(k in t for k in tokens):matches.append(x)
    order={"derived_text":0,"table_row":1,"formula":1,"normative_relation":1,"symbol":1,"table_symbol":1,"historical_text_block":2}
    matches.sort(key=lambda x:(not norm(query) in norm(x["label"]),order.get(x["kind"],3),len(x["text"]),x["id"]))
    out=[]
    for x in matches[:limit]:
        y=dict(x);y["text"]=y["text"][:1500];y["archive_path"]=str(path/"repo"/x["file"]);out.append(y)
    return out
def evidence(path,entry_id):
    _,rows=verify_archive(path);x=next((x for x in rows if x["id"]==entry_id),None);check(x is not None,"entry not found")
    return {**x,"archive_path":str(path/"repo"/x["file"]),"source_pdf_hashes":SOURCE_HASHES,"integrity":"verified","normative_release":"blocked"}
def use_adapter(path):
    sys.path.insert(0,str(Path(path).resolve()))
    import adapter,background,semantic,audit,visual,knowledge,revisions,diagnostics
    check(adapter.VERSION=="1.1","adapter v1.1 required")
    return adapter,background,semantic,audit,visual,knowledge,revisions,diagnostics
def install(root,repo,sources,adapterdir,fixture=None):
    a,b,s,u,v,k,r,d=use_adapter(adapterdir);root=Path(root).resolve();b.prepare(root)
    with b.WorkerLock(root):
        previous=k.inventory(root)
        # Verify all existing sources before writing to workspace.
        for digest,iv in previous.items():k.inspect_source(root,digest,iv)
        m,created=prepare_archive(root,sources,repo,fixture);dest=target(root)
        for name,kind in (("STO_CKTI_10_002_2007.pdf","document"),("Amendment_06.pdf","amendment")):
            p=dest/"evidence"/name;raw=a.package(root,p,b.settings(root)["ocr_language"],kind_hint=kind)
            digest=raw["source_sha256"];check(digest==SOURCE_HASHES[name] and raw["kind"]==kind,"source identity mismatch")
            pkg=root/"packages"/digest;s.analyze(pkg,root);u.analyze(pkg,root);v.analyze(pkg,root)
        a.reconcile(root,repo=dest/"repo");km,_=k.build(root);rm,_=r.build(root)
        kp,km=k.snapshot(root,check_files=True,check_current=True);rp,rm=r.snapshot(root,check_files=True,check_current=True)
        for digest,iv in previous.items():
            for layer,h in iv.items():
                if h:check(k.inventory(root)[digest][layer]==h,"existing layer changed "+digest)
        check(km["metrics"]["knowledge_integrity_errors"]==0 and rm["metrics"]["revision_errors"]==0,"index integrity")
        check(all(h in k.inventory(root) for h in list(SOURCE_HASHES.values())[:2]),"missing source")
        verified,_=verify_archive(dest)
        result={"schema":"doxy.curated.integration.report.v1","state":"PASS_WITH_REVIEW","commit":COMMIT,"archive_created":created,"archive":str(dest),"baseline_files":m["baseline_count"],"archive_files":len(m["files"]),"git_blob_count":m["git_blob_count"],"archive_scope":m["archive_scope"],"source_pdfs":5,"previous_layers_unchanged":True,"search_records":m["search_records"],"record_counts":m["record_counts"],"edition_counts":m["edition_counts"],"knowledge":km["metrics"],"revisions":rm["metrics"],"curated_edition":"derived_changes_1_6_preserved_not_activated","normative_release":"blocked","official_status":"not_verified"}
        # Separate link registry, stable source hashes. Not dependent on adapter candidate-registry rebuild.
        regpath=root/"curated"/"registry.json"
        registry=read(regpath) if regpath.exists() else {"schema":"doxy.curated.registry.v1","documents":[]}
        check(registry["schema"]=="doxy.curated.registry.v1" and isinstance(registry["documents"],list),"invalid curated registry")
        record={"designation":DOC,"archive_relative_path":dest.relative_to(root).as_posix(),"commit":COMMIT,"base_source_sha256":SOURCE_HASHES["STO_CKTI_10_002_2007.pdf"],"amendment_source_sha256":SOURCE_HASHES["Amendment_06.pdf"],"edition":"derived_changes_1_6","index_sha256":m["files"]["index.json"],"normative_release":"blocked","official_status":"not_verified"}
        existing=[x for x in registry["documents"] if x.get("designation")==DOC and x.get("commit")==COMMIT]
        check(not existing or existing==[record],"existing curated registry link differs")
        if not existing:registry["documents"].append(record)
        write(regpath,registry)
        report=root/"reports"/("curated_integration_"+uuid.uuid4().hex+".json");write(report,result)
        print(json.dumps({"state":result["state"],"report":str(report),"archive":str(dest),"search_records":m["search_records"]},ensure_ascii=False));return result
def main():
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,required=True);p.add_argument("--adapter",type=Path,required=True)
    sub=p.add_subparsers(dest="cmd",required=True)
    i=sub.add_parser("install");i.add_argument("--repo",type=Path,required=True);i.add_argument("--sources",type=Path,required=True)
    q=sub.add_parser("search");q.add_argument("query");q.add_argument("--limit",type=int,default=20)
    e=sub.add_parser("evidence");e.add_argument("id")
    ver=sub.add_parser("verify");ver.add_argument("--repo",type=Path,required=True)
    args=p.parse_args();root=args.workspace.resolve();dest=target(root)
    if args.cmd=="install":install(root,args.repo,args.sources,args.adapter);return
    if args.cmd=="verify":
        m,_=verify_archive(dest);check(m["archive_scope"]=="complete_pinned_git_tree","fixture cannot be production source");check(m["git_tree"]==pinned_tree(args.repo),"archive does not match pinned Git tree");a,b,s,u,v,k,r,d=use_adapter(args.adapter);status=d.inspect(root);check(status["state"] in ("PASS","PASS_WITH_REVIEW"),"workspace diagnostics failed or pending")
        links=[x for x in read(root/"curated"/"registry.json")["documents"] if x.get("designation")==DOC and x.get("commit")==COMMIT];check(len(links)==1,"curated registry link missing or duplicate")
        link=links[0];check(link["index_sha256"]==m["files"]["index.json"] and link["base_source_sha256"]==SOURCE_HASHES["STO_CKTI_10_002_2007.pdf"] and link["amendment_source_sha256"]==SOURCE_HASHES["Amendment_06.pdf"],"registry index mismatch")
        inv=k.inventory(root);check(all(h in inv and inv[h]["audit/v11"] and inv[h]["visual/v11"] for h in list(SOURCE_HASHES.values())[:2]),"source layers missing")
        print(json.dumps({"state":"PASS_WITH_REVIEW","archive_files":len(m["files"]),"baseline_files":m["baseline_count"],"search_records":m["search_records"],"workspace":status["state"],"normative_release":"blocked"},ensure_ascii=False,indent=2));return
    if args.cmd=="evidence":result=evidence(dest,args.id)
    else:
        _,_,_,_,_,k,_,_=use_adapter(args.adapter)
        curated=search_curated(dest,args.query,args.limit)
        # Preserve different provenance. The two sets are not merged or auto-promoted.
        auto=k.search(root,args.query,limit=args.limit)
        result={"schema":"doxy.federated_search.v1","curated_results":curated,"automatic_results":auto["results"],"normative_release":"blocked","official_status":"not_verified"}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":
    try:main()
    except Exception as e:print("STOP:",str(e),file=sys.stderr);raise SystemExit(1)
