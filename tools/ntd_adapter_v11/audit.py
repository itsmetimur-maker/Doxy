"""Evidence-based validation and candidate graph. No normative release or formula evaluation."""
from __future__ import annotations
import argparse,collections, re, os, tempfile, shutil, json
from pathlib import Path
import adapter,semantic
VERSION="1.1"
NUM=r"\d+(?:\.\d+)*"
# Captures the full list/range, optionally followed by an explicit appendix.
REF=re.compile(r"\b(?P<kind>пункт[а-яё]*|п\.|таблиц[а-яё]*|рисунк[а-яё]*|рис\.)\s*(?P<nums>"+NUM+r"(?:\s*(?:[-–—\uf02d]|,|\bи\b)\s*"+NUM+r")*)(?:\s+приложени[яеи]\s*(?:№|N)?\s*(?P<scope>\d+))?",re.I)
def norm(s):return re.sub(r"\s+"," ",s).strip()
def numbers(s):
    # Enumerated decimal clause identifiers allowed; only integer ranges are expanded.
    parts=re.split(r"\s*(,|\bи\b|[-–—\uf02d])\s*",s,flags=re.I);out=[];private=False
    if not re.fullmatch(NUM,parts[0]):return [],False
    out.append(parts[0])
    for i in range(1,len(parts),2):
        op,n=parts[i:i+2]
        if op in "-–—\uf02d":
            private|=op=="\uf02d"
            prev=out[-1]
            if not prev.isdecimal() or not n.isdecimal() or not 0<int(n)-int(prev)<=500:return [],private
            out.extend(str(j) for j in range(int(prev)+1,int(n)+1))
        else:out.append(n)
    return list(dict.fromkeys(out)),private

def resolve_links(nodes,groups):
    idx=collections.defaultdict(list);result=[]
    for n in nodes:
        if n["kind"]=="clause":idx["clause",n["scope"],n["label"]].append(n["id"])
        if n["kind"]=="caption" and n.get("object_kind")=="figure":idx["figure",n["scope"],n["label"]].append(n["id"])
    for g in groups:
        if g["number"]:idx["table",g["scope"],g["number"]].append(g["id"])
    for n in nodes:
        if n["kind"]=="caption":continue
        txt=norm(n["text"])
        for x in REF.finditer(txt):
            k=x["kind"].lower();kind="table" if k.startswith("таблиц") else "figure" if k.startswith(("рисунок","рисунк","рис.")) else "clause"
            requested,private=numbers(x["nums"])
            scope="appendix:"+x["scope"] if x["scope"] else n["scope"]
            owner=semantic.reference_owner(txt,x.start(),x.end())
            options={number:[] if owner else idx[kind,scope,number] for number in requested}
            exact=bool(requested) and all(len(v)==1 for v in options.values())
            # Private-use glyph may be a dash, but cannot be certified from text alone.
            state="external_object_candidate" if owner else "linked_by_number" if exact and not private else "glyph_review_required" if exact and private else "unresolved"
            result.append({"id":f"ref:{len(result)+1}","source_node_id":n["id"],"source_line_ids":n["source_line_ids"],"pages":n["pages"],"as_cited":x.group(),"source_text":txt,"offset":x.start(),"kind":kind,"scope":scope,"requested_numbers":requested,"target_candidates":options,"state":state,"external_owner_candidate":owner})
    return result

def normalize_tables(raw,groups,parts):
    """Row-preserving view; dedup only exact repeated header display; cell text, empties and None retained."""
    part_by={p["id"]:p for p in parts};out=[];issues=[]
    for g in groups:
        frags=[part_by[i] for i in g["fragment_ids"]]
        header=None;rows=[];status="single_fragment_candidate";previous=None
        for frag in frags:
            table=raw[frag["source_table_index"]];rr=table["rows"]
            if not isinstance(rr,list) or any(not isinstance(r,list) for r in rr):raise ValueError("invalid table rows")
            widths={len(r) for r in rr}
            if len(widths)>1:issues.append({"code":"ragged_table","table_id":g["id"],"fragment_id":frag["id"]})
            candidate=rr[:2] if len(rr)>=2 and len(rr[0])>0 and rr[1]==[str(i+1) for i in range(len(rr[0]))] else None
            if previous is None:header=candidate
            matched=bool(previous and header and candidate==header and frag["columns"]==previous["columns"] and isinstance(frag["page"],int) and isinstance(previous["page"],int) and frag["page"]==previous["page"]+1)
            if previous:
                if not matched:issues.append({"code":"continuation_header_mismatch","table_id":g["id"],"fragment_id":frag["id"]})
                status="continuation_candidate_needs_review"
            for i,cells in enumerate(rr):
                role="repeated_header_candidate" if matched and i<2 else "source_row"
                rows.append({"fragment_id":frag["id"],"source_row":i,"page":frag["page"],"cells":cells,"role":role,"display_in_combined_candidate":role=="source_row"})
            previous=frag
        out.append({"id":g["id"],"number":g["number"],"scope":g["scope"],"caption_id":g.get("caption_id"),"fragment_ids":g["fragment_ids"],"state":status,"rows":rows,"cell_values_verified":False,"merged_cells_inferred":False})
    return out,issues

