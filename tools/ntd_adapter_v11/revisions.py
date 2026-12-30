"""Conservative amendment/edition analysis. Immutable candidate drafts; never normative activation."""
from __future__ import annotations
import collections, itertools, json, os, re, shutil, tempfile, uuid
from pathlib import Path
import adapter, knowledge, semantic

SCHEMA="doxy.ntd.revisions.v1"
MAX_PAIRS=20
NUM=r"\d+(?:\.\d+)*"
MARKER=r"(?:№|N|No\.?)?"
NOTICE=re.compile(r"извещени[ея]\s*(?:[^.\n]{0,80}?\s+)?об\s+изменени[ия]\s*"+MARKER+r"\s*(\d+)|\bизменение\s*"+MARKER+r"\s*(\d+)",re.I)
INTEGRATED=re.compile(r"\b(?:с\s+изменениями|с\s+изм\.)\s*"+MARKER+r"\s*(\d+(?:\s*(?:[-–—,;]|\bи\b)\s*\d+)*)",re.I)
EFFECTIVE=re.compile(r"(?:применяется\s+с|срок\s+внедрения\s+с|вводится\s+с)\s*(\d{2}\.\d{2}\.\d{4})",re.I)
NUMBERED=re.compile(r"^\s*(\d+)[.)]\s+(.+)$")
VERB=re.compile(r"\b(?:включить|дополнить|заменить|исключить|изложить|внести|вставить|удалить|перенумеровать|аннулировать)\b",re.I)
TARGET=re.compile(r"\b(п(?:ункт[еауом]?|\.)|раздел[еау]?|таблиц[еуые]|рисун(?:ок|ке|ка)|рис\.)\s*("+NUM+r")(?!(?:\.\d|\d))",re.I)
LITERAL=re.compile(r"(?:слова|текст)\s*«([^»]+)»\s*заменить\s*(?:словами|текстом)\s*«([^»]+)»",re.I)
DELETE=re.compile(r"(?:слова|текст)\s*«([^»]+)»\s*(?:исключить|удалить)",re.I)
STOP=re.compile(r"^(?:СОСТАВИЛ\b|НОРМО[- ]?КОНТРОЛЕР\b|НОРМО-\s*$|ИЗМЕНЕНИЕ ВНЕС\b|ПОДПИСЬ\b|УТВЕРДИЛ\b|СОГЛАСОВАЛ\b|ИС\s*«Техэксперт)",re.I)
START=re.compile(r"^СОДЕРЖАНИЕ\s+ИЗМЕНЕНИЯ\b",re.I)
FRONT=re.compile(r"^\s*\d+\.?\s+(?:ВНЕСЕН[АОЫ]?|ПРИНЯТ[АОЫ]?|РАЗРАБОТАН[АОЫ]?|УТВЕРЖДЕН[АОЫ]?|ВВЕДЕН[АОЫ]?)\b",re.I)
def store(root):return Path(root)/"revisions/v11"
def norm(s):return re.sub(r"\s+"," ",s).strip()
def h(v):return adapter.sha(knowledge.dump(v).encode("utf-8"))
def loc(rows):
    return {"source_line_ids":[r["id"] for r in rows],"pages":sorted({r["page"] for r in rows if type(r.get("page")) is int}),"raw_fragments":[{"id":r["id"],"page":r.get("page"),"text":r["text"],"bbox":r.get("bbox")} for r in rows]}
def node_loc(n):
    return {k:n.get(k) for k in ("id","kind","label","scope","pages","source_line_ids","text")}
def nums(s):
    out=[]
    for part in re.split(r"\s*(?:[,;]|\bи\b)\s*",s,flags=re.I):
        p=re.fullmatch(r"(\d+)(?:\s*[-–—]\s*(\d+))?",part.strip())
        if not p:return None
        a=int(p[1]);b=int(p[2] or a)
        if not 1<=a<=b<=500:return None
        out.extend(range(a,b+1))
    return sorted(set(out))
