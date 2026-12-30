"""Local candidate knowledge graph. No normative approval or automatic edition selection."""
from __future__ import annotations
import collections, contextlib, json, os, re, shutil, sqlite3, tempfile, uuid
from pathlib import Path
import adapter, audit, semantic, visual

VERSION="1.1"
SCHEMA="doxy.ntd.knowledge.v1"
HEX=re.compile(r"[0-9a-f]{64}")
LAYERS=("packages","semantic/v11","audit/v11","visual/v11")
def digest(p):return adapter.sha(p.read_bytes())
def dump(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"))
def searchnorm(s):return re.sub(r"\s+"," ",s.casefold().replace("ё","е")).strip()
def designation(s):
    if not s:return None
    return re.sub(r"(?<=\d)\s*([-/])\s*(?=\d{2,4}$)",r"\1",adapter.canonical(s).rstrip("."))
def family(s):
    if not s:return None,False
    m=re.fullmatch(r"(.+\d)[-/](\d{2}|\d{4})",s)
    # TR TS / year or explicit standard year suffix. Do not equate 2-digit and 4-digit years.
    return (m[1],True) if m else (s,False)
def identity(s):return "identity:"+adapter.sha(s.encode("utf-8"))
def source_id(d):return "source:"+d
def node_id(d,n):return "object:"+d+":"+n
def kb(root):return Path(root)/"knowledge/v11"
def safe(root,relative):
    root=Path(root).resolve();p=(root/relative).resolve()
    if not p.is_relative_to(root):raise ValueError("Path outside workspace")
    return p
def inventory(root):
    root=Path(root);out={}
    for p in sorted((root/"packages").iterdir()) if (root/"packages").is_dir() else []:
        if not p.is_dir() or not HEX.fullmatch(p.name):continue
        d=p.name;out[d]={}
        for layer in LAYERS:
            m=safe(root,f"{layer}/{d}/manifest.json")
            out[d][layer]=digest(m) if m.is_file() else None
    return out
def fingerprint(inv):return adapter.sha(dump(inv).encode("utf-8"))
def snapshot(root,check_files=True,check_current=False):
    base=kb(root);ptr=adapter.read(base/"current.json")
    g=ptr["generation"]
    if not re.fullmatch(r"[a-f0-9]{32}",g):raise ValueError("Invalid snapshot ID")
    p=safe(base,"generations/"+g);mp=p/"manifest.json"
    if digest(mp)!=ptr["manifest_sha256"]:raise ValueError("Knowledge manifest hash mismatch")
    m=adapter.read(mp)
    if m["schema"]!=SCHEMA or m["generation"]!=g or m["normative_release"]!="blocked":raise ValueError("Invalid knowledge manifest")
    if check_files:
        for name,h in m["files"].items():
            if digest(safe(p,name))!=h:raise ValueError("Knowledge snapshot hash mismatch: "+name)
    if check_current and fingerprint(inventory(root))!=m["inventory_sha256"]:raise ValueError("База обновляется: дождитесь нового отчёта v0.6.")
    return p,m

SQL="""
PRAGMA foreign_keys=ON;
CREATE TABLE documents(digest TEXT PRIMARY KEY, designation TEXT, key TEXT, kind TEXT, state TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE identities(id TEXT PRIMARY KEY, designation TEXT NOT NULL UNIQUE);
CREATE TABLE nodes(id TEXT PRIMARY KEY, type TEXT NOT NULL, digest TEXT REFERENCES documents(digest), data TEXT NOT NULL);
CREATE TABLE edges(source TEXT NOT NULL REFERENCES nodes(id),target TEXT NOT NULL REFERENCES nodes(id),kind TEXT NOT NULL,state TEXT NOT NULL,PRIMARY KEY(source,target,kind,state));
CREATE TABLE entries(id TEXT PRIMARY KEY REFERENCES nodes(id),digest TEXT NOT NULL REFERENCES documents(digest),kind TEXT NOT NULL,label TEXT NOT NULL,text TEXT NOT NULL,haystack TEXT NOT NULL,locator TEXT NOT NULL,object_ref TEXT NOT NULL);
CREATE TABLE occurrences(id TEXT PRIMARY KEY REFERENCES nodes(id),digest TEXT NOT NULL REFERENCES documents(digest),state TEXT NOT NULL,designation TEXT,as_cited TEXT NOT NULL,data TEXT NOT NULL);
CREATE INDEX entries_doc_kind ON entries(digest,kind);
CREATE INDEX occurrences_doc ON occurrences(digest,state);
CREATE INDEX edges_target ON edges(target);
CREATE INDEX docs_key ON documents(key);
"""
def connect_ro(p):
    c=sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True);c.row_factory=sqlite3.Row;return c
