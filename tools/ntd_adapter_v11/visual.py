"""Immutable visual evidence for extracted candidates, not a normative verification."""
from __future__ import annotations
import collections, html, json, math, os, re, shutil, tempfile
from pathlib import Path
import adapter, audit, semantic

VERSION="1.1"
SCHEMA="doxy.ntd.visual_evidence.v1"
def digest_file(p):return adapter.sha(p.read_bytes())
def valid_box(b):
    return isinstance(b,(list,tuple)) and len(b)==4 and all(type(x) in (float,int) and math.isfinite(x) for x in b) and b[0]<b[2] and b[1]<b[3]
def union(boxes):
    bs=[b for b in boxes if valid_box(b)]
    return [min(b[0] for b in bs),min(b[1] for b in bs),max(b[2] for b in bs),max(b[3] for b in bs)] if bs else None
def candidates(pkg,sem,layer):
    raw=adapter.read(pkg/"text.json");by={r["id"]:r for r in raw}
    rows=[]
    def add(kind,oid,page,bbox,excerpt,ids=(),full_page=False):
        rows.append({"id":f"visual:{len(rows)+1:06d}","kind":kind,"object_id":oid,"page":page,"source_bbox":bbox,"source_line_ids":list(ids),"source_excerpt":excerpt[:4000],"excerpt_truncated":len(excerpt)>4000,"full_page":full_page})
    def lines(ids,kind,oid,excerpt):
        buckets=collections.defaultdict(list)
        for i in ids:
            r=by[i];buckets[r["page"]].append(r)
        if not buckets:add(kind,oid,None,None,excerpt)
        for page,rs in buckets.items():
            add(kind,oid,page,union(r.get("bbox") for r in rs),excerpt,[r["id"] for r in rs])
    tables=adapter.read(pkg/"tables.json")
    for f in adapter.read(sem/"table_fragments.json"):
        t=tables[f["source_table_index"]]
        add("table_fragment",f["id"],t.get("page"),t.get("bbox"),json.dumps(t["rows"],ensure_ascii=False),f["source_line_ids"])
    for f in adapter.read(layer/"formula_regions.json"):
        add("formula",f["id"],f["page"],f.get("bbox")," | ".join(x["text"] for x in f["source_fragments"]),f["source_line_ids"])
    for l in adapter.read(layer/"internal_links.json"):
        if l["state"] not in ("linked_by_number","external_object_candidate"):lines(l["source_line_ids"],"reference",l["id"],l["as_cited"]+" | "+l["source_text"])
    for i,f in enumerate(adapter.read(pkg/"figure_regions.json"),1):
        box=f.get("bbox");small=valid_box(box) and box[3]-box[1]<=15 and box[2]-box[0]<=65
        kind="inline_image_symbol_candidate" if small else "image_region"
        add(kind,f"image_region:{i}",f.get("page"),box,"Мелкое встроенное изображение: возможный символ/оператор." if small else "Область изображения; тип не подтверждён.")
    for i,c in enumerate(adapter.read(pkg/"caption_candidates.json"),1):
        if c["kind"].lower().startswith("рис"):lines([c["source"]["id"]],"figure_caption",f"caption:{i}",c["text"])
    for r in raw:
        if any(0xE000<=ord(ch)<=0xF8FF or ch=="\ufffd" for ch in r["text"]):
            add("ambiguous_glyph",r["id"],r["page"],r.get("bbox"),r["text"],[r["id"]])
    failed_ocr={i.get("page") for i in adapter.read(pkg/"manifest.json")["issues"] if i["code"]=="ocr_unavailable_or_failed"}
    for p in adapter.read(pkg/"pages.json"):
        if p["line_count"]==0 or p["page"] in failed_ocr:
            add("ocr_gap",f"page:{p['page']}",p["page"],None,"Текст страницы отсутствует или OCR не завершён.",full_page=True)
    return rows

def verify(path,base_hash=None,semantic_hash=None,audit_hash=None,check_images=True):
    p=Path(path);m=adapter.read(p/"manifest.json")
    if m["schema"]!=SCHEMA or m["normative_release"]!="blocked":raise ValueError("Invalid visual manifest")
    for k,h in (("base_manifest_sha256",base_hash),("semantic_manifest_sha256",semantic_hash),("audit_manifest_sha256",audit_hash)):
        if h and m[k]!=h:raise ValueError("Visual evidence source changed: "+k)
    for name,h in m["files"].items():
        q=(p/name).resolve()
        if not q.is_relative_to(p.resolve()) or not q.is_file() or ((check_images or not name.startswith("images/")) and digest_file(q)!=h):raise ValueError("Visual evidence hash mismatch: "+name)
    rows=adapter.read(p/"evidence.json")
    if len({r["id"] for r in rows})!=len(rows) or len(rows)!=m["metrics"]["visual_candidates"]:raise ValueError("Visual candidate count mismatch")
    for r in rows:
        if r["state"]=="evidence_prepared":
            if r["image"] not in m["files"] or r["image_sha256"]!=m["files"][r["image"]] or not valid_box(r["render_bbox"]):raise ValueError("Invalid image anchor")
        elif r["state"] not in ("no_visual_locator","render_error"):raise ValueError("Unknown evidence state")
    return m