def metadata(doc,raw):
    head=raw[:40];mentions=[];numbers=[];sets=[];dates=[];title=True
    for i,r in enumerate(head):
        if re.search(r"^\s*(?:предисловие|содержание изменения|\d+\.\s+область применения)\b",r["text"],re.I) or i>=15:title=False
        text=r["text"]
        for m in NOTICE.finditer(text):
            v=int(m[1] or m[2]);
            if title:numbers.append(v)
            mentions.append({"kind":"notice_number","value":v,"title_area":title,**loc([r])})
        for m in INTEGRATED.finditer(text):
            n=nums(m[1]);
            if title:
                if re.match(r"\s*(?:от\b|и\s*[№N])",r["text"][m.end():],re.I):n=None
                sets.append(n)
            mentions.append({"kind":"integrated_numbers","value":n,"title_area":title,**loc([r])})
        for m in EFFECTIVE.finditer(text):
            dates.append(m[1]);mentions.append({"kind":"date_literal","value":m[1],**loc([r])})
    # Split title header: the first line ends in "(с", next source line starts "Изменениями N ...".
    if doc["kind"]=="document":
        for a,b in zip(head[:15],head[1:16]):
            if a.get("page")==b.get("page") and re.search(r"\(\s*с\s*$",a["text"],re.I):
                joined=a["text"]+" "+b["text"]
                m=INTEGRATED.search(joined)
                if m:
                    v=nums(m[1]);sets.append(v);mentions.append({"kind":"integrated_numbers","value":v,"title_area":True,**loc([a,b])})
    numbers=sorted(set(numbers));dates=sorted(set(dates))
    integrated=sets[0] if sets and all(s==sets[0] for s in sets) else None
    # Explicit "без изменений" is the only supported statement of revision zero.
    if not sets:
        zero=[r for r in head[:15] if re.search(r"\bбез\s+изменений\b",r["text"],re.I)]
        if zero:integrated=[];mentions.append({"kind":"explicit_no_changes","value":[],**loc(zero)})
    return {"source_sha256":doc["source_sha256"],"designation":doc.get("designation_key"),"kind":doc["kind"],"source_original_name":doc.get("source_original_name"),"source_file":doc.get("source_file"),"source_state":doc["state"],"package_state":doc.get("package_state"),"notice_number":numbers[0] if len(numbers)==1 and doc["kind"]=="amendment" else None,"notice_number_candidates":numbers if doc["kind"]=="amendment" else [],"integrated_number_candidates":integrated if doc["kind"]=="document" else None,"date_literals":dates,"metadata_evidence":mentions,"official_status":"not_verified","active_normative_edition":None}

def parse_operations(raw):
    """Retain every numbered block, including unsupported ones. Never synthesize missing text."""
    start=next((i+1 for i,r in enumerate(raw) if START.search(r["text"].strip())),None)
    explicit=start is not None
    if start is None:
        start=next((i for i,r in enumerate(raw) if VERB.search(r["text"]) and (NUMBERED.match(r["text"]) or TARGET.search(r["text"]))),None)
    if start is None:return [],{"state":"operation_headers_not_detected","explicit_change_section":False,"unparsed_line_ids":[r["id"] for r in raw]}
    blocks=[];pre=[];current=None;ended=False
    for r in raw[start:]:
        text=r["text"].strip()
        if STOP.search(text):ended=True;break
        n=NUMBERED.match(text)
        if n or (VERB.search(text) and TARGET.match(text) and current is None):
            if current:blocks.append(current)
            current={"number":int(n[1]) if n else None,"header":n[2] if n else text,"rows":[r]}
        elif current:current["rows"].append(r)
        elif not text.isdecimal():pre.append(r["id"])
    if current:blocks.append(current)
    # A missing explicit end marker is acceptable only for plain text or one-page extracted material as a candidate.
    operations=[]
    for i,b in enumerate(blocks,1):
        rows=b["rows"];header=b["header"];full=header+"\n"+"\n".join(r["text"] for r in rows[1:])
        m=TARGET.search(header);target=None
        if m:
            w=m[1].lower();k="section" if w.startswith("раздел") else "table" if w.startswith("таблиц") else "figure" if w.startswith("рис") else "clause"
            target={"kind":k,"label":m[2].rstrip("."),"scope":"main"}
        flags=[]
        if target:
            ap=re.search(r"\bприложени[еяию]\s*(?:№|N)?\s*(\d+)\b",header,re.I)
            if ap:target["scope"]="appendix:"+ap[1]
            elif re.search(r"\bприложени[еяию]",header,re.I):
                target["scope"]="unresolved";flags.append("target_scope_unknown")
            if len(list(TARGET.finditer(header)))>1:flags.append("multiple_targets_in_instruction")
        lit=LITERAL.search(full);delete=DELETE.search(full)
        if lit:kind="replace_literal";old,new=lit.groups()
        elif delete:kind="delete_literal";old=delete[1];new=""
        elif re.search(r"\bизложить\b",header,re.I):kind="replace_object";old=new=None
        elif re.search(r"\bисключить\b|\bудалить\b",header,re.I):kind="delete_object";old=new=None
        elif re.search(r"\bдополнить\b|\bвключить\b|\bвставить\b",header,re.I):kind="insert_section" if target and target["kind"]=="section" else "append_object";old=new=None
        else:kind="unsupported";old=new=None
        # Quoted values may flow over raw line boundaries; the exact candidate must still match base bytes literally.
        if lit and full[lit.end():].strip(" \r\n\t.;"):flags.append("unparsed_trailing_text")
        if delete and full[delete.end():].strip(" \r\n\t.;"):flags.append("unparsed_trailing_text")
        if any("\n" in x or "\r" in x for x in (old or "",new or "")):flags.append("literal_multiline_requires_review")
        if not target and kind not in ("replace_literal","delete_literal"):flags.append("target_not_parsed")
        if not explicit:flags.append("change_section_not_explicit")
        if any(re.search(r"ошибка оригинала|примечание изготовителя|следует читать",r["text"],re.I) for r in rows):flags.append("editorial_note_present")
        if any(re.search(r"[\ue000-\uf8ff\ufffd]",r["text"]) or re.fullmatch(r"[\s,;()]+",r["text"]) for r in rows):flags.append("possible_missing_glyph")
        if len({r.get("page") for r in rows})>1:flags.append("multi_page_payload")
        if kind=="unsupported":flags.append("unsupported_instruction")
        # No silent reinsertion of unknown numbered sublists or page furniture.
        payload=[r["text"] for r in rows[1:]]
        operations.append({"operation_id":f"op:{i}","printed_number":b["number"],"kind":kind,"target":target,"instruction":header,"old_literal":old,"new_literal":new,"payload_raw_lines":payload,"notice_evidence":loc(rows),"flags":flags,"normative_release":"blocked","applied":False})
    order=[o["printed_number"] for o in operations]
    if order!=list(range(1,len(order)+1)):
        for o in operations:o["flags"].append("ambiguous_instruction_numbering")
    if pre:
        for o in operations:o["flags"].append("unparsed_prefix")
    return operations,{"state":"candidate_blocks_detected" if operations else "no_operations","explicit_change_section":explicit,"explicit_end_marker":ended,"unparsed_prefix_line_ids":pre}

