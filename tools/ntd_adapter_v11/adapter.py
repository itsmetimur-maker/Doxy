"""Doxy NTD adapter v0.1. Immutable extraction and amendment evidence; never release norms."""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, os, re, shutil, tempfile, time, difflib, uuid
from pathlib import Path
from urllib.parse import urlparse, urljoin
from html.parser import HTMLParser
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError

VERSION="1.1"
LIMIT = 100 * 1024 * 1024
DESIGNATION = re.compile(r"(?<![\w])(?:СТО\s+[А-ЯЁA-Z][А-ЯЁA-Z0-9.-]*(?:\s+[А-ЯЁA-Z][А-ЯЁA-Z0-9.-]*){0,2}\s+|ГОСТ(?:\s+(?:Р|ISO|IEC|ИСО|МЭК)){0,3}\s+|(?:ОСТ|РД|СНиП|СП|ТУ|СДАНК|ТР\s+(?:ТС|ЕАЭС))[-\s]+)\d[\d.\-/]*(?:\s*[-–—]\s*\d{2,4})?",re.I)
AMENDMENT = re.compile(r"извещени[ея]\s+об\s+изменении|изменение\s*(?:№|N)\s*\d+",re.I)
CAPTION = re.compile(r"^\s*(Таблица|Рисунок|Рис\.)\s+([\d.]+[а-яa-z]?)", re.I)
CLAUSE = re.compile(r"^\s*(\d+(?:\.\d+){1,6})\.?\s+\S")
FORMULA = re.compile(r"[=≤≥≠±]|(?:[<>]\s*\d)")
REQUIREMENT = re.compile(r"\b(?:долж(?:ен|на|но|ны)|не\s+допускается|допускается|необходимо|следует|запрещается)\b",re.I)
SUPPORTED = {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def sha(b): return hashlib.sha256(b).hexdigest()
def jsonwrite(p, obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=p.parent,delete=False) as f:
        json.dump(obj,f,ensure_ascii=False,indent=2);f.write("\n");tmp=Path(f.name)
    os.replace(tmp,p)
def read(p): return json.loads(p.read_text(encoding="utf-8-sig"))
def canonical(s): return re.sub(r"\s+"," ",s.replace("–","-").replace("—","-")).strip().upper()
def identifier(s): return "ntd:"+sha(canonical(s).encode())[:24]
def fullid(s): return "src:"+s
def detect(text):
    # Title-only candidates; never merge by approximate match.
    head="\n".join(text.splitlines()[:36])
    matches=list(dict.fromkeys(canonical(m.group()) for m in DESIGNATION.finditer(head)))
    if not matches:return None, [], "unidentified"
    # Exact repeated title is a useful candidate, not publisher authentication.
    primary=matches[0]
    return primary, matches, "candidate"
def normalize_records(text, page, method, bbox=None):
    return [{"text":line,"page":page,"method":method,"bbox":bbox} for line in text.splitlines() if line.strip()]
def extract(path, out, ocr_language):
    records=[]; pages=[]; tables=[]; figures=[]; issues=[]
    if path.suffix.lower() in {".pdf",".png",".jpg",".jpeg",".tif",".tiff"}:
        import fitz
        doc=fitz.open(path)
        if path.suffix.lower()!=".pdf":
            converted=fitz.open("pdf",doc.convert_to_pdf());doc.close();doc=converted
        with doc:
            if doc.needs_pass: raise ValueError("encrypted source")
            for idx,p in enumerate(doc,1):
                native=p.get_text("dict",flags=fitz.TEXTFLAGS_TEXT,sort=True)
                def lines(data,method):
                    result=[]
                    for b in data.get("blocks",[]):
                        for l in b.get("lines",[]):
                            spans=l.get("spans",[])
                            t="".join(s.get("text","") for s in spans)
                            if t.strip(): result.append({"text":t,"page":idx,"method":method,"bbox":list(l["bbox"]),"spans":[{"text":s.get("text",""),"font":s.get("font"),"size":s.get("size"),"flags":s.get("flags"),"bbox":list(s["bbox"])} for s in spans]})
                    return result
                rr=lines(native,"pdf_text")
                if sum(len(r["text"].strip()) for r in rr)<40:
                    try:
                        import ocr_support
                        tess=ocr_support.locate(out.parent.parent)
                        tp=p.get_textpage_ocr(language=ocr_language,dpi=300,full=True,tessdata=str(tess) if tess else None)
                        rr=lines(p.get_text("dict",textpage=tp,sort=True),"ocr")
                        if not rr: raise ValueError("empty OCR result")
                        issues.append({"page":idx,"code":"ocr_content_unverified"})
                    except Exception as e: issues.append({"page":idx,"code":"ocr_unavailable_or_failed","detail":str(e)})
                records.extend(rr)
                # Full page render preserves diagrams, formula glyphs and layout.
                image=f"pages/{idx:04d}.png";(out/"pages").mkdir(exist_ok=True)
                p.get_pixmap(matrix=fitz.Matrix(1.5,1.5),alpha=False).save(out/image)
                pages.append({"page":idx,"width":p.rect.width,"height":p.rect.height,"image":image,"line_count":len(rr)})
                try:
                    for table in p.find_tables().tables:
                        tables.append({"page":idx,"bbox":list(table.bbox),"rows":table.extract(),"state":"candidate","merge_semantics":"not_verified"})
                except Exception as e:issues.append({"page":idx,"code":"table_extraction_failed","detail":str(e)})
                try:
                    for j,im in enumerate(p.get_image_info(xrefs=True),1):
                        figures.append({"page":idx,"bbox":list(im["bbox"]),"xref":im.get("xref"),"state":"image_region_candidate"})
                except Exception as e:issues.append({"page":idx,"code":"image_regions_failed","detail":str(e)})
    elif path.suffix.lower()==".docx":
        from docx import Document
        d=Document(path)
        for obj in d.iter_inner_content():
            if hasattr(obj,"text"):
                records.extend(normalize_records(obj.text,None,"docx_paragraph"))
            else:
                tables.append({"page":None,"rows":[[c.text for c in r.cells] for r in obj.rows],"state":"candidate","merge_semantics":"not_verified"})
        issues.append({"code":"pagination_not_available","detail":"DOCX source uses paragraph order, not rendered page coordinates"})
    else:
        text=path.read_text(encoding="utf-8-sig")
        records=normalize_records(text,None,"utf8_text")
    for i,r in enumerate(records,1):r["id"]=f"line:{i:07d}"
    return records,pages,tables,figures,issues
def analysis(records):
    refs=[];clauses=[];captions=[];formulas=[];requirements=[];symbols=[];seen=set()
    for r in records:
        t=r["text"];loc={k:r[k] for k in ("id","page","bbox") if k in r}
        for m in DESIGNATION.finditer(t):
            designation=canonical(m.group()); refs.append({"designation":designation,"target_candidate":identifier(designation),"as_cited":m.group(),"start":m.start(),"end":m.end(),"source":loc,"status":"unverified"})
        m=CLAUSE.match(t)
        if m:clauses.append({"number":m.group(1),"source":loc,"text":t})
        m=CAPTION.match(t)
        if m:captions.append({"kind":m.group(1),"number":m.group(2),"source":loc,"text":t,"state":"candidate"})
        if FORMULA.search(t):
            formulas.append({"source":loc,"expression_original":t,"state":"candidate","executable":False})
            for token in re.findall(r"(?<!\w)[A-Za-zА-Яа-яα-ωΑ-ΩΔσ₀-₉][₀-₉\d]?(?!\w)",t):
                if (r["id"],token) not in seen:
                    seen.add((r["id"],token));symbols.append({"text":token,"source":loc,"meaning":None,"state":"candidate"})
        if REQUIREMENT.search(t):requirements.append({"source":loc,"text":t,"state":"candidate","applicability":"not_assessed"})
    return {"reference_occurrences":refs,"clause_candidates":clauses,"caption_candidates":captions,"formula_candidates":formulas,"symbol_candidates":symbols,"requirement_candidates":requirements}
def package(root,path,ocr_language="rus+eng",kind_hint=None):
    path=Path(path);root=Path(root)
    if path.suffix.lower() not in SUPPORTED:raise ValueError("unsupported format: "+path.suffix)
    if path.stat().st_size>LIMIT:raise ValueError("source exceeds 100 MiB")
    b=path.read_bytes();digest=sha(b);dest=root/"packages"/digest
    if dest.exists():
        verify(dest);return read(dest/"manifest.json")
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".work-",dir=dest.parent))
    try:
        source=tmp/("source"+path.suffix.lower());source.write_bytes(b)
        rr,pp,tt,ff,issues=extract(source,tmp,ocr_language)
        text="\n".join(r["text"] for r in rr)
        primary,ids,identity=detect(text)
        # Match notice phrase limited to title; "ВНЕСЕНЫ: Изменение..." in consolidated texts isn't a notice.
        head="\n".join(text.splitlines()[:14])
        kind=kind_hint or ("amendment" if re.search(r"извещени[ея].{0,90}?(?:об\s+изменении|изменение|БВАИ)|извещение об изменении",head,re.I) else "document")
        if not primary: issues.append({"code":"designation_not_recognized"})
        if not rr:issues.append({"code":"no_text_extracted"})
        layers=analysis(rr)
        files={"text.json":rr,"pages.json":pp,"tables.json":tt,"figure_regions.json":ff,**{k+".json":v for k,v in layers.items()}}
        for name,val in files.items():jsonwrite(tmp/name,val)
        (tmp/"document.txt").write_text(text+"\n",encoding="utf-8")
        state="quarantined" if not rr or not primary or any(x["code"]=="ocr_unavailable_or_failed" for x in issues) else "extracted_unverified"
        manifest={"schema":"doxy.ntd.candidate_package.v1","adapter_version":VERSION,"source_id":fullid(digest),"source_file":source.name,"source_original_name":path.name,"source_sha256":digest,"created_at":now(),"designation_candidate":primary,"designation_candidates":ids,"document_id_candidate":identifier(primary) if primary else None,"identity_state":identity,"kind":kind,"state":state,"normative_release":"blocked","official_status":"not_verified","counts":{"lines":len(rr),"pages":len(pp),"table_candidates":len(tt),"figure_region_candidates":len(ff),**{k:len(v) for k,v in layers.items()}},"issues":issues,"files":{str(p.relative_to(tmp)).replace("\\","/"):sha(p.read_bytes()) for p in tmp.rglob("*") if p.is_file()}}
        jsonwrite(tmp/"manifest.json",manifest)
        verify(tmp)
        try:os.replace(tmp,dest)
        except OSError:
            if not dest.is_dir():raise
            return verify(dest)
        return manifest
    finally:
        if tmp.exists():shutil.rmtree(tmp)
