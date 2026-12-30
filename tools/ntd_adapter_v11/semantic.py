"""Doxy semantic candidate layer v0.3. Never promotes extracted material to legally valid norms."""
from __future__ import annotations
import argparse, collections, hashlib, json, os, re, shutil, tempfile
from pathlib import Path
import adapter

VERSION="1.1"
APP=re.compile(r"^приложение\s*(?:№|N)?\s*([0-9]+|[А-ЯA-Z])(?:\s|$|[.:])",re.I)
ROMAN=re.compile(r"^([IVXLCDM]+)\.\s+([^\W\d_].*)$",re.I)
NAMED=re.compile(r"^(раздел|глава|статья|часть)\s+(\d+(?:\.\d+)*|[IVXLCDM]+)\s*\.?\s*(.*)$",re.I)
NUMBER=re.compile(r"^(\d+(?:\.\d+)*)(?:\.\s+|(?<=\d)\s+)([^\W\d_].*)$",re.UNICODE)
DOTTED=re.compile(r"^\d+(?:\.\d+)+\.?\s+[^\W\d_]")
LIST=re.compile(r"^([а-яёa-z]|\d{1,3})\)\s+(.+)$",re.I)
DEF=re.compile(r"^«([^»]{1,140})»(?:\s*,\s*«[^»]+»)*\s*[–—-]\s*(.+)$")
CAPTION=re.compile(r"^(таблица|рисунок|рис\.)\s*(\d+(?:\.\d+)*[а-яa-z]?)(?:\s*([–—-])?\s*(.*))?$",re.I)
CUE=re.compile(r"\b(?:долж(?:ен|на|но|ны)|не\s+допуска(?:ется|ются)|допуска(?:ется|ются)|необходимо|следует|запреща(?:ется|ются)|обязан(?:а|о|ы)?|требуется|предусматрива(?:ется|ются)|осуществля(?:ется|ются)|подлеж(?:ит|ат)|обеспечива(?:ется|ются)|устанавлива(?:ется|ются)|определя(?:ется|ются)|включа(?:ет|ют)|применя(?:ется|ются)|разреша(?:ется|ются)|не\s+долж(?:ен|на|но|ны))\b",re.I)
CONDITION=re.compile(r"\b(?:в случае|при|если|за исключением|кроме|при условии|не распространяется|в зависимости от|при наличии)\b",re.I)
NUMERIC=re.compile(r"(?:не\s+более|не\s+менее|свыше|более|менее|до|от)\s+\d+(?:[,.]\d+)?|\d+(?:[,.]\d+)?\s*(?:МПа|мм|м[³3]|%|°С|ºС|кг)\b",re.I)
TREF=re.compile(r"\b(таблиц[а-яё]*|рисунк[а-яё]*|рис\.)\s*(\d+(?:\.\d+)*[а-яa-z]?)(?:\s+приложени[яеи]\s*(?:№|N)?\s*(\d+))?",re.I)
PREF=re.compile(r"\b(пункт[а-яё]*|п\.)\s*(\d+(?:\.\d+)*)(?:\s+приложени[яеи]\s*(?:№|N)?\s*(\d+))?",re.I)
LAW=re.compile(r"\b(?:решени[еяюим]+|приказ[а-яё]*|постановлени[еяюим]+|соглашени[еяюим]+)\b[^.!?;]{0,180}?\bот\s+\d{1,2}(?:[.\-/]\d{1,2}[.\-/]\d{2,4}|\s+[а-яё]+\s+\d{4}(?:\s*года|\s*г\.)?)(?:\s*№\s*[\w.\-/]+)?",re.I)
def norm(s):return re.sub(r"\s+"," ",s).strip()
def center(b):return ((b[0]+b[2])/2,(b[1]+b[3])/2)
def split_layout(raw,pages,tables):
    """Table regions stay separate. Merge visually aligned PDF fragments, preserving exact source line IDs."""
    dims={p["page"]:p for p in pages}
    tables_by=collections.defaultdict(list)
    for i,t in enumerate(tables,1):
        if t.get("bbox") and t.get("page") is not None:tables_by[t["page"]].append((i,t["bbox"]))
    marginal=collections.defaultdict(set)
    def margin_key(r):
        d=dims.get(r.get("page")); b=r.get("bbox")
        if not d or not b:return None
        y=center(b)[1]/d["height"]
        if not (y<=.055 or y>=.945):return None
        t=norm(r["text"])
        t=re.sub(r"(?i)^страница\s+\d+$","страница #",t)
        return (t,round(y,2),round(b[0]/d["width"],1))
    for r in raw:
        k=margin_key(r)
        if k:marginal[k].add(r["page"])
    repeated={k for k,v in marginal.items() if len(v)>=max(3,(len(dims)+1)//2)}
    categories={};table_lines=collections.defaultdict(list);narrative=[];by=collections.defaultdict(list)
    for r in raw:
        bbox=r.get("bbox");page=r.get("page");t=norm(r["text"])
        if bbox and page in dims:
            x,y=center(bbox);dim=dims[page]
            matches=[i for i,b in tables_by[page] if b[0]-1<=x<=b[2]+1 and b[1]-1<=y<=b[3]+1]
            if matches:
                categories[r["id"]]="table";table_lines[matches[0]].append(r["id"]);continue
            if margin_key(r) in repeated or (t.isdecimal() and bbox[1]<dim["height"]*.09) or (re.fullmatch(r"https?://\S+|www\.\S+",t,re.I) and bbox[1]>dim["height"]*.87):
                categories[r["id"]]="page_furniture";continue
        categories[r["id"]]="narrative";by[page].append(r)
    for page,records in by.items():
        if page is None or any(not r.get("bbox") for r in records):
            for r in records:narrative.append({"page":page,"text":norm(r["text"]),"source_line_ids":[r["id"]],"bbox":r.get("bbox")})
            continue
        bands=[]
        # y-center tolerance relative to average line height; use baseline ordering for split fragments.
        for r in sorted(records,key=lambda q:(center(q["bbox"])[1],q["bbox"][0])):
            b=r["bbox"];y=center(b)[1];h=b[3]-b[1]
            if bands and abs(y-bands[-1][0])<=min(3.0,max(1.0,h*.22)):bands[-1][1].append(r)
            else:bands.append((y,[r]))
        for _,band in bands:
            band.sort(key=lambda q:q["bbox"][0]);groups=[]
            for r in band:
                # Broad gaps can be separate columns; preserve separate blocks instead of guessing order.
                if groups and r["bbox"][0]-max(q["bbox"][2] for q in groups[-1])<=max(72,(r["bbox"][3]-r["bbox"][1])*5):
                    groups[-1].append(r)
                else:groups.append([r])
            for group in groups:
                bs=[r["bbox"] for r in group]
                narrative.append({"page":page,"text":norm(" ".join(r["text"] for r in group)),"source_line_ids":[r["id"] for r in group],"bbox":[min(b[0] for b in bs),min(b[1] for b in bs),max(b[2] for b in bs),max(b[3] for b in bs)]})
    for i,r in enumerate(narrative,1):r["id"]=f"logical:{i:06d}"
    return narrative,categories,table_lines

OWNER=re.compile(r"(?:ТУ|РД|ОСТ|ГОСТ(?:\s+Р)?|СТО\s+[А-ЯЁA-Z]+)\s*[- ]?\s*\d[\d.\-/А-ЯЁA-Z]*",re.I)
def reference_owner(text,start,end):
    tail=text[end:end+120];prev=text[max(0,start-150):start]
    tail=re.sub(r"^(?:\s*(?:,|и|[-–—])\s*\d+(?:\.\d+)*)*","",tail,flags=re.I)
    m=OWNER.match(tail.lstrip(" ,:"))
    if m:return adapter.canonical(m.group().rstrip("."))
    m=re.search(r"("+OWNER.pattern+r")\s*\(\s*$",prev,re.I)
    if m:return adapter.canonical(m[1].rstrip("."))
    return None

def build_tree(lines,source):
    nodes=[];issues=[];scope="main";root=None;heading=None;clause=None;leaf=None;stack=[];captions=[];note_mode=False;seen=collections.defaultdict(list)
    def create(kind,label,row,parent=None):
        x={"id":f"{source}:{kind}:{row['source_line_ids'][0]}","kind":kind,"label":label,"scope":scope,"parent_id":parent["id"] if parent else None,"logical_line_ids":[],"source_line_ids":[],"pages":[],"text":"","state":"candidate"}
        nodes.append(x);return x
    def add(x,row):
        x["logical_line_ids"].append(row["id"]);x["source_line_ids"].extend(row["source_line_ids"])
        if row["page"] is not None and row["page"] not in x["pages"]:x["pages"].append(row["page"])
        x["text"]+=("\n" if x["text"] else "")+row["text"]
    for row in lines:
        t=row["text"];m=APP.match(t)
        if m:
            note_mode=False;scope="appendix:"+m.group(1).upper();root=create("appendix",m.group(1),row);heading=None;clause=None;leaf=root;stack=[]
            add(leaf,row);continue
        m=NAMED.match(t)
        rom=ROMAN.match(t) if not m else None
        if m or rom:
            note_mode=False
            label=m.group(2) if m else rom.group(1).upper();kind=m.group(1).lower() if m else "section"
            if kind=="статья":
                clause=create("article",label,row,heading or root);leaf=clause;stack=[]
            else:
                heading=create("section",label,row,root);clause=None;leaf=heading;stack=[]
            add(leaf,row);continue
        note=re.match(r"^примечани[ея]\s*[:.]?\s*(.*)$",t,re.I)
        if note:
            note_mode=True;leaf=create("note", "1" if re.match(r"^1\.\s",note.group(1)) else "",row,clause or heading or root);add(leaf,row);continue
        m=CAPTION.match(t)
        if m:
            note_mode=False
            leaf=create("caption",m.group(2),row,heading or root);leaf["object_kind"]="table" if m.group(1).lower()=="таблица" else "figure";captions.append(leaf);add(leaf,row);continue
        m=NUMBER.match(t)
        if m and m.group(1).isdecimal():
            letter_text="".join(ch for ch in m.group(2) if ch.isalpha())
            if len(letter_text)>=5 and letter_text.isupper():
                note_mode=False;heading=create("section",m.group(1),row,root);clause=None;leaf=heading;stack=[];add(leaf,row);continue
        # One-level clause must end in dot, unlike an isolated table numeric value.
        if m and ("." in m.group(1) or re.match(r"^\d+\.\s",t)):
            label=m.group(1);part=label.split(".")
            if note_mode and label.isdecimal():
                leaf=create("note",label,row,clause or heading or root);add(leaf,row);continue
            note_mode=False
            parent=heading or root
            if len(part)>1:
                while stack and not label.startswith(stack[-1]["label"]+"."):stack.pop()
                if stack:parent=stack[-1]
            else:stack=[]
            clause=create("clause",label,row,parent);stack.append(clause);leaf=clause
            if any(re.search(r"термин[а-яё]*.{0,100}определени",anc["text"],re.I) for anc in stack[:-1]+([heading] if heading else [])):
                term=re.match(r"^([^:]{1,140}):\s*",m.group(2))
                if term and len(part)>=2 and not re.match(r"^(?:в настоящем|в данном|далее примен|следующие )",term[1],re.I) and re.search(r"[А-Яа-яЁё]",term[1]):clause["definition_term_candidate"]=term[1].strip().rstrip(",").rstrip()
            seen[scope].append((label,clause["id"]));add(leaf,row);continue
        m=DEF.match(t)
        if m:
            leaf=create("definition",m.group(1),row,clause or heading or root);add(leaf,row);continue
        m=LIST.match(t)
        if m:
            leaf=create("list_item",m.group(1),row,clause or heading or root);add(leaf,row);continue
        if leaf is None:leaf=create("preamble","",row,root)
        add(leaf,row)
    for sc,items in seen.items():
        single=[int(n) for n,_ in items if n.isdecimal()]
        if len(single)>=2:
            if len(single)!=len(set(single)):issues.append({"code":"duplicate_simple_clause_number","scope":sc,"numbers":[n for n,c in collections.Counter(single).items() if c>1]})
            missing=sorted(set(range(min(single),max(single)+1))-set(single))
            if missing:issues.append({"code":"simple_clause_number_gaps","scope":sc,"numbers":missing})
    if not any(n["kind"] in ("clause","article") for n in nodes):issues.append({"code":"no_structural_clauses_detected"})
    return nodes,captions,issues

def explicit_continuation(t,prev):
    a=t.get("rows",[]);b=prev.get("rows",[])
    return bool(a and b and a[0]==b[0] and any(x for x in a[0]))

def table_map(tables,table_lines,captions,lines):
    rows={r["id"]:r for r in lines}
    groups=[];parts=[]
    for i,t in enumerate(tables,1):
        page=t.get("page");b=t.get("bbox");candidates=[]
        for c in captions:
            if c["object_kind"]!="table":continue
            rr=rows[c["logical_line_ids"][0]]
            if rr["page"]==page and b and rr.get("bbox") and 0<=b[1]-rr["bbox"][3]<=200:candidates.append((rr["bbox"][3],c))
        c=max(candidates,key=lambda x:x[0])[1] if candidates else None
        if not c and page and b and b[1]<180 and not any(x["page"]==page for x in parts):
            prev=[cc for cc in captions if cc["object_kind"]=="table" and not any(g.get("caption_id")==cc["id"] for g in groups) and (rr:=rows[cc["logical_line_ids"][0]])["page"]==page-1 and rr.get("bbox")]
            if prev:
                cc=max(prev,key=lambda q:rows[q["logical_line_ids"][0]]["bbox"][3]); rr=rows[cc["logical_line_ids"][0]]
                later=[l for l in lines if l["page"]==page-1 and l.get("bbox") and l["bbox"][1]>rr["bbox"][3]+3]
                if not later:c=cc
        geom=t.get("bbox");cols=max((len(r) for r in t.get("rows",[])),default=0)
        if c and not any(g.get("caption_id")==c["id"] for g in groups):
            g={"id":f"table_group:{len(groups)+1}","number":c["label"],"scope":c["scope"],"caption_id":c["id"],"fragment_ids":[],"state":"candidate_caption_match"}
            groups.append(g)
        elif not c and parts and page is not None and parts[-1]["page"] is not None and page==parts[-1]["page"]+1 and geom and geom[1]<100 and cols==parts[-1]["columns"] and explicit_continuation(t,tables[parts[-1]["source_table_index"]]):
            g=next(x for x in groups if x["id"]==parts[-1]["group_id"])
            g["state"]="candidate_continuation_not_merged"
        else:
            g={"id":f"table_group:{len(groups)+1}","number":None,"scope":None,"caption_id":None,"fragment_ids":[],"state":"unlabelled_candidate"};groups.append(g)
        part={"id":f"table_fragment:{i}","page":page,"bbox":geom,"columns":cols,"source_table_index":i-1,"source_line_ids":table_lines[i],"group_id":g["id"],"state":"unverified"}
        g["fragment_ids"].append(part["id"]);parts.append(part)
    return groups,parts

def analyze(pkg,out_root):
    pkg=Path(pkg);out_root=Path(out_root);m=adapter.verify(pkg);digest=m["source_sha256"]
    out=out_root/"semantic"/"v11"/digest
    if out.exists():
        previous=verify(out)
        if previous["base_package_sha256"]!=adapter.sha((pkg/"manifest.json").read_bytes()):raise ValueError("base package version mismatch")
        return previous
    out.parent.mkdir(parents=True,exist_ok=True);tmp=Path(tempfile.mkdtemp(prefix=".work-",dir=out.parent))
    try:
        raw=adapter.read(pkg/"text.json");pages=adapter.read(pkg/"pages.json");tables=adapter.read(pkg/"tables.json")
        logical,categories,table_lines=split_layout(raw,pages,tables)
        nodes,captions,issues=build_tree(logical,digest[:12]);by_id={n["id"]:n for n in nodes}
        groups,parts=table_map(tables,table_lines,captions,logical)
        requirements=[];terms=[];links=[];external=[];contexts=[]
        table_idx=collections.defaultdict(list)
        for g in groups:
            if g["number"]:table_idx[(g["scope"],g["number"])].append(g["id"])
        clause_idx=collections.defaultdict(list)
        for n in nodes:
            if n["kind"]=="clause":clause_idx[(n["scope"],n["label"])].append(n["id"])
        for n in nodes:
            text=norm(n["text"]);location={"node_id":n["id"],"source_line_ids":n["source_line_ids"],"pages":n["pages"]}
            if n["kind"]=="definition" or n.get("definition_term_candidate"):
                lead=re.split(r"\s*[–—-]\s*",text,maxsplit=1)[0]
                terms.append({"term":n.get("definition_term_candidate",n["label"]),"aliases":re.findall(r"«([^»]+)»",lead)[1:],"definition_source":text,"location":location,"state":"candidate"})
            cues=list(dict.fromkeys(x.group().lower() for x in CUE.finditer(text)));conditions=list(dict.fromkeys(x.group().lower() for x in CONDITION.finditer(text)));quantities=[x.group() for x in NUMERIC.finditer(text)]
            if n["kind"] in ("clause","article","list_item","section","note"):
                contexts.append({"node_id":n["id"],"parent_id":n["parent_id"],"location":location,"state":"context_not_classified"})
            if n["kind"] in ("clause","article","list_item","section","note") and (cues or conditions or quantities):
                requirements.append({"id":n["id"]+":requirement","source_text":text,"location":location,"parent_id":n["parent_id"],"modality_markers":cues,"condition_markers":conditions,"quantity_candidates":quantities,"state":"candidate","applicability":"not_assessed","executable":False})
            if n["kind"]!="caption":
                for pattern,idx,kind in [(TREF,table_idx,"object"),(PREF,clause_idx,"clause")]:
                    for x in pattern.finditer(text):
                        if kind=="object" and not x.group(1).lower().startswith("таблиц"):continue
                        owner=reference_owner(text,x.start(),x.end())
                        if owner:
                            external.append({"as_cited":x.group()+" "+owner,"designation_candidate":owner,"source":location,"state":"external_object_candidate"})
                            continue
                        sc="appendix:"+x.group(3) if x.group(3) else n["scope"]
                        targets=idx[(sc,x.group(2))]
                        # No implicit resolution of generic clause/table ranges.
                        tail=text[x.end():x.end()+10]
                        ambiguous=bool(re.match(r"\s*[-–—\uf02d\uf02d]\s*\d",tail)) or bool(re.match(r"\s*(?:,|и)\s*\d",tail))
                        links.append({"source":location,"as_cited":x.group(),"scope_candidate":sc,"target_candidates":targets,"state":"unique_candidate" if len(targets)==1 and not ambiguous else "unresolved"})
            for x in adapter.DESIGNATION.finditer(text):
                external.append({"as_cited":x.group(),"designation_candidate":adapter.canonical(x.group()),"source":location,"state":"self_reference_candidate" if adapter.canonical(x.group())==m["designation_candidate"] else "not_verified"})
            for x in LAW.finditer(text):
                external.append({"as_cited":x.group(),"designation_candidate":None,"source":location,"state":"identity_unresolved"})
        owners=collections.Counter(i for n in nodes for i in n["source_line_ids"]);all_ids={r["id"] for r in raw}
        coverage=(set(owners)=={k for k,v in categories.items() if v=="narrative"} and all(v==1 for v in owners.values()) and set(categories)==all_ids)
        if not coverage:raise ValueError("Semantic source-line coverage mismatch")
        if any(len(g["fragment_ids"])>1 for g in groups):issues.append({"code":"table_continuations_require_semantic_verification"})
        if any(x["state"]!="unique_candidate" for x in links):issues.append({"code":"unresolved_internal_reference_candidates","count":sum(x["state"]!="unique_candidate" for x in links)})
        if any(x.get("code")=="ocr_unavailable_or_failed" for x in m["issues"]):issues.append({"code":"incomplete_source_extraction"})
        # Structural coverage is a data consistency check, not content completeness.
        metrics={"source_lines":len(raw),"logical_lines":len(logical),"table_source_lines":sum(v=="table" for v in categories.values()),"page_furniture_lines":sum(v=="page_furniture" for v in categories.values()),"numbered_clauses":sum(n["kind"]=="clause" for n in nodes),"articles":sum(n["kind"]=="article" for n in nodes),"sections":sum(n["kind"]=="section" for n in nodes),"appendices":sum(n["kind"]=="appendix" for n in nodes),"list_items":sum(n["kind"]=="list_item" for n in nodes),"definitions":len(terms),"notes":sum(n["kind"]=="note" for n in nodes),"normative_context_candidates":len(contexts),"requirement_candidates":len(requirements),"table_fragments":len(parts),"table_groups":len(groups),"internal_reference_candidates":len(links),"external_reference_candidates":len(external),"unresolved_internal_references":sum(x["state"]!="unique_candidate" for x in links)}
        substantial=[x for x in issues if x["code"] in ("no_structural_clauses_detected","simple_clause_number_gaps","duplicate_simple_clause_number","incomplete_source_extraction")]
        state="semantic_quarantine" if substantial else "semantic_candidates_unverified"
        result={"schema":"doxy.ntd.semantic_candidate.v1","semantic_version":VERSION,"source_sha256":digest,"base_package_sha256":adapter.sha((pkg/"manifest.json").read_bytes()),"designation_candidate":m["designation_candidate"],"state":state,"normative_release":"blocked","metrics":metrics,"checks":{"source_line_partition":"PASS","parent_ids":"PASS" if all(n["parent_id"] is None or n["parent_id"] in by_id for n in nodes) else "FAIL","normative_semantics":"NOT_VERIFIED","official_status":"NOT_VERIFIED"},"issues":issues}
        if result["checks"]["parent_ids"]!="PASS":raise ValueError("dangling structural parent")
        for name,obj in {"logical_lines":logical,"source_line_roles":categories,"structure":nodes,"table_groups":groups,"table_fragments":parts,"definitions":terms,"requirements":requirements,"normative_contexts":contexts,"internal_references":links,"external_references":external}.items():adapter.jsonwrite(tmp/(name+".json"),obj)
        result["files"]={p.name:adapter.sha(p.read_bytes()) for p in tmp.iterdir() if p.is_file()}
        adapter.jsonwrite(tmp/"manifest.json",result)
        verify(tmp)
        os.replace(tmp,out);return result
    finally:
        if tmp.exists():shutil.rmtree(tmp)
def verify(p):
    p=Path(p);m=adapter.read(p/"manifest.json")
    for f,h in m["files"].items():
        q=(p/f).resolve()
        if not q.is_relative_to(p.resolve()) or adapter.sha(q.read_bytes())!=h:raise ValueError("semantic layer hash mismatch: "+f)
    return m
def reprocess(root):
    root=Path(root);results=[]
    for p in sorted((root/"packages").glob("[0-9a-f]*")):
        try:results.append(analyze(p,root))
        except Exception as e:results.append({"package":p.name,"state":"error","detail":str(e)})
    return results
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,required=True);a=p.parse_args()
    print(json.dumps(reprocess(a.workspace),ensure_ascii=False,indent=2))
