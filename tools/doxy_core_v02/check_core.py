"""Read-only production acceptance, no normative authorization."""
import argparse,uuid,tempfile,hashlib,base64
from pathlib import Path
import core,review
def acceptance(ntd,work):
    start=ntd.preflight()
    sources=ntd.search("отклонение от прямолинейности",2)
    core.require({s["layer"] for s in sources}=={"curated","automatic"},"Не найдено совпадение обоих слоёв")
    for s in sources:
        e=ntd.evidence(s["layer"],s["entry_id"],s["generation"])
        core.require(len(e["source_sha256"])==64,"Отпечаток источника отсутствует")
    with tempfile.TemporaryDirectory(prefix="doxy_core02_acceptance_") as tmp:
        store=review.ReviewStore(tmp)
        case=store.create(review.analyze(ntd,{"profile":"dimensions","text":"Протокол №42\nСТО ЦКТИ 10.002-2007\nДопуск: TODO\n31.02.2026"}))
        ref=next(f for f in case["findings"] if f["outcome"]=="reference")
        core.require(ref["reference"]["state"]=="loaded_candidate","СТО не связан с реестром")
        finding=next(f for f in case["findings"] if f["rule"]=="placeholder")
        core.require(finding["anchor"]["coordinate"]=="Строка 3","Координата замечания неверна")
        for layer in ("curated","automatic"):
            src=next(s for s in sources if s["layer"]==layer)
            case=store.link(ntd,{"id":case["id"],"revision":case["revision"],"finding_id":finding["id"],**{k:src[k] for k in ("layer","entry_id","generation")}})
        case=store.update({"id":case["id"],"revision":case["revision"],"finding_id":finding["id"],"status":"confirmed","note":"Тестовый комментарий; не нормативное заключение"})
        core.require(store.get(case["id"])==case and len(case["events"])==3,"История не сохранена")
        for fmt in ("json","md","docx"):
            e=review.export(case,fmt);core.require(hashlib.sha256(base64.b64decode(e["base64"])).hexdigest()==e["sha256"],"Экспорт повреждён")
    end=ntd.preflight()
    core.require(start==end,"Снимок обновился во время проверки: повторите")
    result={"version":core.VERSION,"timestamp":core.now(),"integration":end,"checks":{"full_archive":"PASS" if not end["fixture"] else "FIXTURE_ONLY","knowledge_and_revision_snapshots":"PASS","dual_layer_search":"PASS","source_evidence":"PASS","snapshot_stability":"PASS","review_coordinate":"PASS","reference_registry":"PASS","review_dual_evidence":"PASS","review_history":"PASS","review_exports":"PASS"},"state":"PASS_WITH_REVIEW","normative_release":"blocked","official_status":"not_verified"}
    p=Path(work)/"reports"/("core_acceptance_"+uuid.uuid4().hex+".json")
    core.json_write(p,result)
    p.with_suffix(".md").write_text(
        "# Проверка Doxy Core v0.2 и интеграции НТД\n\n"
        "Результат: PASS_WITH_REVIEW — техническая целостность подтверждена, требуется экспертная рецензия.\n\n"
        f"- Ручных записей: {end['curated_records']}\n- Проверенных базовых файлов: {end['baseline_files']}\n"
        f"- Физических источников: {end['physical_sources']}\n- Индексированных: {end['indexed_sources']}\n"
        f"- Карантин: {end['quarantined_sources']}\n- Автоматических записей: {end['knowledge_entries']}\n"
        f"- Режим: {'испытательный архив' if end['fixture'] else 'полный архив Git'}\n"
        "- Поиск в двух слоях, проверка доказательств, целостность снимков: PASS.\n"
        "- Координаты замечаний, реестр ссылок, привязка НТД, история и экспорт DOCX/JSON/MD: PASS.\n"
        "- Нормативный допуск заблокирован. Официальный статус не подтверждён.\n",
        encoding="utf-8")
    return result,p
def main():
    p=argparse.ArgumentParser();p.add_argument("--ntd",type=Path,required=True);p.add_argument("--repo",type=Path,required=True);p.add_argument("--work",type=Path,required=True);a=p.parse_args()
    core.check_paths(a.ntd,a.repo,a.work);r,path=acceptance(core.NTD(a.ntd,a.repo),a.work)
    print("PASS_WITH_REVIEW: NTD integration, Core search and review workflow");print("NORMATIVE_RELEASE=blocked");print(path)
if __name__=="__main__":main()