def verify(p):
    p=Path(p);m=read(p/"manifest.json")
    for name,h in m["files"].items():
        target=(p/name).resolve()
        if not target.is_relative_to(p.resolve()) or sha(target.read_bytes())!=h:raise ValueError("package hash failed: "+name)
    if sha((p/m["source_file"]).read_bytes())!=m["source_sha256"]:raise ValueError("source hash failed")
    return m
def verified_profile(g, repo):
    """Reuse the actual 9.7 model only for exact supplied source fingerprints."""
    b="src:9f1569965a0046f7e5d8785c0dc99d9059afee8fa6128d7a5635faab949006d8"
    a="src:afefcc065b765b9a40c3a62fb48d331274b11394979d9fceb91f8044696d52d0"
    if {x["source_id"] for x in g["base_editions"]}!={b} or {x["source_id"] for x in g["amendment_layers"]}!={a}:return
    if not repo:return
    repo=Path(repo).resolve()
    try:
        p=repo/"reports/STAGE9_7_BASELINE.json"
        if sha(p.read_bytes()) not in {"8ded9caa7ea8bd20f6eb9a8cd0105aa785ee728bb229729ce155c71181ad7772","9c36d42c26fd5a31b90b206df1b4aea7235a228b7a926f66f92477af3150e066"}:raise ValueError("unrecognized baseline")
        m=read(p)
        for f in m["files"]:
            q=(repo/f["path"]).resolve()
            if not q.is_relative_to(repo) or sha(q.read_bytes()) not in f["accepted_sha256"]:raise ValueError("baseline mismatch: "+f["path"])
        g["verified_reference_model"]={"repository":str(repo),"edition_manifest":"text/STO_CKTI_10_002_2007_text_scan_v8/edition_changes_1_6.json","baseline_files":len(m["files"]),"source_fingerprints":[b,a],"release":"blocked"}
        g["integration_state"]="exact_verified_reference_model_linked"
    except Exception as e:g["reference_model_note"]="Not linked: "+str(e)

