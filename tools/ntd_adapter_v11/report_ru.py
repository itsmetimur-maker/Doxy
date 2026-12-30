"""Readable Russian HTML report; machine-readable JSON remains compatible."""
import html
from datetime import datetime
H=html.escape
STATUS={"revision_indexed_unverified":"Реестр редакций сформирован — нормативный выпуск заблокирован","revision_partial":"Редакции сопоставлены, есть неразрешённые изменения","knowledge_indexed_unverified":"База знаний обновлена — кандидаты, не подтверждённые нормы","knowledge_partial":"База знаний обновлена частично; есть отложенные или карантинные материалы","extracted_unverified":"Данные извлечены — требуют проверки","semantic_candidates_unverified":"Структура построена — требует проверки","audit_structural_pass_unverified":"Структурные проверки пройдены","audit_quarantine":"Требуется разбор структурных ошибок","semantic_quarantine":"Требуется разбор структурных ошибок","quarantined":"Помещено в карантин","error":"Ошибка обработки","unchanged":"Изменений нет","changed":"Источник изменился","first_observation":"Первое наблюдение"}
LABELS={
"pages":"Страниц","lines":"Исходных текстовых фрагментов","table_candidates":"Табличных областей","figure_region_candidates":"Растровых областей (включая символы)","reference_occurrences":"Вхождений обозначений документов","clause_candidates":"Кандидатов пунктов при извлечении","caption_candidates":"Подписей объектов","formula_candidates":"Текстовых кандидатов формул","symbol_candidates":"Кандидатов обозначений","requirement_candidates":"Кандидатов нормативных требований",
"source_lines":"Исходных текстовых фрагментов","logical_lines":"Восстановленных логических строк","table_source_lines":"Текстовых фрагментов в таблицах","page_furniture_lines":"Служебных строк","numbered_clauses":"Нумерованных пунктов","articles":"Статей","sections":"Разделов","appendices":"Приложений","list_items":"Элементов перечислений","definitions":"Блоков определений","notes":"Примечаний","normative_context_candidates":"Структурных контекстов","table_fragments":"Физических табличных областей","table_groups":"Предполагаемых групп таблиц","internal_reference_candidates":"Кандидатов внутренних ссылок","external_reference_candidates":"Вхождений нормативных ссылок, включая самоссылки","unresolved_internal_references":"Неоднозначных ссылок до проверки",
"structural_nodes":"Узлов структуры","requirements_with_source":"Кандидатов требований с источником","definition_candidates":"Кандидатов определений","table_rows_preserved":"Сохранённых исходных строк таблиц","repeated_header_rows":"Повторных строк заголовков","internal_reference_occurrences":"Вхождений внутренних ссылок","references_linked_by_number":"Ссылок, связанных по номеру","references_glyph_review":"Ссылок со специальным знаком, требующим проверки","unresolved_references":"Неразрешённых ссылок","formula_region_candidates":"Областей операторов и формул","special_font_equation_candidates":"Кандидатов уравнений со специальным шрифтом","graph_nodes":"Узлов графа","graph_edges":"Связей графа","external_entity_candidates":"Кандидатов внешних документов"}
LABELS.update({"visual_candidates":"Визуальных кандидатов","visual_evidence_prepared":"Кандидатов с изображением","visual_images":"Уникальных изображений","visual_no_locator":"Без визуальной привязки","visual_render_errors":"Ошибок визуализации","visual_table_fragment":"Табличных фрагментов","visual_formula":"Областей формул","visual_reference":"Спорных ссылок","visual_image_region":"Кандидатов крупных изображений","visual_inline_image_symbol_candidate":"Мелких встроенных изображений (символы-кандидаты)","external_object_reference_candidates":"Ссылок на объекты внешних НТД","visual_figure_caption":"Подписей рисунков","visual_ambiguous_glyph":"Строк со спорными символами","visual_ocr_gap":"Страниц с пробелами OCR","vision_total":"Всего кандидатов","vision_reviewable":"Доступно для ИИ","vision_reviewed":"Получено рецензий","vision_discrepancies":"Расхождений по оценке ИИ","vision_uncertain":"Неоднозначных по оценке ИИ","vision_consistent":"Предварительно согласованных по оценке ИИ","vision_errors":"Ошибок рецензии"})
LABELS.update({"knowledge_sources":"Исходных материалов","knowledge_identities":"Обозначений документов (включая внешние)","knowledge_indexed":"Индексировано без структурного карантина","knowledge_quarantined":"Карантинных источников","knowledge_pending":"Ожидают обработки","knowledge_integrity_errors":"Ошибок целостности","knowledge_nodes":"Узлов общего графа","knowledge_edges":"Связей общего графа","knowledge_entries":"Поисковых записей","knowledge_external_occurrences":"Внешних вхождений","knowledge_self_mentions":"Самоупоминаний","knowledge_exact_candidates":"Совпадений по обозначению с одним источником"})
LABELS.update({"revision_groups":"Групп нормативов","revision_sources":"Физических исходников","revision_notices":"Извещений об изменениях","revision_groups_held":"Групп, требующих проверки","revision_operations":"Кандидатов операций","revision_targets_mapped":"Операций с единственной целью","revision_literal_candidates":"Точных буквальных предложений","revision_held_operations":"Операций, требующих проверки","revision_mapped_proposals":"Сопоставленных, но не применённых операций","revision_drafts":"Ненормативных проектов","revision_comparisons":"Сравнений физических источников","revision_comparison_changes":"Различий в сравнении","revision_monitor_observations":"Наблюдений монитора","revision_errors":"Ошибок","revision_unidentified":"Неопознанных источников"})
ISSUES={"references_need_review":"Некоторые внутренние ссылки требуют дополнительной проверки.","formula_regions_need_review":"Области математических выражений требуют проверки по оригиналу.","table_continuations_require_semantic_verification":"Продолжения таблиц выделены; значения и объединения ячеек ещё не подтверждены.","continuation_header_mismatch":"Заголовки предполагаемого продолжения не совпадают.","ragged_table":"Неодинаковое количество ячеек в строках таблицы.","simple_clause_number_gaps":"Обнаружены пропуски в нумерации пунктов.","duplicate_simple_clause_number":"Обнаружены повторяющиеся номера пунктов.","no_structural_clauses_detected":"Нумерованные пункты или статьи не обнаружены.","incomplete_source_extraction":"Не удалось полноценно извлечь исходный текст.","unresolved_internal_reference_candidates":"Часть внутренних ссылок неоднозначна.","ocr_unavailable_or_failed":"Не удалось распознать часть страниц.","designation_not_recognized":"Обозначение документа не распознано."}
CHECKS={"source_line_partition":"Сохранность и распределение исходных строк","structural_tree":"Целостность иерархии пунктов","candidate_locators":"Связь кандидатов с исходным текстом","table_fragment_partition":"Распределение табличных областей","reference_targets":"Наличие целей ссылок","graph_integrity":"Целостность графа связей","table_rows_preserved":"Сохранность исходных строк таблиц","formula_region_locators":"Привязка областей формул к источнику"}
def tr(s):return H(str(s))
def metrics(title,items):
    if not items:return ""
    return "<h3>"+tr(title)+"</h3><div class='metrics'>"+"".join("<div><span>"+tr(LABELS.get(k,"Дополнительный показатель"))+"</span><strong>"+tr(v)+"</strong></div>" for k,v in items.items())+"</div>"