def gallery(rows):
    H=lambda x:html.escape(str(x),quote=True)
    names={"table_fragment":"Таблица","formula":"Формула или оператор","reference":"Спорная ссылка","image_region":"Область изображения","inline_image_symbol_candidate":"Мелкое встроенное изображение (кандидат символа)","figure_caption":"Подпись рисунка (не сам рисунок)","ambiguous_glyph":"Спорный символ","ocr_gap":"Пробел OCR"}
    parts=[]
    for r in rows:
        img=f'<a href="{H(r["image"])}"><img loading="lazy" src="{H(r["image"])}" alt="Исходный фрагмент"></a>' if r["image"] else '<p>Нет доступной визуальной привязки. Кандидат не подтверждён.</p>'
        parts.append(f'<section><h2>{H(names.get(r["kind"],r["kind"]))} · {H(r["id"])}</h2><p>Объект: {H(r["object_id"])} · Страница: {H(r["page"] or "не определена")}</p>{img}<details><summary>Извлечённый кандидат</summary><pre>{H(r["source_excerpt"])}</pre></details></section>')
    return '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Doxy — визуальные доказательства</title><style>body{font:16px/1.5 Segoe UI,sans-serif;background:#f3f5f8;color:#182a3a;max-width:1000px;margin:auto;padding:20px}section{background:white;border:1px solid #dfe5ec;border-radius:10px;padding:20px;margin:12px 0}h2{font-size:19px}img{max-width:100%;height:auto;border:1px solid #ccc}pre{white-space:pre-wrap;overflow-wrap:anywhere}aside{background:#fff3ce;padding:12px}</style><h1>Визуальные доказательства</h1><aside>Фрагменты оригинала подготовлены автоматически. Это не подтверждённые формулы, таблицы или нормативные выводы.</aside>'+''.join(parts)+'</html>'

def analyze(pkg,root):
    import fitz
    pkg=Path(pkg);root=Path(root);base=adapter.verify(pkg);d=base["source_sha256"]
    audit.analyze(pkg,root)
    sem=root/"semantic/v11"/d;layer=root/"audit/v11"/d
    hashes=[digest_file(p/"manifest.json") for p in (pkg,sem,layer)]
    dest=root/"visual/v11"/d
    if dest.exists():return verify(dest,*hashes)
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".work-",dir=dest.parent))
    doc=None
    try:
        rows=candidates(pkg,sem,layer)
        source=pkg/base["source_file"]
        source_error=None
        if source.suffix.lower() not in (".docx",".txt"):
            try:
                doc=fitz.open(source)
                if source.suffix.lower()!=".pdf":
                    converted=fitz.open("pdf",doc.convert_to_pdf());doc.close();doc=converted
            except Exception as e:source_error=str(e);doc=None
        cache={};rotations={}
        for r in rows:
            r.update(state="no_visual_locator",image=None,image_sha256=None,render_bbox=None)
            if type(r["page"])!=int or (not r["full_page"] and not valid_box(r["source_bbox"])):continue
            if doc is None:
                if source_error:r.update(state="render_error",detail=source_error)
                continue
            try:
                page=doc[r["page"]-1]
                # Extractor coordinates are unrotated. Render the in-memory page in that same frame.
                rotation=rotations.setdefault(r["page"],page.rotation);page.set_rotation(0)
                rect=page.rect if r["full_page"] else fitz.Rect(r["source_bbox"])
                if not r["full_page"]:rect=fitz.Rect(rect.x0-9,rect.y0-9,rect.x1+9,rect.y1+9)&page.rect
                if rect.is_empty or rect.is_infinite:raise ValueError("Invalid crop bounds")
                box=list(rect);key=(r["page"],*box)
                if key not in cache:
                    scale=min(3.,2200/max(rect.width,rect.height),math.sqrt(4500000/(rect.width*rect.height)))
                    if scale<=0:raise ValueError("Invalid scale")
                    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=rect,alpha=False,colorspace=fitz.csRGB)
                    name=f"images/{len(cache)+1:06d}.png";target=tmp/name;target.parent.mkdir(exist_ok=True)
                    pix.save(target)
                    cache[key]=(name,digest_file(target),[pix.width,pix.height],scale)
                name,h,dimensions,scale=cache[key]
                r.update(state="evidence_prepared",image=name,image_sha256=h,render_bbox=box,pixel_size=dimensions,scale=scale,source_page_rotation=rotation,render_frame="unrotated_source_page")
            except Exception as e:r.update(state="render_error",detail=str(e))
        counts=collections.Counter(r["state"] for r in rows)
        metrics={"visual_candidates":len(rows),"visual_evidence_prepared":counts["evidence_prepared"],"visual_images":len(cache),"visual_no_locator":counts["no_visual_locator"],"visual_render_errors":counts["render_error"]}
        for kind,n in collections.Counter(r["kind"] for r in rows).items():metrics["visual_"+kind]=n
        adapter.jsonwrite(tmp/"evidence.json",rows)
        (tmp/"gallery.html").write_text(gallery(rows),encoding="utf-8")
        m={"schema":SCHEMA,"version":VERSION,"source_sha256":d,"base_manifest_sha256":hashes[0],"semantic_manifest_sha256":hashes[1],"audit_manifest_sha256":hashes[2],"created_at":adapter.now(),"state":"visual_evidence_prepared_unverified","metrics":metrics,"normative_release":"blocked","official_status":"not_verified","files":{p.relative_to(tmp).as_posix():digest_file(p) for p in tmp.rglob("*") if p.is_file()}}
        adapter.jsonwrite(tmp/"manifest.json",m);verify(tmp,*hashes);os.replace(tmp,dest);return m
    finally:
        if doc is not None:doc.close()
        if tmp.exists():shutil.rmtree(tmp)