def amendment_candidates(root,g):
    # A proposal only: literal replacement, unique exact match, one base.
    if len(g["base_editions"])!=1:return []
    root=Path(root);base=root/g["base_editions"][0]["package"];base_lines=read(base/"text.json")
    out=[]
    for a in g["amendment_layers"]:
        notice=root/a["package"];lines=read(notice/"text.json")
        for r in lines:
            m=re.search(r'(?:слова|текст)\s+«([^»]+)»\s+заменить\s+(?:словами|текстом)\s+«([^»]+)»',r["text"],re.I)
            if not m:continue
            old,new=m.groups();matches=[q for q in base_lines if old in q["text"]]
            exact=len(matches)==1 and matches[0]["text"].count(old)==1
            out.append({"notice":a["source_id"],"notice_line":r["id"],"old":old,"new":new,"match_count":sum(q["text"].count(old) for q in matches),"base_line":matches[0]["id"] if exact else None,"before":matches[0]["text"] if exact else None,"after":matches[0]["text"].replace(old,new,1) if exact else None,"state":"unique_literal_proposal" if exact else "unresolved","applied":False})
    return out

def reconcile(root, repo=None):
    root=Path(root); groups={}; unresolved=[]
    for p in sorted((root/"packages").glob("[0-9a-f]*")):
        m=verify(p)
        if m["kind"]=="catalog" or m["kind"]=="catalog_page":continue
        k=m["document_id_candidate"]
        if not k or m["state"]=="quarantined":
            unresolved.append(m["source_id"]);continue
        g=groups.setdefault(k,{"designation_candidate":m["designation_candidate"],"base_editions":[],"amendment_layers":[]})
        record={"source_id":m["source_id"],"package":str(p.relative_to(root)).replace("\\","/"),"state":m["state"]}
        g["amendment_layers" if m["kind"]=="amendment" else "base_editions"].append(record)
    for k,g in groups.items():
        g["integration_state"]="unresolved_base" if not g["base_editions"] else ("amendment_evidence_attached_not_applied" if g["amendment_layers"] else "candidate_base_editions")
        g["active_normative_edition"]=None
        g["normative_release"]="blocked"
        g["amendment_proposals"]=amendment_candidates(root,g)
        verified_profile(g,repo or Path(__file__).resolve().parents[2])
    result={"schema":"doxy.ntd.candidate_registry.v1","groups":groups,"unresolved_sources":unresolved}
    jsonwrite(root/"registry.json",result);return result