def load_data(root,doc):
    d=doc["source_sha256"];p=knowledge.safe(root,"packages/"+d);m=adapter.verify(p)
    if knowledge.digest(p/"manifest.json")!=doc["layer_hashes"]["packages"]:raise ValueError("Package manifest changed")
    inspected=knowledge.inspect_source(root,d,doc["layer_hashes"])
    if inspected["state"]!=doc["state"]:raise ValueError("Source state changed since knowledge snapshot")
    if m["source_sha256"]!=d:raise ValueError("Source identity mismatch")
    raw=adapter.read(p/"text.json");sp=knowledge.safe(root,"semantic/v11/"+d)
    if doc.get("layer_hashes",{}).get("semantic/v11"):
        sm=semantic.verify(sp)
        if sm["source_sha256"]!=d or sm["base_package_sha256"]!=doc["layer_hashes"]["packages"]:raise ValueError("Semantic source mismatch")
        if knowledge.digest(sp/"manifest.json")!=doc["layer_hashes"]["semantic/v11"]:raise ValueError("Semantic manifest changed")
        nodes=adapter.read(sp/"structure.json");reqs=adapter.read(sp/"requirements.json");tables=adapter.read(sp/"table_groups.json")
    else:nodes=[];reqs=[];tables=[]
    return {"doc":doc,"raw":raw,"nodes":nodes,"requirements":reqs,"tables":tables,"metadata":metadata(doc,raw)}
def target_candidates(data,target):
    if not target:return [],[]
    label=target["label"];kind=target["kind"];scope=target["scope"]
    if kind=="table":
        return [{"id":x["id"],"kind":"table","label":x["number"],"scope":x["scope"],"fragment_ids":x["fragment_ids"]} for x in data["tables"] if x["number"]==label and x["scope"]==scope],[]
    n=[x for x in data["nodes"] if x["scope"]==scope and x["label"]==label and (x["kind"]==kind or kind=="figure" and x["kind"]=="caption" and x.get("object_kind")=="figure")]
    excluded=[node_loc(x) for x in n if kind=="section" and FRONT.match(x["text"])]
    return [node_loc(x) for x in n if not (kind=="section" and FRONT.match(x["text"]))],excluded