def formula_regions(raw,base_formulas):
    """Recover special-font equation anchors without reconstructing the expression."""
    by=collections.defaultdict(list);out=[]
    for r in raw:by[r["page"]].append(r)
    for r in raw:
        special=any("\uf03d" in s.get("text","") and s.get("font","").lower().startswith("symbol") for s in r.get("spans",[]))
        if not special or not r.get("bbox"):continue
        y=(r["bbox"][1]+r["bbox"][3])/2
        neighbors=[q for q in by[r["page"]] if q.get("bbox") and abs((q["bbox"][1]+q["bbox"][3])/2-y)<=25]
        if not neighbors:neighbors=[r]
        b=[min(q["bbox"][0] for q in neighbors),min(q["bbox"][1] for q in neighbors),max(q["bbox"][2] for q in neighbors),max(q["bbox"][3] for q in neighbors)]
        out.append({"id":f"formula_region:{len(out)+1}","page":r["page"],"bbox":b,"anchor_line_id":r["id"],"source_line_ids":[q["id"] for q in neighbors],"source_fragments":[{"id":q["id"],"text":q["text"],"bbox":q["bbox"]} for q in neighbors],"state":"special_font_equation_candidate","expression":None,"executable":False,"page_image":f"../../../packages/{{SOURCE}}/pages/{r['page']:04d}.png"})
    for f in base_formulas:
        loc=f["source"];out.append({"id":f"formula_region:{len(out)+1}","page":loc.get("page"),"bbox":loc.get("bbox"),"anchor_line_id":loc["id"],"source_line_ids":[loc["id"]],"source_fragments":[{"id":loc["id"],"text":f["expression_original"],"bbox":loc.get("bbox")}],"state":"operator_text_candidate","expression":None,"executable":False})
    return out

def validate_evidence(raw,roles,logical,nodes,reqs,terms,parts,groups,tables,links):
    ids=[r["id"] for r in raw];idset=set(ids)
    if len(ids)!=len(idset) or set(roles)!=idset:raise ValueError("source roles mismatch")
    if set(roles.values())-{"narrative","table","page_furniture"}:raise ValueError("unknown source role")
    expected={i for i,v in roles.items() if v=="narrative"}
    for rows in (logical,nodes):
        c=collections.Counter(i for r in rows for i in r["source_line_ids"])
        if set(c)!=expected or any(v!=1 for v in c.values()):raise ValueError("narrative coverage mismatch")
    owner={n["id"]:n for n in nodes}
    if len(owner)!=len(nodes):raise ValueError("duplicate node")
    for n in nodes:
        parent=n["parent_id"];seen={n["id"]}
        while parent:
            if parent in seen or parent not in owner:raise ValueError("invalid/cyclic structural parent")
            seen.add(parent);parent=owner[parent]["parent_id"]
    for r in reqs+terms:
        loc=r["location"];n=owner[loc["node_id"]]
        if loc["source_line_ids"]!=n["source_line_ids"] or loc["pages"]!=n["pages"]:raise ValueError("unanchored semantic candidate")
        if r.get("source_text",r.get("definition_source"))!=norm(n["text"]):raise ValueError("candidate text differs from structural source")
    part_by={p["id"]:p for p in parts}
    if len(part_by)!=len(parts) or sorted(p["source_table_index"] for p in parts)!=list(range(len(tables))):raise ValueError("table fragment mapping mismatch")
    line_counts=collections.Counter(i for f in parts for i in f["source_line_ids"])
    if set(line_counts)!={i for i,r in roles.items() if r=="table"} or any(v!=1 for v in line_counts.values()):raise ValueError("table line attribution mismatch")
    if collections.Counter(i for g in groups for i in g["fragment_ids"])!=collections.Counter(part_by.keys()):raise ValueError("table group partition mismatch")
    target_ids=set(owner)|{g["id"] for g in groups}
    for l in links:
        if l["source_node_id"] not in owner or not set(l["source_line_ids"])<=idset or not all(i in target_ids for v in l["target_candidates"].values() for i in v):raise ValueError("dangling link evidence")
    return {"source_line_partition":"PASS","structural_tree":"PASS","candidate_locators":"PASS","table_fragment_partition":"PASS","reference_targets":"PASS"}