def scan(root,ocr_language="rus+eng"):
    root=Path(root);inbox=root/"inbox";inbox.mkdir(parents=True,exist_ok=True)
    out=[]
    for p in sorted(inbox.iterdir()):
        if p.is_file() and p.suffix.lower() in SUPPORTED:
            try:out.append({"filename":p.name,"result":package(root,p,ocr_language)["state"]})
            except Exception as e:out.append({"filename":p.name,"result":"error","detail":str(e)})
    reconcile(root);jsonwrite(root/"last_import.json",{"time":now(),"results":out});return out
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
def fetch(url,host):
    u=urlparse(url)
    if u.scheme!="https" or u.hostname!=host or u.username or u.password or u.port not in (None,443):raise ValueError("unapproved source URL")
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"Doxy-NTD/0.1"}),timeout=30) as r:
        data=r.read(LIMIT+1)
        if len(data)>LIMIT:raise ValueError("source exceeds 100 MiB")
        return data
class CatalogLinks(HTMLParser):
    def __init__(self,url,host):super().__init__();self.url=url;self.host=host;self.links=set()
    def handle_starttag(self,tag,attrs):
        if tag.lower()!="a":return
        href=dict(attrs).get("href")
        if not href:return
        target=urljoin(self.url,href);u=urlparse(target)
        if u.scheme=="https" and u.hostname==self.host and not u.username and not u.password and u.port in (None,443) and (u.path.lower().endswith(".pdf") or "download" in u.path.lower()):
            self.links.add(target.split("#",1)[0])
def catalog_links(data,url,host):
    p=CatalogLinks(url,host);p.feed(data.decode("utf-8",errors="replace"));return p.links