def node(c,i,t,d=None,data=None):c.execute("INSERT INTO nodes VALUES(?,?,?,?)",(i,t,d,dump(data or {})))
def edge(c,a,b,k,state="candidate"):c.execute("INSERT OR IGNORE INTO edges VALUES(?,?,?,?)",(a,b,k,state))
def add_identity(c,key):
    i=identity(key)
    if not c.execute("SELECT 1 FROM identities WHERE id=?",(i,)).fetchone():
        c.execute("INSERT INTO identities VALUES(?,?)",(i,key));node(c,i,"document_identity_candidate",data={"designation":key,"official_status":"not_verified"})
    return i
def locator(ids,pages,precision="source_lines",**extra):
    return {"source_line_ids":list(dict.fromkeys(ids)),"pages":sorted({p for p in pages if type(p)==int and p>0}),"precision":precision,**extra}
def entry(c,d,i,kind,label,text,loc,object_ref):
    label=str(label or "");text=str(text or "")
    c.execute("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?)",(i,d,kind,label,text,searchnorm(label+" "+text),dump(loc),object_ref))
def inspect_source(root,d,iv):
    p=safe(root,"packages/"+d);m=adapter.verify(p)
    if m["source_sha256"]!=d:raise ValueError("Package identity mismatch")
    base={"source_sha256":d,"designation_candidate":m["designation_candidate"],"source_original_name":m["source_original_name"],"source_file":m["source_file"],"kind":m["kind"],"package_state":m["state"],"package_manifest_sha256":iv["packages"],"official_status":"not_verified","normative_release":"blocked","layer_hashes":iv,"state":"pending_layers"}
    key=designation(m["designation_candidate"]);base["designation_key"]=key
    fam,dated=family(key);base["family_key"]=fam;base["designation_year_explicit"]=dated
    base["edition_identity_state"]="physical_source_only"
    base["active_normative_edition"]=None
    base["edition_mentions"]=[]
    for r in adapter.read(p/"text.json")[:40]:
        if re.search(r"изменени[яеию]|редакци[яеию]|переиздани[ея]",r["text"],re.I):
            base["edition_mentions"].append({"text":r["text"],"source_line_id":r["id"],"page":r.get("page"),"state":"literal_title_area_candidate"})
    if m["kind"] in ("catalog","catalog_page"):base["state"]="catalog_excluded";return base
    if not iv["semantic/v11"] or not iv["audit/v11"]:return base
    sp=safe(root,"semantic/v11/"+d);ap=safe(root,"audit/v11/"+d)
    sm=semantic.verify(sp)
    if sm["source_sha256"]!=d or sm["base_package_sha256"]!=iv["packages"]:raise ValueError("Semantic source mismatch")
    am=audit.verify(ap,iv["packages"],iv["semantic/v11"])
    if am["source_sha256"]!=d:raise ValueError("Audit source mismatch")
    if iv["visual/v11"]:
        vm=visual.verify(safe(root,"visual/v11/"+d),iv["packages"],iv["semantic/v11"],iv["audit/v11"])
        if vm["source_sha256"]!=d:raise ValueError("Visual source mismatch")
    base["state"]="quarantined" if not key or m["state"]=="quarantined" or sm["state"]=="semantic_quarantine" or am["state"]=="audit_quarantine" else "indexed_unverified"
    return base

