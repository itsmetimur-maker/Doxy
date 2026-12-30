"""Read-only local workspace acceptance diagnostics, except for its own report."""
import argparse, html, json, os, re, uuid
from pathlib import Path
import adapter, background as bg, knowledge, revisions, monitor_sources

def inspect(root):
    root=Path(root);checks=[]
    def add(name,state,detail):
        checks.append({"name":name,"state":state,"detail":str(detail)})
    if not root.is_dir():raise ValueError("Workspace not found")
    try:
        cfg=bg.settings(root);add("Настройки монитора","PASS",f"Интервал {cfg['monitor_interval_days']} дней; включён: {cfg['monitor_enabled']}")
        add("Дополнительные источники","PASS",len(monitor_sources.load(root)))
    except Exception as e:add("Настройки","FAIL",e)
    counts={}
    for s in ("pending","running","done","staging","rejected"):
        folder=root/"jobs"/s;counts[s]=len(list(folder.iterdir())) if folder.is_dir() else 0
    add("Очередь","PENDING" if any(counts[x] for x in ("pending","running","staging")) else "PASS",counts)
    if counts["rejected"]:add("Отклонённые задания","REVIEW",counts["rejected"])
    try:
        status=adapter.read(root/"worker_status.json")
        add("Фоновый процесс","INFO",status)
    except Exception:add("Фоновый процесс","INFO","Файл состояния отсутствует")
    inv=knowledge.inventory(root);metrics={"sources":len(inv),"indexed":0,"quarantined":0,"pending":0,"catalogs":0,"integrity_errors":0}
    package_errors=[];quality={"formula_regions_unverified":0,"unresolved_internal_references":0,"glyph_review":0,"external_objects_classified":0,"inline_image_candidates":0}
    for d,iv in inv.items():
        try:
            doc=knowledge.inspect_source(root,d,iv)
            state=doc["state"]
            key={"indexed_unverified":"indexed","quarantined":"quarantined","pending_layers":"pending","catalog_excluded":"catalogs"}[state];metrics[key]+=1
            if state=="indexed_unverified" and not iv["visual/v11"]:metrics["pending"]+=1
            if iv["audit/v11"]:
                am=adapter.read(root/"audit/v11"/d/"manifest.json")["metrics"]
                for key,source in (("formula_regions_unverified","formula_region_candidates"),("unresolved_internal_references","unresolved_references"),("glyph_review","references_glyph_review"),("external_objects_classified","external_object_reference_candidates")):quality[key]+=am.get(source,0)
            if iv["visual/v11"]:quality["inline_image_candidates"]+=adapter.read(root/"visual/v11"/d/"manifest.json")["metrics"].get("visual_inline_image_symbol_candidate",0)
        except Exception as e:
            metrics["integrity_errors"]+=1;package_errors.append({"source_sha256":d,"detail":str(e)})
    add("Целостность исходников и слоёв","FAIL" if package_errors else "PASS",metrics)
    if not inv:add("Исходные материалы","PENDING","Документы ещё не загружены")
    if metrics["pending"]:add("Ожидающие слои","PENDING",metrics["pending"])
    add("Кандидаты, требующие содержательной проверки","REVIEW" if any(quality[k] for k in ("formula_regions_unverified","unresolved_internal_references","glyph_review","inline_image_candidates")) else "INFO",quality)
    if metrics["quarantined"]:add("Неподтверждённые/карантинные материалы","REVIEW",metrics["quarantined"])
    for name,module in (("Индекс знаний",knowledge),("Реестр редакций",revisions)):
        try:
            p,m=module.snapshot(root,check_files=True)
            try:module.snapshot(root,check_current=True);state="PASS"
            except ValueError as e:
                if "обновляется" in str(e):state="PENDING"
                else:raise
            add(name,state,m["metrics"])
        except FileNotFoundError as e:
            pointer=(knowledge.kb(root) if module is knowledge else revisions.store(root))/"current.json"
            add(name,"FAIL" if pointer.exists() else "PENDING",str(e) if pointer.exists() else "Снимок ещё не сформирован")
        except Exception as e:add(name,"FAIL",e)
    try:
        import ocr_support
        info=ocr_support.status(root,bg.settings(root)["ocr_language"])
        missing=info["missing"]
        add("OCR","REVIEW" if missing else "PASS","Нет языковых данных: "+", ".join(missing) if missing else "Языковые файлы найдены (точность OCR не проверена): "+str(info["path"]))
    except Exception as e:add("OCR","REVIEW",f"Языковые файлы не подтверждены: {e}")
    try:
        import vision_review
        v=vision_review.config(root);add("Локальная ИИ-рецензия","INFO","Модель настроена; её фактическая работа не проверялась" if v else "Не настроена; детерминированные проверки доступны")
    except Exception as e:add("Локальная ИИ-рецензия","REVIEW",e)
    overall="FAIL" if any(x["state"]=="FAIL" for x in checks) else "PENDING" if any(x["state"]=="PENDING" for x in checks) else "PASS_WITH_REVIEW" if any(x["state"]=="REVIEW" for x in checks) else "PASS"
    return {"schema":"doxy.ntd.workspace_diagnostics.v1","created_at":adapter.now(),"workspace":str(root.resolve()),"adapter_version":"1.1","state":overall,"checks":checks,"metrics":metrics,"quality_candidates":quality,"package_errors":package_errors,"normative_release":"blocked","official_status":"not_verified","scope":"local_integrity_only"}