def poll(root, config, getter=fetch):
    root=Path(root);cfg=read(Path(config));log=[];evidence=root/"monitor"/"evidence";evidence.mkdir(parents=True,exist_ok=True)
    state_path=root/"monitor"/"state.json";state=read(state_path) if state_path.exists() else {}
    for s in cfg["sources"]:
        sid=s["id"]; old=state.get(sid,{}); item={"id":sid,"url":s["url"],"checked_at":now()}
        try:
            url=s["url"];host=s["host"];data=getter(url,host);h=sha(data)
            fmt=s.get("format","pdf")
            if fmt=="pdf" and not data.startswith(b"%PDF-"):raise ValueError("expected PDF signature")
            if fmt=="html" and b"<html" not in data[:10000].lower():raise ValueError("expected HTML page")
            suffix=".pdf" if fmt=="pdf" else ".html"
            saved=evidence/(h+suffix)
            if not saved.exists():saved.write_bytes(data)
            elif sha(saved.read_bytes())!=h:raise ValueError("Stored monitor evidence hash mismatch")
            previous=old.get("sha256") or s.get("known_sha256")
            item.update(sha256=h,previous_sha256=previous,result="unchanged" if h==previous else ("changed" if previous else "first_observation"),evidence=str(saved.relative_to(root)).replace("\\","/"))
            if fmt=="pdf" and h!=previous:
                m=package(root,saved,kind_hint=s.get("kind","catalog"));item["source_id"]=m["source_id"]
                if s.get("expected_designation"):
                    def design_key(v):return re.sub(r"(?<=\d)\s*([-/])\s*(?=\d{2,4}$)",r"\1",canonical(v or "").rstrip("."))
                    item["expected_designation"]=s["expected_designation"];item["observed_designation"]=m["designation_candidate"]
                    item["designation_matches_expected"]=design_key(s["expected_designation"])==design_key(m["designation_candidate"])
                    head="\n".join(r["text"] for r in read(root/"packages"/m["source_sha256"]/"text.json")[:14])
                    detected="amendment" if re.search(r"извещени[ея].{0,90}?(?:об\s+изменении|изменение|БВАИ)|извещение об изменении",head,re.I) else "document"
                    item["detected_kind_candidate"]=detected
                    item["kind_matches_expected"]=m["kind"]==s.get("kind")==detected
            if previous and previous!=h and fmt=="pdf" and (evidence/(previous+suffix)).exists():
                import fitz
                def pdftext(p):
                    with fitz.open(p) as d:return "\n".join(x.get_text() for x in d).splitlines()
                delta=list(difflib.unified_diff(pdftext(evidence/(previous+suffix)),pdftext(saved),fromfile=previous,tofile=h,n=2))
                diff=root/"monitor"/"diffs"/(previous+"_"+h+".txt");diff.parent.mkdir(parents=True,exist_ok=True);diff.write_text("\n".join(delta),encoding="utf-8");item["text_diff"]=str(diff.relative_to(root)).replace("\\","/")
            if fmt=="html":
                current=catalog_links(data,url,host)
                before=catalog_links((evidence/(previous+suffix)).read_bytes(),url,host) if previous and (evidence/(previous+suffix)).exists() else set()
                item["new_same_host_download_links"]=sorted(current-before)
                item["removed_same_host_download_links"]=sorted(before-current)
                item["link_discovery_state"]="observed_only_not_downloaded"
            item["normative_status"]="not_inferred_from_catalog"
            state[sid]={"sha256":h,"checked_at":item["checked_at"]}
        except Exception as e:item.update(result="error",detail=str(e))
        log.append(item)
    jsonwrite(state_path,state)
    payload={"time":now(),"results":log}
    jsonwrite(root/"monitor"/"last_poll.json",payload)
    jsonwrite(root/"monitor"/"events"/(dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+uuid.uuid4().hex+".json"),payload)
    reconcile(root);return log
def main():
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,required=True);p.add_argument("--ocr-language",default="rus+eng")
    sub=p.add_subparsers(dest="command",required=True)
    i=sub.add_parser("import");i.add_argument("paths",type=Path,nargs="+")
    sub.add_parser("scan");w=sub.add_parser("watch");w.add_argument("--seconds",type=int,default=60);w.add_argument("--sources",type=Path);w.add_argument("--poll-hours",type=float,default=168)
    q=sub.add_parser("poll");q.add_argument("--sources",type=Path,required=True)
    v=sub.add_parser("verify");v.add_argument("package",type=Path)
    a=p.parse_args();root=a.workspace
    if a.command=="import":
        results=[]
        for path in a.paths:
            try:results.append(package(root,path,a.ocr_language))
            except Exception as e:results.append({"source":path.name,"state":"error","detail":str(e)})
        reconcile(root);print(json.dumps(results,ensure_ascii=False,indent=2))
    elif a.command=="scan":print(json.dumps(scan(root,a.ocr_language),ensure_ascii=False))
    elif a.command=="poll":print(json.dumps(poll(root,a.sources),ensure_ascii=False))
    elif a.command=="verify": print(verify(a.package)["source_id"])
    else:
        if a.seconds<10 or a.poll_hours<1:raise ValueError("minimums: 10 seconds, 1 hour")
        next_poll=0
        while True:
            scan(root,a.ocr_language)
            if a.sources and time.time()>=next_poll:
                poll(root,a.sources);next_poll=time.time()+a.poll_hours*3600
            time.sleep(a.seconds)
if __name__=="__main__":
    import sys
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8",errors="replace")
    main()