def impact(data,candidates):
    ids={c["id"] for c in candidates};children=collections.defaultdict(list)
    for n in data["nodes"]:
        if n["parent_id"]:children[n["parent_id"]].append(n["id"])
    pending=list(ids);seen=set(ids)
    while pending:
        for child in children[pending.pop()]:
            if child not in seen:seen.add(child);pending.append(child)
    return [{"id":r["id"],"location":r["location"]} for r in data["requirements"] if r["location"]["node_id"] in seen]
def map_operation(op,bases,notice):
    result={**op,"notice_sha256":notice["doc"]["source_sha256"],"notice_number":notice["metadata"]["notice_number"],"base_candidates":[],"literal_matches":[],"affected_requirement_candidates":[],"external_designation_candidates":[]}
    text="\n".join([op["instruction"]]+op["payload_raw_lines"]+[op["new_literal"] or ""])
    result["external_designation_candidates"]=sorted({knowledge.designation(x.group()) for x in adapter.DESIGNATION.finditer(text)})
    for base in bases:
        d=base["doc"]["source_sha256"];candidates,excluded=target_candidates(base,op["target"])
        result["base_candidates"].append({"source_sha256":d,"state":base["doc"]["state"],"targets":candidates,"excluded_frontmatter":excluded})
        result["affected_requirement_candidates"].extend({"source_sha256":d,**r} for r in impact(base,candidates))
        if op["kind"] in ("replace_literal","delete_literal") and op["old_literal"]:
            if op["target"] and len(candidates)!=1:continue
            ids=set(candidates[0].get("source_line_ids",[])) if op["target"] else None
            for r in base["raw"]:
                if ids is not None and r["id"] not in ids:continue
                for m in re.finditer(re.escape(op["old_literal"]),r["text"]):
                    result["literal_matches"].append({"source_sha256":d,"line_id":r["id"],"page":r.get("page"),"bbox":r.get("bbox"),"offset":m.start(),"before":r["text"],"after":r["text"][:m.start()]+op["new_literal"]+r["text"][m.end():]})
    flags=list(op["flags"])
    if len(bases)!=1:flags.append("base_missing" if not bases else "multiple_base_sources")
    elif bases[0]["doc"]["state"]!="indexed_unverified":flags.append("base_not_indexed")
    if notice["doc"].get("monitor_identity_mismatch"):flags.append("monitor_identity_mismatch")
    if notice["doc"].get("package_state")=="quarantined":flags.append("notice_extraction_quarantined")
    if op["target"] and len(bases)==1:
        n=len(result["base_candidates"][0]["targets"])
        if n!=1:flags.append("target_not_found" if n==0 else "target_ambiguous")
    if op["kind"] in ("replace_literal","delete_literal"):
        if not op["target"]:flags.append("literal_scope_unspecified")
        n=len(result["literal_matches"])
        if n!=1:flags.append("literal_not_found" if n==0 else "literal_ambiguous")
        state="literal_project_candidate" if not flags else "held_for_review"
    else:
        state="target_mapped_proposal" if not flags else "held_for_review"
    result.update(flags=sorted(set(flags)),state=state)
    return result

def pair_compare(a,b):
    def keyed(data):
        out=collections.defaultdict(list)
        for n in data["nodes"]:
            if n["kind"] in ("section","clause","article","definition") and n["label"]:out[(n["scope"],n["kind"],n["label"])].append(n)
        return out
    aa=keyed(a);bb=keyed(b);changes=[];ambiguous=0;unchanged=0
    for k in sorted(set(aa)|set(bb)):
        x=aa.get(k,[]);y=bb.get(k,[])
        if len(x)>1 or len(y)>1:ambiguous+=1;continue
        if x and y and norm(x[0]["text"])==norm(y[0]["text"]):unchanged+=1;continue
        changes.append({"scope":k[0],"kind":k[1],"label":k[2],"state":"different_text" if x and y else "only_source_a" if x else "only_source_b","source_a":node_loc(x[0]) if x else None,"source_b":node_loc(y[0]) if y else None})
    return {"source_a_sha256":a["doc"]["source_sha256"],"source_b_sha256":b["doc"]["source_sha256"],"order":"sha_order_not_chronology","unchanged_candidates":unchanged,"ambiguous_keys":ambiguous,"changes":changes,"normative_release":"blocked"}