def resolve(c,ref,source):
    key=designation(ref.get("designation_candidate"))
    if not key:return "identity_unresolved",[],[]
    if key==source.get("designation_key"):return "self_reference_candidate",[],[]
    # Exact designation only; multiple copies/editions are not collapsed.
    same=[json.loads(r[0]) for r in c.execute("SELECT data FROM documents WHERE key=? AND kind='document'",(key,))]
    same=sorted(same,key=lambda x:x["source_sha256"])
    ids=[x["source_sha256"] for x in same];eligible=[x["source_sha256"] for x in same if x["state"]=="indexed_unverified"]
    fam,dated=family(key)
    if same:
        if len(same)>1:return "multiple_source_candidates",ids,eligible
        if not eligible:return "target_not_indexed",ids,eligible
        if not dated:return "exact_designation_year_unspecified",ids,eligible
        return "unique_exact_designation_candidate",ids,eligible
    if c.execute("SELECT 1 FROM documents WHERE key=? AND kind='amendment'",(key,)).fetchone():return "amendment_only",[],[]
    if not dated:
        near=[]
        for r in c.execute("SELECT data FROM documents WHERE kind='document' AND key IS NOT NULL"):
            x=json.loads(r[0]);f,has=family(x["designation_key"])
            if has and f==fam:near.append(x)
        if near:return "year_unspecified_candidates",sorted(x["source_sha256"] for x in near),sorted(x["source_sha256"] for x in near if x["state"]=="indexed_unverified")
    return "target_not_loaded",[],[]