def graph(nodes,tables,parts,reqs,terms,links,external,formulas):
    vertex={};edges=[]
    def add(i,t,**data):
        if i in vertex:raise ValueError("duplicate graph vertex "+i)
        vertex[i]={"id":i,"type":t,**data}
    def edge(a,b,k,state="structural"):
        edges.append({"source":a,"target":b,"kind":k,"state":state})
    for n in nodes:add(n["id"],n["kind"],label=n["label"],pages=n["pages"],source_line_ids=n["source_line_ids"])
    for n in nodes:
        if n["parent_id"]:edge(n["parent_id"],n["id"],"contains")
    for t in tables:
        add(t["id"],"table_group",label=t["number"],state=t["state"])
        if t.get("caption_id"):edge(t["caption_id"],t["id"],"caption_of","candidate")
    for f in parts:
        add(f["id"],"table_fragment",page=f["page"],source_line_ids=f["source_line_ids"]);edge(f["group_id"],f["id"],"contains_fragment")
    for r in reqs:add(r["id"],"requirement_candidate",state="unverified");edge(r["location"]["node_id"],r["id"],"has_candidate")
    for i,r in enumerate(terms,1):
        k=f"definition:{i}";add(k,"definition_candidate",label=r["term"]);edge(r["location"]["node_id"],k,"defines_candidate")
    for l in links:
        add(l["id"],"reference_occurrence",label=l["as_cited"],state=l["state"]);edge(l["source_node_id"],l["id"],"cites")
        for ts in l["target_candidates"].values():
            for t in ts:edge(l["id"],t,"candidate_target",l["state"])
    entities={}
    for i,r in enumerate(external,1):
        if r["state"]=="self_reference_candidate":continue
        label=r["designation_candidate"] or norm(r["as_cited"]);k="external:"+adapter.sha(label.encode())[:24]
        if k not in entities:entities[k]=label;add(k,"external_document_candidate",label=label,state="identity_unverified")
        q=f"external_occurrence:{i}";add(q,"external_reference_occurrence",label=r["as_cited"]);edge(r["source"]["node_id"],q,"cites");edge(q,k,"external_candidate","unverified")
    line_owners={i:n["id"] for n in nodes for i in n["source_line_ids"]}
    line_owners.update({i:f["id"] for f in parts for i in f["source_line_ids"]})
    for f in formulas:
        add(f["id"],"formula_region_candidate",page=f["page"],state=f["state"])
        if f["anchor_line_id"] in line_owners:edge(line_owners[f["anchor_line_id"]],f["id"],"has_formula_region","unverified")
    if any(e["source"] not in vertex or e["target"] not in vertex for e in edges):raise ValueError("graph has dangling endpoint")
    return {"schema":"doxy.ntd.candidate_graph.v1","nodes":list(vertex.values()),"edges":edges,"normative_release":"blocked"}

def verify(path,base_hash=None,semantic_hash=None):
    p=Path(path);m=adapter.read(p/"manifest.json")
    if m["schema"]!="doxy.ntd.audit.v1":raise ValueError("wrong audit schema")
    if base_hash and m["base_manifest_sha256"]!=base_hash:raise ValueError("base manifest changed")
    if semantic_hash and m["semantic_manifest_sha256"]!=semantic_hash:raise ValueError("semantic manifest changed")
    for f,h in m["files"].items():
        q=(p/f).resolve()
        if not q.is_relative_to(p.resolve()) or adapter.sha(q.read_bytes())!=h:raise ValueError("audit layer hash mismatch: "+f)
    return m