def make_group(key,items,tmp):
    bases=[x for x in items if x["doc"]["kind"]=="document"];notices=[x for x in items if x["doc"]["kind"]=="amendment"]
    operations=[];parses=[]
    for n in notices:
        ops,meta=parse_operations(n["raw"])
        parses.append({"notice_sha256":n["doc"]["source_sha256"],"notice_number":n["metadata"]["notice_number"],**meta})
        operations.extend(map_operation(op,bases,n) for op in ops)
    counters=collections.Counter(n["metadata"]["notice_number"] for n in notices)
    baseline=bases[0]["metadata"]["integrated_number_candidates"] if len(bases)==1 else None
    known_sequence=baseline is not None and baseline==list(range(1,max(baseline,default=0)+1))
    pending=[n["metadata"]["notice_number"] for n in notices if n["metadata"]["notice_number"] is not None and (baseline is None or n["metadata"]["notice_number"] not in baseline)]
    already=[n["doc"]["source_sha256"] for n in notices if baseline is not None and n["metadata"]["notice_number"] in baseline]
    for o in operations:
        if o["notice_sha256"] in already:
            o["flags"].append("notice_number_already_in_title_candidate");o["state"]="held_for_review"
        if o["notice_number"] is None or counters[o["notice_number"]]>1:
            o["flags"].append("ambiguous_notice_number");o["state"]="held_for_review"
    expected=list(range(max(baseline,default=0)+1,max(pending,default=max(baseline,default=0))+1)) if known_sequence else None
    sequence_ok=bool(known_sequence and pending and sorted(pending)==expected and all(x["metadata"]["notice_number"] is not None for x in notices) and all(v==1 for v in counters.values()))
    flags=[]
    if not notices:flags.append("no_notice_loaded")
    if len(bases)!=1:flags.append("base_missing" if not bases else "multiple_base_sources")
    if notices and not known_sequence:flags.append("baseline_change_sequence_unknown")
    if notices and pending and not sequence_ok:flags.append("notice_sequence_not_confirmed")
    if any(p["state"]!="candidate_blocks_detected" for p in parses):flags.append("notice_operations_incomplete")
    if any(o["state"]!="literal_project_candidate" and o["notice_sha256"] not in already for o in operations):flags.append("unresolved_or_nonliteral_operations")
    if len(bases)==1 and bases[0]["doc"]["state"]!="indexed_unverified":flags.append("base_not_indexed")
    if any(x["doc"].get("monitor_identity_mismatch") for x in items):flags.append("monitor_identity_mismatch")
    todo=[o for o in operations if o["notice_sha256"] not in already]
    lines=collections.Counter(o["literal_matches"][0]["line_id"] for o in todo if len(o["literal_matches"])==1)
    if any(v>1 for v in lines.values()):flags.append("overlapping_line_changes")
    # Capture a missing operations case, even if a notice contains only a number and no instructions.
    if pending and not todo:flags.append("no_pending_operations_parsed")
    drafts=[]
    if not flags and sequence_ok and todo:
        base=bases[0];d=base["doc"]["source_sha256"];raw=base["raw"]
        patches={o["literal_matches"][0]["line_id"]:o for o in todo}
        out=[];overlay=[]
        for r in raw:
            if r["id"] in patches:
                o=patches[r["id"]];match=o["literal_matches"][0]
                if match["source_sha256"]!=d or match["before"]!=r["text"]:raise ValueError("Draft original mismatch")
                out.append(match["after"])
                overlay.append({"line_id":r["id"],"page":r.get("page"),"before":r["text"],"after":match["after"],"notice_sha256":o["notice_sha256"],"notice_number":o["notice_number"],"operation_id":o["operation_id"],"applied_to_draft_only":True})
            else:out.append(r["text"])
        did=h([d,overlay]);folder=tmp/"drafts"/did;folder.mkdir(parents=True,exist_ok=True)
        textpath=folder/"candidate.txt";textpath.write_text("ПРОЕКТ — НЕ НОРМАТИВНАЯ РЕДАКЦИЯ. НЕ ДЛЯ ПРИМЕНЕНИЯ.\n\n"+"\n".join(out)+"\n",encoding="utf-8")
        payload={"schema":"doxy.ntd.revision_draft.v1","id":did,"designation":key,"base_source_sha256":d,"base_integrated_numbers_candidate":baseline,"notice_numbers":sorted(pending),"overlay":overlay,"candidate_text_sha256":knowledge.digest(textpath),"state":"draft_only_unverified","normative_release":"blocked","official_status":"not_verified"}
        adapter.jsonwrite(folder/"overlay.json",payload)
        drafts.append({"id":did,"text_path":textpath.relative_to(tmp).as_posix(),"overlay_path":(folder/"overlay.json").relative_to(tmp).as_posix(),"changed_lines":len(overlay),"state":"draft_only_unverified"})
    indexed=[x for x in bases if x["doc"]["state"]=="indexed_unverified"]
    comparisons=[];total_pairs=len(indexed)*(len(indexed)-1)//2
    for a,b in itertools.islice(itertools.combinations(indexed,2),MAX_PAIRS):comparisons.append(pair_compare(a,b))
    return {"designation":key,"family_key":knowledge.family(key)[0],"sources":[x["metadata"] for x in items],"base_source_sha256":[x["doc"]["source_sha256"] for x in bases],"amendment_source_sha256":[x["doc"]["source_sha256"] for x in notices],"baseline_integrated_numbers_candidate":baseline,"pending_notice_numbers":sorted(pending),"already_mentioned_notice_sources":already,"sequence_candidate_complete":sequence_ok,"state":"draft_only_unverified" if drafts else "held_for_review" if notices else "base_only","flags":sorted(set(flags)),"parse_status":parses,"operations":operations,"drafts":drafts,"comparisons":comparisons,"uncompared_pairs":max(0,total_pairs-len(comparisons)),"active_normative_edition":None,"normative_release":"blocked"}