def populate(c,root,d,doc):
    sp=safe(root,"semantic/v11/"+d);ap=safe(root,"audit/v11/"+d);p=safe(root,"packages/"+d)
    raw=adapter.read(p/"text.json");by={r["id"]:r for r in raw}
    structure=adapter.read(sp/"structure.json");ns={n["id"]:n for n in structure}
    tablefrags={r["id"]:r for r in adapter.read(sp/"table_fragments.json")}
    gr=adapter.read(ap/"graph.json");skip={n["id"] for n in gr["nodes"] if n["type"] in ("external_document_candidate","external_reference_occurrence")}
    for n in gr["nodes"]:
        if n["id"] in skip:continue
        i=node_id(d,n["id"]);node(c,i,n["type"],d,n);edge(c,source_id(d),i,"has_object")
    for e in gr["edges"]:
        if e["source"] not in skip and e["target"] not in skip:edge(c,node_id(d,e["source"]),node_id(d,e["target"]),e["kind"],e["state"])
    def anchored(ids,pages,precision="source_lines",**extra):
        if not set(ids)<=set(by):raise ValueError("Knowledge source lines not found")
        actual={by[i].get("page") for i in ids}
        if not {i for i in pages if type(i)==int}<=actual and precision=="source_lines":raise ValueError("Knowledge page locator mismatch")
        return locator(ids,pages,precision,**extra)
    for n in structure:
        entry(c,d,node_id(d,n["id"]),n["kind"],(n.get("scope") or "")+" "+(n.get("label") or ""),n["text"],anchored(n["source_line_ids"],n["pages"]),n["id"])
    for r in adapter.read(sp/"requirements.json"):
        l=r["location"];n=ns[l["node_id"]]
        entry(c,d,node_id(d,r["id"]),"requirement",n["label"],r["source_text"],anchored(l["source_line_ids"],l["pages"]),r["id"])
    for k,t in enumerate(adapter.read(sp/"definitions.json"),1):
        l=t["location"];local=f"definition:{k}"
        entry(c,d,node_id(d,local),"definition",t["term"],t["definition_source"],anchored(l["source_line_ids"],l["pages"]),local)
    for t in adapter.read(ap/"normalized_tables.json"):
        for r in t["rows"]:
            fr=tablefrags[r["fragment_id"]];local=f'{r["fragment_id"]}:row:{r["source_row"]}'
            i=node_id(d,local);node(c,i,"table_row_candidate",d,r);edge(c,node_id(d,fr["id"]),i,"contains_row")
            entry(c,d,i,"table_row","Таблица "+str(t["number"] or "(без номера)")+" / строка "+str(r["source_row"]+1),
                " | ".join("" if x is None else str(x) for x in r["cells"]),anchored(fr["source_line_ids"],[fr["page"]],"table_fragment",source_table_index=fr["source_table_index"],source_row=r["source_row"],bbox=fr["bbox"],cells=r["cells"]),fr["id"])
    for f in adapter.read(ap/"formula_regions.json"):
        entry(c,d,node_id(d,f["id"]),"formula","Формула (кандидат)"," | ".join(x["text"] for x in f["source_fragments"]),anchored(f["source_line_ids"],[f["page"]],bbox=f.get("bbox")),f["id"])
    for r in adapter.read(ap/"internal_links.json"):
        entry(c,d,node_id(d,r["id"]),"external_object_reference" if r["state"]=="external_object_candidate" else "internal_reference",r["as_cited"],r["source_text"],anchored(r["source_line_ids"],r["pages"]),r["id"])
    # Preserve semantic occurrences, including unresolved legal references. Supplement mentions in table/furniture lines.
    refs=adapter.read(sp/"external_references.json")
    roles=adapter.read(sp/"source_line_roles.json")
    for r in adapter.read(p/"reference_occurrences.json"):
        lid=r["source"]["id"]
        if roles.get(lid)=="table":
            refs.append({"as_cited":r["as_cited"],"designation_candidate":r["designation"],"source":{"node_id":None,"source_line_ids":[lid],"pages":[by[lid]["page"]]},"state":"raw_non_narrative_candidate"})
    # DOCX / extraction with no source lines for a table: retain literal cell mentions with row locator.
    for t in adapter.read(ap/"normalized_tables.json"):
        for row in t["rows"]:
            fr=tablefrags[row["fragment_id"]]
            if fr["source_line_ids"]:continue
            for col,cell in enumerate(row["cells"]):
                if not isinstance(cell,str):continue
                for match in adapter.DESIGNATION.finditer(cell):
                    refs.append({"as_cited":match.group(),"designation_candidate":adapter.canonical(match.group()),"source":{"node_id":None,"source_line_ids":[],"pages":[fr["page"]]},"state":"table_cell_candidate","table_cell":{"source_table_index":fr["source_table_index"],"source_row":row["source_row"],"column":col,"cell":cell,"fragment_id":fr["id"],"bbox":fr["bbox"]}})
    for k,r in enumerate(refs,1):
        l=r["source"];local=f"cross_reference:{k}";i=node_id(d,local)
        cell=r.get("table_cell")
        loc=anchored(l["source_line_ids"],l["pages"],"table_cell" if cell else "source_lines",**(cell or {}))
        st,targets,eligible=resolve(c,r,doc)
        key=designation(r["designation_candidate"])
        amendments=[x[0] for x in c.execute("SELECT digest FROM documents WHERE key=? AND kind='amendment' ORDER BY digest",(key,))] if key else []
        data={"id":i,"source_sha256":d,"as_cited":r["as_cited"],"designation_candidate":key,"state":st,"source":loc,"source_node_id":l.get("node_id"),"candidate_source_sha256":targets,"indexed_candidate_source_sha256":eligible,"amendment_source_sha256":amendments,"selected_source_sha256":None,"normative_release":"blocked"}
        node(c,i,"external_reference_occurrence" if st!="self_reference_candidate" else "self_reference_occurrence",d,data)
        origin=node_id(d,l["node_id"]) if l.get("node_id") else node_id(d,f'{cell["fragment_id"]}:row:{cell["source_row"]}') if cell else source_id(d)
        edge(c,origin,i,"cites")
        if key:
            ident=add_identity(c,key);edge(c,i,ident,"cites_designation",st)
        for t in targets:edge(c,i,source_id(t),"candidate_source",st)
        c.execute("INSERT INTO occurrences VALUES(?,?,?,?,?,?)",(i,d,st,key,r["as_cited"],dump(data)))
        context=ns[l["node_id"]]["text"] if l.get("node_id") else cell["cell"] if cell else "\n".join(by[x]["text"] for x in l["source_line_ids"])
        entry(c,d,i,"external_reference",r["as_cited"],context,loc,local)