def analyze(pkg,root):
    pkg=Path(pkg);root=Path(root);base=adapter.verify(pkg);digest=base["source_sha256"]
    sem=semantic.analyze(pkg,root);sp=root/"semantic/v11"/digest
    bh=adapter.sha((pkg/"manifest.json").read_bytes());sh=adapter.sha((sp/"manifest.json").read_bytes())
    dest=root/"audit/v11"/digest
    if dest.exists():return verify(dest,bh,sh)
    dest.parent.mkdir(parents=True,exist_ok=True);tmp=Path(tempfile.mkdtemp(prefix=".work-",dir=dest.parent))
    try:
        def read(n):return adapter.read(sp/(n+".json"))
        raw=adapter.read(pkg/"text.json");tables=adapter.read(pkg/"tables.json")
        nodes=read("structure");parts=read("table_fragments");groups=read("table_groups");reqs=read("requirements");terms=read("definitions");external=read("external_references")
        links=resolve_links(nodes,groups)
        checks=validate_evidence(raw,read("source_line_roles"),read("logical_lines"),nodes,reqs,terms,parts,groups,tables,links)
        normalized,issues=normalize_tables(tables,groups,parts)
        formulas=formula_regions(raw,adapter.read(pkg/"formula_candidates.json"))
        for f in formulas:
            if "page_image" in f:f["page_image"]=f["page_image"].replace("{SOURCE}",digest)
        raw_ids={r["id"] for r in raw}
        if any(f["anchor_line_id"] not in raw_ids or not set(f["source_line_ids"])<=raw_ids for f in formulas):raise ValueError("unanchored formula region")
        checks["formula_region_locators"]="PASS"
        gr=graph(nodes,normalized,parts,reqs,terms,links,external,formulas)
        checks["graph_integrity"]="PASS"
        expected_rows=sum(len(t["rows"]) for t in tables)
        rowcount=sum(len(t["rows"]) for t in normalized)
        if expected_rows!=rowcount:raise ValueError("normalized rows lost")
        fragment_index={f["id"]:f["source_table_index"] for f in parts}
        seen=set()
        for t in normalized:
            for row in t["rows"]:
                key=(fragment_index[row["fragment_id"]],row["source_row"])
                if key in seen or row["cells"]!=tables[key[0]]["rows"][key[1]]:raise ValueError("normalized row changed or duplicated")
                seen.add(key)
        checks["table_rows_preserved"]="PASS"
        pending=sum(l["state"] not in ("linked_by_number","external_object_candidate") for l in links)
        if pending:issues.append({"code":"references_need_review","count":pending})
        if formulas:issues.append({"code":"formula_regions_need_review","count":len(formulas)})
        if any(len(g["fragment_ids"])>1 for g in groups):issues.append({"code":"table_continuations_require_semantic_verification"})
        issues+= [x for x in sem["issues"] if x["code"] not in ("unresolved_internal_reference_candidates","table_continuations_require_semantic_verification")]
        metrics={"source_lines":len(raw),"structural_nodes":len(nodes),"requirements_with_source":len(reqs),"definition_candidates":len(terms),"table_groups":len(groups),"table_fragments":len(parts),"table_rows_preserved":rowcount,"repeated_header_rows":sum(r["role"]=="repeated_header_candidate" for t in normalized for r in t["rows"]),"internal_reference_occurrences":sum(l["state"]!="external_object_candidate" for l in links),"external_object_reference_candidates":sum(l["state"]=="external_object_candidate" for l in links),"references_linked_by_number":sum(l["state"]=="linked_by_number" for l in links),"references_glyph_review":sum(l["state"]=="glyph_review_required" for l in links),"unresolved_references":sum(l["state"]=="unresolved" for l in links),"formula_region_candidates":len(formulas),"special_font_equation_candidates":sum(f["state"]=="special_font_equation_candidate" for f in formulas),"graph_nodes":len(gr["nodes"]),"graph_edges":len(gr["edges"]),"external_entity_candidates":sum(n["type"]=="external_document_candidate" for n in gr["nodes"])}
        result={"schema":"doxy.ntd.audit.v1","audit_version":VERSION,"source_sha256":digest,"base_manifest_sha256":bh,"semantic_manifest_sha256":sh,"state":"audit_quarantine" if sem["state"]=="semantic_quarantine" or base["state"]=="quarantined" else "audit_structural_pass_unverified","designation":base["designation_candidate"],"metrics":metrics,"checks":checks,"issues":issues,"ai_review":"not_requested","normative_release":"blocked","official_status":"not_verified"}
        for n,v in {"normalized_tables":normalized,"internal_links":links,"formula_regions":formulas,"graph":gr}.items():adapter.jsonwrite(tmp/(n+".json"),v)
        result["files"]={p.name:adapter.sha(p.read_bytes()) for p in tmp.iterdir() if p.is_file()}
        adapter.jsonwrite(tmp/"manifest.json",result);verify(tmp,bh,sh);os.replace(tmp,dest);return result
    finally:
        if tmp.exists():shutil.rmtree(tmp)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,required=True);a=p.parse_args()
    for pkg in sorted((a.workspace/"packages").glob("[0-9a-f]*")):
        try:print(json.dumps(analyze(pkg,a.workspace),ensure_ascii=False))
        except Exception as e:print(json.dumps({"package":pkg.name,"state":"error","detail":str(e)},ensure_ascii=False))