def observation_inventory(root):
    p=Path(root)/"monitor"
    return {f.relative_to(p).as_posix():knowledge.digest(f) for folder in ("events","observations") for f in sorted((p/folder).glob("*.json")) if f.is_file()}
def input_state(root,check_files=True):
    p,m=knowledge.snapshot(root,check_files=check_files,check_current=True)
    obs=observation_inventory(root)
    return p,m,obs,h([m["inventory_sha256"],obs])
def snapshot(root,check_current=False,check_files=True):
    base=store(root);ptr=adapter.read(base/"current.json");g=ptr["generation"]
    if not re.fullmatch(r"[a-f0-9]{32}",g):raise ValueError("Invalid revision snapshot ID")
    p=knowledge.safe(base,"generations/"+g);mp=p/"manifest.json"
    if knowledge.digest(mp)!=ptr["manifest_sha256"]:raise ValueError("Revision manifest hash mismatch")
    m=adapter.read(mp)
    if m["schema"]!=SCHEMA or m["generation"]!=g or m["normative_release"]!="blocked":raise ValueError("Invalid revision snapshot")
    if check_files:
        for name,digest in m["files"].items():
            if knowledge.digest(knowledge.safe(p,name))!=digest:raise ValueError("Revision snapshot hash mismatch: "+name)
    if check_current and input_state(root)[3]!=m["input_fingerprint"]:raise ValueError("Реестр редакций обновляется; дождитесь отчёта.")
    return p,m

def observations(root,inv):
    results=[];verified={}
    for name,d in inv.items():
        p=knowledge.safe(root,"monitor/"+name)
        if knowledge.digest(p)!=d:raise ValueError("Monitor observation changed")
        v=adapter.read(p)
        for r in v["results"]:
            if r.get("sha256") and r.get("evidence"):
                e=knowledge.safe(root,r["evidence"])
                key=(str(e),r["sha256"])
                if key not in verified:verified[key]="evidence_hash_verified" if e.is_file() and knowledge.digest(e)==r["sha256"] else "evidence_missing_or_changed"
                state=verified[key]
            else:state="no_download_evidence"
            results.append({**r,"observation_id":v.get("id",Path(name).stem),"observation_sha256":d,"evidence_state":state,"official_status":"not_verified","normative_release":"blocked"})
    return results