def build(root,force=False):
    root=Path(root);inv=inventory(root);fp=fingerprint(inv);base=kb(root)
    if not force:
        try:
            p,m=snapshot(root,check_files=False)
            if m["inventory_sha256"]==fp:return m,False
        except (OSError,ValueError,KeyError):pass
    generations=base/"generations";generations.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".work-",dir=generations));g=uuid.uuid4().hex;dest=generations/g
    try:
        db=tmp/"knowledge.sqlite3";docs=[];errors=[]
        with contextlib.closing(sqlite3.connect(db)) as c:
            c.executescript(SQL)
            for d,iv in inv.items():
                try:doc=inspect_source(root,d,iv)
                except Exception as e:
                    doc={"source_sha256":d,"designation_candidate":None,"designation_key":None,"source_original_name":d,"kind":"unknown","state":"integrity_error","layer_hashes":iv,"normative_release":"blocked","official_status":"not_verified"};errors.append({"source_sha256":d,"detail":str(e)})
                docs.append(doc)
                c.execute("INSERT INTO documents VALUES(?,?,?,?,?,?)",(d,doc.get("designation_candidate"),doc.get("designation_key"),doc["kind"],doc["state"],dump(doc)))
                node(c,source_id(d),"source_edition_candidate" if doc["kind"]=="document" else "source_material",d,doc)
                if doc["designation_key"] and doc["kind"] in ("document","amendment"):
                    ident=add_identity(c,doc["designation_key"])
                    edge(c,ident,source_id(d),"has_amendment_source" if doc["kind"]=="amendment" else "has_source","unverified")
            for doc in docs:
                if doc["state"] in ("indexed_unverified","quarantined"):populate(c,root,doc["source_sha256"],doc)
            if c.execute("PRAGMA foreign_key_check").fetchone():raise ValueError("Knowledge graph foreign key failure")
            if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("SQLite integrity failure")
            c.commit()
            metrics={"knowledge_sources":len(docs),"knowledge_identities":c.execute("SELECT COUNT(*) FROM identities").fetchone()[0],
                "knowledge_indexed":sum(x["state"]=="indexed_unverified" for x in docs),"knowledge_quarantined":sum(x["state"]=="quarantined" for x in docs),
                "knowledge_pending":sum(x["state"]=="pending_layers" for x in docs),"knowledge_integrity_errors":len(errors),
                "knowledge_nodes":c.execute("SELECT COUNT(*) FROM nodes").fetchone()[0],"knowledge_edges":c.execute("SELECT COUNT(*) FROM edges").fetchone()[0],"knowledge_entries":c.execute("SELECT COUNT(*) FROM entries").fetchone()[0]}
            states=dict(c.execute("SELECT state,COUNT(*) FROM occurrences GROUP BY state"))
            metrics.update(knowledge_external_occurrences=sum(v for k,v in states.items() if k!="self_reference_candidate"),knowledge_self_mentions=states.get("self_reference_candidate",0),knowledge_exact_candidates=states.get("unique_exact_designation_candidate",0))
            refs=[json.loads(r[0]) for r in c.execute("SELECT data FROM occurrences ORDER BY id")]
            identities=[{"id":r[0],"designation":r[1]} for r in c.execute("SELECT id,designation FROM identities ORDER BY designation")]
        adapter.jsonwrite(tmp/"documents.json",docs);adapter.jsonwrite(tmp/"identities.json",identities);adapter.jsonwrite(tmp/"external_references.json",refs)
        m={"schema":SCHEMA,"version":VERSION,"generation":g,"created_at":adapter.now(),"inventory_sha256":fp,"inventory":inv,"metrics":metrics,"reference_states":states,"errors":errors,"normative_release":"blocked","official_status":"not_verified","files":{p.name:digest(p) for p in tmp.iterdir() if p.is_file()}}
        adapter.jsonwrite(tmp/"manifest.json",m)
        if inventory(root)!=inv:raise ValueError("Input changed during index construction; retry")
        os.replace(tmp,dest);adapter.jsonwrite(base/"current.json",{"generation":g,"manifest_sha256":digest(dest/"manifest.json")});return m,True
    finally:
        if tmp.exists():shutil.rmtree(tmp)