def render(v,title="Диагностика локального хранилища Doxy"):
    H=lambda x:html.escape(str(x),quote=True)
    names={"PASS":"Пройдено","FAIL":"Ошибка","PENDING":"Ожидание","REVIEW":"Требуется проверка","INFO":"Информация"}
    rows="".join(f'<tr><td>{H(x["name"])}</td><td class="{H(x["state"])}">{H(names.get(x["state"],x["state"]))}</td><td><pre>{H(x["detail"])}</pre></td></tr>' for x in v["checks"])
    err="<h2>Ошибки исходников</h2><pre>"+H(json.dumps(v.get("package_errors",[]),ensure_ascii=False,indent=2))+"</pre>" if v.get("package_errors") else ""
    return '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+H(title)+'</title><style>body{font:16px/1.5 Segoe UI,sans-serif;background:#f3f5f8;color:#182a3a;max-width:1070px;margin:auto;padding:20px}table{width:100%;border-collapse:collapse;background:white}td,th{border-bottom:1px solid #dfe5ec;padding:12px;text-align:left;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font:14px/1.5 Consolas,monospace}.PASS{color:#17603a}.FAIL{color:#a12727}.PENDING,.REVIEW{color:#926000}aside{background:#fff3ce;padding:12px}</style><h1>'+H(title)+'</h1><p>Состояние: '+H(v["state"])+' · '+H(v["created_at"])+'</p><aside>Проверяется целостность программы и данных, не нормативная сила. Нормативный выпуск заблокирован.</aside><table><tr><th>Проверка</th><th>Результат</th><th>Подробности</th></tr>'+rows+'</table><h2>Показатели</h2><pre>'+H(json.dumps(v.get('metrics',{}),ensure_ascii=False,indent=2))+'</pre>'+err+'</html>'
def save(root,payload,prefix="diagnostics",title="Диагностика локального хранилища Doxy"):
    out=Path(root)/"reports";out.mkdir(parents=True,exist_ok=True)
    p=out/(prefix+"_"+uuid.uuid4().hex+".json");adapter.jsonwrite(p,payload)
    h=p.with_suffix(".html");h.write_text(render(payload,title),encoding="utf-8");return h,p
def main():
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,required=True);a=p.parse_args()
    v=inspect(a.workspace);h,j=save(a.workspace,v)
    print(json.dumps({"state":v["state"],"report_html":str(h),"report_json":str(j),"normative_release":"blocked"},ensure_ascii=False))
    return 1 if v["state"]=="FAIL" else 0
if __name__=="__main__":raise SystemExit(main())