def render(groups,obs,metrics,errors):
    import html
    H=lambda x:html.escape(str(x),quote=True)
    state={"base_only":"Базовые исходники","held_for_review":"Необходима дополнительная проверка","draft_only_unverified":"Создан ненормативный проект","literal_project_candidate":"Точное текстовое предложение","target_mapped_proposal":"Цель найдена, операция не применена"}
    flags={"base_missing":"Базовый источник отсутствует","multiple_base_sources":"Несколько базовых исходников","baseline_change_sequence_unknown":"Перечень учтённых изменений неизвестен","notice_sequence_not_confirmed":"Неполная или неоднозначная последовательность","notice_operations_incomplete":"Не все инструкции выделены","unresolved_or_nonliteral_operations":"Есть неподтверждённые операции","base_not_indexed":"База не индексирована","overlapping_line_changes":"Пересекающиеся поправки","no_pending_operations_parsed":"Нет выделенных ожидающих операций","no_notice_loaded":"Извещения не загружены","target_ambiguous":"Несколько целей","target_not_found":"Цель не найдена","possible_missing_glyph":"Возможна потеря математических знаков","editorial_note_present":"Присутствует примечание изготовителя","notice_number_already_in_title_candidate":"Номер упомянут в исходной редакции","literal_ambiguous":"Несколько буквальных совпадений","literal_not_found":"Буквальное совпадение не найдено","unsupported_instruction":"Неподдерживаемая инструкция","change_section_not_explicit":"Раздел изменения не выделен явно","unparsed_trailing_text":"Дополнительный текст после операции","ambiguous_notice_number":"Номер извещения неоднозначен","target_not_parsed":"Цель не распознана"}
    def fl(a):return ", ".join(H(flags.get(x,x)) for x in a)
    parts=[]
    for g in groups:
        s=f'<section><h2>{H(g["designation"])}</h2><p>{H(state.get(g["state"],g["state"]))}</p><p>Учтённые номера (кандидат): {H(g["baseline_integrated_numbers_candidate"])}. Ожидающие номера: {H(g["pending_notice_numbers"])}</p><p>{fl(g["flags"])}</p>'
        for v in g["sources"]:
            source_link=""
            if re.fullmatch(r"[a-f0-9]{64}",v["source_sha256"]) and re.fullmatch(r"source\.[a-z0-9]+",v.get("source_file") or ""):
                source_link=f'<p><a href="../../../../packages/{H(v["source_sha256"])}/{H(v["source_file"])}">Открыть исходный файл</a></p>'
            s+=f'<details><summary>{H(v["source_original_name"])} · {H(v["source_sha256"][:12])}</summary>{source_link}<p>Номер извещения: {H(v["notice_number"])}; даты из источника: {H(v["date_literals"])}</p><pre>{H(chr(10).join(x["text"] for a in v["metadata_evidence"] for x in a["raw_fragments"]))}</pre></details>'
        for o in g["operations"]:
            s+=f'<article><h3>Изменение {H(o["notice_number"])} · операция {H(o["printed_number"])}</h3><p>{H(o["instruction"])} — {H(state.get(o["state"],o["state"]))}</p><p>{fl(o["flags"])}</p><details><summary>Исходный текст извещения, страницы {H(o["notice_evidence"]["pages"])}</summary><pre>{H(chr(10).join(x["text"] for x in o["notice_evidence"]["raw_fragments"]))}</pre></details>'
            for b in o["base_candidates"]:
                for t in b["targets"]:
                    s+=f'<details><summary>Кандидат цели {H(t.get("label"))}, стр. {H(t.get("pages",[]))} · {H(b["source_sha256"][:12])}</summary><pre>{H(t.get("text",t.get("fragment_ids",[])))}</pre></details>'
            for x in o["literal_matches"]:s+=f'<details><summary>Предлагаемая буквальная замена, стр. {H(x["page"])}</summary><pre>Было: {H(x["before"])}\nПроект: {H(x["after"])}</pre></details>'
            s+=f'<p>Связанных кандидатов требований: {len(o["affected_requirement_candidates"])}. Внешние обозначения: {H(", ".join(o["external_designation_candidates"]))}</p></article>'
        for d in g["drafts"]:s+=f'<p><a href="{H(d["text_path"])}">Открыть ненормативный текстовый проект</a> · <a href="{H(d["overlay_path"])}">Привязки поправок JSON</a></p>'
        for c in g["comparisons"]:
            s+=f'<details><summary>Сравнение {H(c["source_a_sha256"][:12])} ↔ {H(c["source_b_sha256"][:12])}: {len(c["changes"])} различий, {c["ambiguous_keys"]} неоднозначных ключей</summary>'
            for x in c["changes"]:s+=f'<h4>{H(x["scope"])} {H(x["label"])}</h4><pre>Источник A: {H((x["source_a"] or {}).get("text","—"))}\nИсточник B: {H((x["source_b"] or {}).get("text","—"))}</pre>'
            s+='</details>'
        parts.append(s+'</section>')
    monitoring=f'<section><h2>Наблюдения монитора ({len(obs)})</h2>'+''.join(f'<p>{H(x.get("checked_at"))} · {H(x.get("id"))} · {H(x.get("result"))} · {H(x.get("evidence_state"))} · {H(x.get("url",""))}</p>' for x in obs[-100:])+'</section>'
    return '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Doxy — редакции и изменения</title><style>body{font:16px/1.5 Segoe UI,sans-serif;background:#f3f5f8;color:#182a3a;max-width:1050px;margin:auto;padding:20px}section{background:white;border:1px solid #dfe5ec;border-radius:10px;padding:20px;margin:12px 0}article{border-top:1px solid #dfe5ec;padding:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7fa;padding:10px}aside{background:#fff3ce;padding:12px}</style><h1>Редакции и изменения</h1><aside>Нормативный выпуск заблокирован. Сопоставления, даты и проекты являются кандидатами; официальная применимость не подтверждена.</aside><p>Источников: '+H(metrics["revision_sources"])+' · Извещений: '+H(metrics["revision_notices"])+' · Операций: '+H(metrics["revision_operations"])+'</p>'+''.join(parts)+monitoring+('<section><h2>Ошибки</h2><pre>'+H(json.dumps(errors,ensure_ascii=False,indent=2))+'</pre></section>' if errors else '')+'</html>'