def status(root):
    _,m=snapshot(root,check_files=True)
    return {**m,"current":fingerprint(inventory(root))==m["inventory_sha256"]}
def search(root,query="",document=None,kind=None,limit=30,include_quarantine=False,include_amendments=False):
    if type(limit)!=int or not 1<=limit<=100:raise ValueError("limit must be 1–100")
    if len(query)>500:raise ValueError("Query too long")
    p,m=snapshot(root,check_current=True)
    where=["d.state IN ('indexed_unverified','quarantined')" if include_quarantine else "d.state='indexed_unverified'"];args=[]
    if not include_amendments:where.append("d.kind='document'")
    if document:
        if HEX.fullmatch(document):where.append("d.digest=?");args.append(document)
        else:
            where.append("d.key=?");args.append(designation(document))
    if kind:where.append("e.kind=?");args.append(kind)
    # Unicode casefold + substring matching, no wildcard or SQL from user. All terms must occur.
    tokens=re.findall(r"[\w]+",searchnorm(query),re.UNICODE)
    if query.strip() and not tokens:raise ValueError("Укажите поисковые слова или обозначение.")
    for tok in tokens:
        where.append("instr(e.haystack,?)>0");args.append(tok)
    with contextlib.closing(connect_ro(p/"knowledge.sqlite3")) as c:
        sql="SELECT e.*,d.designation,d.state,d.kind AS source_kind FROM entries e JOIN documents d ON e.digest=d.digest WHERE "+" AND ".join(where)+" ORDER BY CASE e.kind WHEN 'requirement' THEN 0 WHEN 'definition' THEN 1 WHEN 'clause' THEN 2 ELSE 3 END,length(e.text),e.digest,e.id LIMIT ?"
        results=[]
        for r in c.execute(sql,args+[limit]):
            item=dict(r);item.pop("haystack");item["locator"]=json.loads(item["locator"])
            item["text"]=item["text"][:1500];item["normative_release"]="blocked";item["evidence_status"]="snapshot_candidate_open_evidence_to_verify"
            results.append(item)
    return {"schema":"doxy.ntd.search.v1","generation":m["generation"],"results":results,"normative_release":"blocked","official_status":"not_verified"}
def references(root,source=None,state=None,limit=100,offset=0):
    if not 1<=limit<=1000 or offset<0:raise ValueError("Invalid pagination")
    p,m=snapshot(root,check_current=True)
    where=[];args=[]
    if source:where.append("digest=?");args.append(source)
    if state:where.append("state=?");args.append(state)
    sql="SELECT data FROM occurrences"+(" WHERE "+" AND ".join(where) if where else "")+" ORDER BY id LIMIT ? OFFSET ?"
    with contextlib.closing(connect_ro(p/"knowledge.sqlite3")) as c:
        rows=[json.loads(r[0]) for r in c.execute(sql,args+[limit,offset])]
    return {"generation":m["generation"],"results":rows,"normative_release":"blocked"}
