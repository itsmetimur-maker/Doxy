#!/usr/bin/env python3
"""Static integrity checks for Doxy's external-document sidecar. Python 3, stdlib only."""
import argparse, hashlib, json
from pathlib import Path
from collections import Counter

def check(ok, message):
    if not ok:
        raise ValueError(message)

def verify(root, pdf=None):
    root = Path(root).resolve()
    def load(path):
        return json.loads((root / path).read_text(encoding="utf-8-sig"))
    refs = "references/"
    reg = load(refs + "document_registry.json")
    occ = load(refs + "reference_occurrences.json")
    rel = load(refs + "reference_relationships.json")
    audit = load(refs + "reference_audit.json")
    tx = "text/STO_CKTI_10_002_2007_text_scan_v8/"
    index = load(tx + "objects_index.json")
    man = load(tx + "manifest.json")
    qa = load(tx + "qa_summary.json")
    for d, key in [(reg,"document_registry"),(occ,"occurrences"),(rel,"relationships"),(audit,"audit")]:
        check(d["schema"]=="ntd.external_" + ("document_registry" if key=="document_registry" else "reference_"+key) + ".v1", "schema: "+key)
        check(d["source_document_id"] == index["document_id"] and d["source_edition_id"] == index["edition_id"],"source identity")
        check(d["source_pdf_sha256"] == man["edition"]["source_sha256"],"source PDF hash metadata")
    if pdf:
        check(hashlib.sha256(Path(pdf).read_bytes()).hexdigest()==reg["source_pdf_sha256"],"PDF SHA-256 mismatch")
    for ptr in (index["external_references"],man["external_references"]):
        for key, name in [("registry_file","document_registry.json"),("occurrences_file","reference_occurrences.json"),("relationships_file","reference_relationships.json"),("audit_file","reference_audit.json")]:
            check((root/tx/ptr[key]).resolve()==(root/refs/name).resolve(), "bad manifest pointer: "+key)
        check(ptr["metrics"]==audit["metrics"],"pointer metrics")
    def unique(rows):
        out={x["id"]:x for x in rows}
        check(len(out)==len(rows),"duplicate IDs")
        return out
    docs=unique(reg["documents"]); hits=unique(occ["occurrences"]); edges=unique(rel["relationships"]); internal=unique(index["objects"])
    check(set(docs).isdisjoint(internal),"external ID conflicts with internal ID")
    for id_,d in docs.items():
        check(id_=="ext:"+hashlib.sha256(d["identity_key"].encode()).hexdigest()[:20],"identity key mismatch: "+id_)
        check(len(d["occurrence_ids"])==len(set(d["occurrence_ids"])),"duplicate occurrence crosslink")
        check(set(d["bibliography_occurrence_ids"])<=set(d["occurrence_ids"]),"bibliography not subset")
        check(set(d["occurrence_ids"])=={h["id"] for h in hits.values() if h["external_document_id"]==id_},"backlink mismatch "+id_)
    for e in edges.values():
        check(e["source_id"] in set(docs)|set(internal)|{index["document_id"]} and e["target_id"] in docs,"dangling edge "+e["id"])
        for i in e.get("evidence_occurrence_ids",[]):check(i in hits,"missing evidence "+i)
        if "occurrence_id" in e:
            h=hits[e["occurrence_id"]]
            check(h["relationship_id"]==e["id"] and e["source_id"]==h["source_object_id"] and e["target_id"]==h["external_document_id"],"edge/occurrence mismatch")
    lines=(root/tx/"document.md").read_text(encoding="utf-8-sig").splitlines()
    blocks={x["block_id"]:x for x in load(tx+"text_map.json")["text_blocks"]}
    tables={}
    rows=Counter()
    for i,h in hits.items():
        d=docs[h["external_document_id"]]
        check(h["cited_designation_key"] in d["cited_designations"] and i in d["occurrence_ids"],"missing document backlink "+i)
        check(h["relationship_id"] in edges,"missing occurrence edge "+i)
        check(1<=h["pdf"]["page"]<=man["edition"]["page_count"],"page outside PDF")
        a=h["local_anchors"]
        check(("document" in a)==("text_map" in a),"partial text anchor")
        check(("document" in a)!=("table_cell" in a),"ambiguous source anchor")
        for t,loc in a.items():
            if t=="document":
                s=lines[loc["line_1based"]-1]
                check(loc["file"]==tx+"document.md","document path")
            elif t=="text_map":
                b=blocks[loc["block_id"]];s=b["text_markdown"]
                check(b["page"]==h["pdf"]["page"],"block page mismatch")
            elif t=="table_cell":
                check(internal[loc["table_id"]]["file_path"]==loc["file"],"table path")
                if loc["file"] not in tables:tables[loc["file"]]=load(loc["file"])["table"]
                s=tables[loc["file"]]["rows"][loc["row_index"]]["cells"][loc["cell_index"]]["text"]
                rows["table_cell"]+=1
            elif t=="table_note_context":
                check(loc["table_id"]==h["source_object_id"] and loc["table_id"] in internal,"bad table note")
                continue
            else:raise ValueError("unknown locator "+t)
            check(s==loc["context"],"context changed "+i+" "+t)
            check(s[loc["char_start"]:loc["char_end_exclusive"]]==loc["raw"],"offset mismatch "+i+" "+t)
            if t=="document": rows["text"]+=1
        check(all(x in internal for x in h.get("related_internal_object_ids_in_text_block",[])),"unknown internal context object")
    m=audit["metrics"]
    for k,v in {"registry_entities":len(docs),"occurrences":len(hits),"relationship_count":len(edges),"text_occurrences":rows["text"],"table_cell_occurrences":rows["table_cell"],"tables_with_cell_occurrences":len(tables),"inter_external_relationships":len(edges)-len(hits),"orphans":0}.items():
        check(m[k]==v,"metric mismatch "+k)
        check(qa["stage72_external_reference_audit"][k]==v,"QA metric mismatch "+k)
    check(len(index["objects"])==181 and len(index["document_markers"])==354,"unexpected baseline internal structure")
    print("PASS: %d entities, %d occurrences, %d edges; %d text and %d table anchors; no dangling links."%(len(docs),len(hits),len(edges),rows["text"],rows["table_cell"]))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default=".")
    p.add_argument("--pdf",help="Optional input PDF for SHA-256 check")
    a=p.parse_args()
    try:verify(a.root,a.pdf)
    except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
        p.exit(1,"FAIL: "+str(exc)+"\n")