def build(root,force=False):
    root=Path(root);kp,km,obs,fp=input_state(root,check_files=False);base=store(root)
    if not force:
        try:
            p,m=snapshot(root,check_files=False)
            if m["input_fingerprint"]==fp:return m,False
        except (OSError,ValueError,KeyError):pass
    kp,km,obs,fp=input_state(root)
    generations=base/"generations";generations.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".work-",dir=generations));g=uuid.uuid4().hex;dest=generations/g
    try:
        docs=adapter.read(kp/"documents.json");grouped=collections.defaultdict(list);errors=[];unidentified=[]
        observed=observations(root,obs)
        mismatched={r.get("source_id","").removeprefix("src:") for r in observed if r.get("designation_matches_expected") is False or r.get("kind_matches_expected") is False}
        for d in docs:d["monitor_identity_mismatch"]=d["source_sha256"] in mismatched
        for d in docs:
            if d["kind"] not in ("document","amendment"):continue
            if not d.get("designation_key"):
                unidentified.append({"source_sha256":d["source_sha256"],"state":"designation_unresolved"});continue
            try:grouped[d["designation_key"]].append(load_data(root,d))
            except Exception as e:errors.append({"source_sha256":d["source_sha256"],"detail":str(e)})
        groups=[make_group(k,sorted(v,key=lambda x:x["doc"]["source_sha256"]),tmp) for k,v in sorted(grouped.items())]
        families=collections.defaultdict(list)
        for g0 in groups:families[g0["family_key"]].append(g0["designation"])
        ops=[o for x in groups for o in x["operations"]]
        metrics={"revision_groups":len(groups),"revision_sources":sum(len(x["sources"]) for x in groups),"revision_notices":sum(len(x["amendment_source_sha256"]) for x in groups),"revision_groups_held":sum(x["state"]=="held_for_review" for x in groups),"revision_operations":len(ops),"revision_targets_mapped":sum(len(o["base_candidates"])==1 and len(o["base_candidates"][0]["targets"])==1 for o in ops if o["target"]),"revision_literal_candidates":sum(o["state"]=="literal_project_candidate" for o in ops),"revision_held_operations":sum(o["state"]=="held_for_review" for o in ops),"revision_mapped_proposals":sum(o["state"]=="target_mapped_proposal" for o in ops),"revision_drafts":sum(len(x["drafts"]) for x in groups),"revision_comparisons":sum(len(x["comparisons"]) for x in groups),"revision_comparison_changes":sum(len(c["changes"]) for x in groups for c in x["comparisons"]),"revision_monitor_observations":len(observed),"revision_errors":len(errors),"revision_unidentified":len(unidentified)}
        adapter.jsonwrite(tmp/"revision_registry.json",{"groups":groups,"family_candidates":dict(families),"unidentified_sources":unidentified,"errors":errors,"normative_release":"blocked"})
        adapter.jsonwrite(tmp/"monitor_history.json",observed)
        (tmp/"index.html").write_text(render(groups,observed,metrics,errors),encoding="utf-8")
        m={"schema":SCHEMA,"version":"0.7","generation":g,"created_at":adapter.now(),"input_fingerprint":fp,"knowledge_inventory_sha256":km["inventory_sha256"],"knowledge_generation":km["generation"],"observation_files":obs,"metrics":metrics,"normative_release":"blocked","official_status":"not_verified","files":{f.relative_to(tmp).as_posix():knowledge.digest(f) for f in tmp.rglob("*") if f.is_file()}}
        adapter.jsonwrite(tmp/"manifest.json",m)
        if input_state(root)[3]!=fp:raise ValueError("Input changed during revision build")
        os.replace(tmp,dest);adapter.jsonwrite(base/"current.json",{"generation":g,"manifest_sha256":knowledge.digest(dest/"manifest.json")});return m,True
    finally:
        if tmp.exists():shutil.rmtree(tmp)