def render(payload):
    summary=payload["summary"];parts=[]
    for r in payload["results"]:
        state=r.get("audit_state") or r.get("semantic_state") or r.get("state","")
        if r.get("state")=="error":state="error"
        subtitle=r.get("designation") or ""
        part="<section><h2>"+tr(r.get("filename",r.get("id","Источник")))+"</h2><p class='subtitle'>"+tr(subtitle)+"</p><p class='status "+("error" if state in ("error","audit_quarantine","semantic_quarantine","quarantined") else "ok")+"'>"+tr(STATUS.get(state,"Требуется дополнительная проверка"))+"</p>"
        if r.get("detail"):part+="<details><summary>Технические сведения</summary><p>"+tr(r["detail"])+"</p></details>"
        for title,key in [("Первичное извлечение","counts"),("Структура документа","semantic_metrics"),("Проверка сущностей и связей","audit_metrics"),("Визуальные доказательства","visual_metrics"),("Междокументная база знаний","knowledge_metrics"),("Редакции и изменения","revision_metrics")]:part+=metrics(title,r.get(key,{}))
        checks=r.get("audit_checks",{})
        if checks:part+="<h3>Контроль качества</h3><ul class='checks'>"+"".join("<li>"+tr(CHECKS.get(k,"Дополнительная проверка"))+" <b>"+("Пройдено" if v=="PASS" else "Требует проверки")+"</b></li>" for k,v in checks.items())+"</ul>"
        problems=r.get("audit_issues") or r.get("semantic_issues") or r.get("issues") or []
        if problems:
            part+="<h3>Что осталось проверить</h3><ul>"
            for p in problems:
                code=p.get("code","");msg=ISSUES.get(code,"Дополнительное замечание сохранено в машинном отчёте.")
                if "count" in p:msg+=" ("+str(p["count"])+")"
                part+="<li>"+tr(msg)+"</li>"
            part+="</ul>"
        if r.get("audit_metrics"):
            ai=r.get("ai")
            if ai:
                part+="<h3>Локальная ИИ-рецензия</h3><p>"+tr("Проверено случаев: "+str(ai["reviewed"])+"; ошибок: "+str(ai["errors"])+". Выводы носят рекомендательный характер.")+"</p><ul>"
                for a in ai["results"]:
                    msg=a.get("comment_ru","Рецензия не получена; подробности в машинном отчёте.")
                    part+="<li>"+tr(msg)+"</li>"
                part+="</ul>"
            else:part+="<h3>Локальная ИИ-рецензия</h3><p>Не выполнялась: модель не настроена или рецензия не запрошена. Автоматические структурные проверки выполнены отдельно.</p>"
        if r.get("revision_metrics"):
            import re
            link=r.get("revision_gallery","")
            if re.fullmatch(r"\.\./revisions/v11/generations/[a-f0-9]{32}/index\.html",link):
                part+="<p><a href='"+tr(link)+"'>Открыть реестр редакций, операции и проекты</a></p>"
            part+="<p>Проект — не действующая редакция; совпадение номера изменения не подтверждает юридическую силу. Неподдерживаемые операции не применены.</p>"
        if r.get("knowledge_metrics"):
            labels={"unique_exact_designation_candidate":"Один источник с точным обозначением (кандидат)","multiple_source_candidates":"Несколько источников с тем же обозначением","amendment_only":"Загружено только извещение об изменении","target_not_loaded":"Документ не загружен","target_not_indexed":"Источник ещё не индексирован или в карантине","year_unspecified_candidates":"Год не указан, есть варианты","exact_designation_year_unspecified":"Совпадение без указанного года","identity_unresolved":"Обозначение не определено","self_reference_candidate":"Самоупоминание"}
            part+="<h3>Состояния ссылок</h3><ul>"
            for k,v in r.get("knowledge_reference_states",{}).items():part+="<li>"+tr(labels.get(k,k))+": "+tr(v)+"</li>"
            part+="</ul><p>Совпадение обозначения не подтверждает редакцию, юридическую силу или применимость. Откройте «База знаний» в Doxy для поиска и проверки источников.</p>"
            if r.get("knowledge_errors"):
                part+="<details><summary>Ошибки целостности</summary><ul>"+"".join("<li>"+tr(e["source_sha256"])+": "+tr(e["detail"])+"</li>" for e in r["knowledge_errors"])+"</ul></details>"
        if r.get("visual_metrics"):
            import re
            link=r.get("visual_gallery","")
            if re.fullmatch(r"\.\./visual/v11/[0-9a-f]{64}/gallery\.html",link):
                part+="<p><a href='"+tr(link)+"'>Открыть галерею исходных фрагментов</a></p>"
            part+="<h3>Мультимодальная ИИ-рецензия</h3>"
            v=r.get("vision")
            if v:
                labels={"in_progress":"Выполняется в фоне","completed":"Обход доступных фрагментов завершён","waiting_for_model":"Ожидание локальной модели; повтор через 15 минут","paused":"Приостановлено после трёх ошибок связи; проверьте модель и сохраните настройки повторно"}
                part+="<p>"+tr(labels.get(v["state"],"Ожидание"))+". Выводы ИИ являются кандидатами, а не подтверждением.</p>"+metrics("Результаты ИИ",v["metrics"])
                if v.get("detail"):part+="<details><summary>Диагностика модели</summary>"+tr(v["detail"])+"</details>"
                if r.get("vision_results"):
                    part+="<details><summary>Рецензии по фрагментам</summary><ul>"
                    assessments={"consistent_candidate":"Предварительно согласуется","discrepancy":"Возможное расхождение","unreadable":"Неразборчиво","insufficient_context":"Недостаточно контекста"}
                    for a in r["vision_results"]:
                        part+="<li>"+tr(a["case_id"])+", стр. "+tr(a["page"])+": "+tr(assessments.get(a.get("assessment"),"Ошибка"))+" — "+tr(a.get("observation_ru",a.get("detail","")))+(("<br>Кандидат записи (не подтверждён): "+tr(a["candidate_transcription"])) if a.get("candidate_transcription") else "")+"</li>"
                    part+="</ul></details>"
            elif r.get("vision_config_error"):part+="<p>Ошибка настроек ИИ: "+tr(r["vision_config_error"])+"</p>"
            elif r.get("vision_configured"):part+="<p>Фрагменты поставлены в автоматическую очередь рецензирования.</p>"
            else:part+="<p>Модель не настроена. Галерея сформирована без участия ИИ, нормативные данные остаются неподтверждёнными.</p>"
        part+="</section>";parts.append(part)
    try:date=datetime.fromisoformat(payload["completed_at"]).astimezone().strftime("%d.%m.%Y %H:%M:%S")
    except Exception:date=payload["completed_at"]
    kind={"import":"Обработка нормативных документов","semantic":"Семантическая обработка","audit":"Проверка нормативного пакета","monitor":"Мониторинг нормативных источников","ai":"Локальная ИИ-рецензия","visual":"Подготовка визуальных доказательств","vision":"Мультимодальная ИИ-рецензия","knowledge":"Обновление междокументной базы знаний","revisions":"Контроль редакций и изменений"}.get(payload["kind"],"Отчёт обработки")
    return """<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Doxy — отчёт</title>
<style>body{margin:0;background:#f3f5f8;color:#182a3a;font:16px/1.5 'Segoe UI',sans-serif}main{max-width:1100px;margin:auto;padding:28px}header{background:#173650;color:white;padding:24px;border-radius:12px}h1{font-size:27px;margin:0}h2{font-size:23px;margin:0;overflow-wrap:anywhere}h3{font-size:18px;margin:22px 0 10px}.subtitle{color:#607185;margin:3px 0}.summary,.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:14px 0}.summary div,.metrics div{background:#f1f5f8;border-radius:8px;padding:12px;display:flex;flex-direction:column;justify-content:space-between}.summary{color:#182a3a}.metrics strong,.summary strong{font-size:23px;font-variant-numeric:tabular-nums}.metrics span,.summary span{font-size:14px;color:#42596b}section{margin-top:16px;padding:24px;background:white;border-radius:12px;border:1px solid #dfe5ec}.status{padding:9px 13px;border-radius:7px;display:inline-block;background:#e6f4ea;color:#215d37;font-weight:600}.status.error{background:#fff0e2;color:#8b3c05}aside{background:#fff3ce;color:#604109;padding:14px;margin:15px 0;border-radius:7px}.checks{padding-left:0;list-style:none}.checks li{display:flex;justify-content:space-between;gap:12px;border-bottom:1px solid #e6eaef;padding:7px 0}.checks b{color:#286642}details,p{overflow-wrap:anywhere}@media print{body{background:white}main{padding:0}section{break-inside:avoid}}</style></head><body><main>"""+f"<header><h1>{tr(kind)}</h1><p>Сформировано: {tr(date)}</p></header><div class='summary'>"+ "".join(f"<div><span>{tr(label)}</span><strong>{tr(summary[k])}</strong></div>" for k,label in [("total","Всего"),("processed","Обработано"),("quarantined","Карантин"),("errors","Ошибки")])+"</div><aside><b>Нормативный выпуск заблокирован.</b> Пройденные технические проверки не подтверждают официальную действительность или применимость требований.</aside>"+ "".join(parts)+"</main></body></html>"