def evidence(root,entry_id,generation=None):
    root=Path(root);p,m=snapshot(root,check_current=True)
    if generation and m["generation"]!=generation:raise ValueError("База обновилась; повторите поиск.")
    with contextlib.closing(connect_ro(p/"knowledge.sqlite3")) as c:
        row=c.execute("SELECT e.*,d.data AS document FROM entries e JOIN documents d ON e.digest=d.digest WHERE e.id=?",(entry_id,)).fetchone()
        if not row:raise KeyError("Unknown knowledge entry")
        r=dict(row);r.pop("haystack");doc=json.loads(r.pop("document"));loc=json.loads(r["locator"]);r["locator"]=loc;d=r["digest"]
        # Revalidate actual original and all underlying files before exposing evidence.
        current=inspect_source(root,d,m["inventory"][d])
        if current["state"] not in ("indexed_unverified","quarantined"):raise ValueError("Source no longer indexable")
        pkg=safe(root,"packages/"+d);pm=adapter.read(pkg/"manifest.json")
        raw={x["id"]:x for x in adapter.read(pkg/"text.json")}
        lines=[raw[i] for i in loc["source_line_ids"]]
        source=safe(pkg,pm["source_file"])
        pages=[]
        for i in loc["pages"]:
            image=f"pages/{i:04d}.png"
            if image in pm["files"]:pages.append({"page":i,"path":f"packages/{d}/{image}","sha256":pm["files"][image]})
        crops=[]
        if doc["layer_hashes"].get("visual/v11"):
            vp=safe(root,"visual/v11/"+d)
            locids=set(loc["source_line_ids"])
            for x in adapter.read(vp/"evidence.json"):
                exact=x["object_id"]==r["object_ref"]
                overlap=bool(set(x.get("source_line_ids",[]))&locids)
                if (exact or overlap) and x["image"]:
                    crops.append({"object_id":x["object_id"],"page":x["page"],"path":f"visual/v11/{d}/{x['image']}","sha256":x["image_sha256"],"relation":"same_object" if exact else "shared_source_lines_candidate"})
        # Evidence context includes parent, printed source lines, graph neighbours and citation occurrences.
        node_ref=node_id(d,r["object_ref"]);context=[]
        for x in c.execute("SELECT n.id,n.type,n.data FROM edges e JOIN nodes n ON n.id=e.source WHERE e.target=? AND e.kind IN ('contains','has_candidate','defines_candidate','contains_fragment','contains_row','cites','has_formula_region')",(r["id"],)):
            context.append({"id":x[0],"type":x[1],"data":json.loads(x[2])})
        links=[]
        owners={r["id"],node_ref}|{x["id"] for x in context}
        for owner in owners:
            for x in c.execute("SELECT o.data FROM edges e JOIN occurrences o ON e.target=o.id WHERE e.source=? AND e.kind='cites'",(owner,)):
                x=json.loads(x[0])
                if x not in links:links.append(x)
        own=c.execute("SELECT data FROM occurrences WHERE id=?",(r["id"],)).fetchone()
        if own:links.append(json.loads(own[0]))
    return {"schema":"doxy.ntd.evidence.v1","generation":m["generation"],"entry":r,"document":doc,"source_path":source.relative_to(root.resolve()).as_posix(),"source_sha256":d,"source_lines":lines,"page_images":pages,"visual_crops":crops,"context_candidates":context,"external_references":links,"integrity":"source_and_layers_hash_verified","normative_release":"blocked","official_status":"not_verified"}
def neighborhood(root,identifier,limit=100):
    if not 1<=limit<=1000:raise ValueError("Invalid limit")
    p,m=snapshot(root,check_current=True)
    with contextlib.closing(connect_ro(p/"knowledge.sqlite3")) as c:
        row=c.execute("SELECT * FROM nodes WHERE id=?",(identifier,)).fetchone()
        if not row:raise KeyError("Unknown graph node")
        n=dict(row);n["data"]=json.loads(n["data"])
        edges=[dict(r) for r in c.execute("SELECT * FROM edges WHERE source=? OR target=? ORDER BY kind,source,target LIMIT ?",(identifier,identifier,limit))]
        ids={e["source"] for e in edges}|{e["target"] for e in edges}
        neighbors=[]
        for i in sorted(ids-{identifier}):
            x=dict(c.execute("SELECT * FROM nodes WHERE id=?",(i,)).fetchone());x["data"]=json.loads(x["data"]);neighbors.append(x)
    return {"generation":m["generation"],"node":n,"neighbors":neighbors,"edges":edges,"normative_release":"blocked"}
