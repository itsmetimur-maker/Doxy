"use strict";
const DoxyNavigation = (() => {
 const TX="text/STO_CKTI_10_002_2007_text_scan_v8/";
 const paths={manifest:TX+"manifest.json",index:TX+"objects_index.json",text:TX+"document.md",external:"references/document_registry.json",normativeStatus:"references/normative_status_registry.json",amendment:"references/amendment_06.json",edition:TX+"edition_changes_1_6.json",occurrences:"references/reference_occurrences.json",relationships:"references/reference_relationships.json",formulas:"formulas/formula_registry_changes_1_5.json",symbols:"symbols/symbol_dictionary.json",extension:"symbols/table_scoped_symbol_extension_v7.json"};
 const cp=(s,a,b)=>Array.from(s).slice(a,b).join("");
 const key=(a,b)=>a+"#"+b;
 function mapUnique(list){const m=new Map();for(const x of list){if(!x.id||m.has(x.id))throw Error("Повторный или пустой ID: "+x.id);m.set(x.id,x)}return m}
 function model(d){
  const objects=mapUnique(d.index.objects),externals=mapUnique(d.external.documents),occ=mapUnique(d.occurrences.occurrences),edges=mapUnique(d.relationships.relationships),math=mapUnique([...d.formulas.formulas,...d.formulas.normative_relations]),symbols=mapUnique([...d.symbols.symbols,...d.extension.symbols]);
  const status=d.normativeStatus;
  if(status?.schema!=="ntd.normative_status_registry.v1"||status.primary?.document_id!==d.external.source_document_id||status.source_pdf_sha256!==d.external.source_pdf_sha256)throw Error("Реестр статусов не соответствует документу");
  const statusById=new Map();
  for(const x of status.documents){if(!externals.has(x.document_id)||statusById.has(x.document_id))throw Error("Неизвестный или повторный ID статуса");statusById.set(x.document_id,x)}
  if(statusById.size!==externals.size)throw Error("Неполный реестр статусов");
  const lines=d.text.replace(/^\uFEFF/,"").split(/\r?\n/),pages=new Map(),lineRefs=new Map(),tableRefs=new Map(),byExternal=new Map(),byObject=new Map(),markers=new Map(),entityEdges=new Map();
  let pg=0;for(let i=0;i<lines.length;i++){const m=lines[i].match(/^<!-- source_pdf_page: (\d+) -->$/);if(m){pg=+m[1];pages.set(pg,[])}else if(pg)pages.get(pg).push({number:i+1,text:lines[i]})}
  const add=(m,k,v)=>{if(!m.has(k))m.set(k,[]);m.get(k).push(v)};
  for(const x of d.index.document_markers){if(!objects.has(x.object_id))throw Error("Неизвестный объект: "+x.object_id);add(markers,x.object_id,x)}
  for(const x of occ.values()){
   if(!externals.has(x.external_document_id)||!edges.has(x.relationship_id))throw Error("Повреждённая внешняя ссылка "+x.id);
   add(byExternal,x.external_document_id,x);add(byObject,x.source_object_id,x);const a=x.local_anchors;
   if(a.document){const v=a.document;if(cp(lines[v.line_1based-1],v.char_start,v.char_end_exclusive)!==v.raw)throw Error("Устарел текстовый локатор "+x.id);add(lineRefs,v.line_1based,x)}
   if(a.table_cell){const v=a.table_cell;if(!objects.has(v.table_id))throw Error("Неизвестная таблица "+v.table_id);add(tableRefs,key(v.table_id,key(v.row_index,v.cell_index)),x)}
  }
  for(const x of edges.values()){for(const k of [x.source_id,x.target_id])if(externals.has(k))add(entityEdges,k,x)}
  // Merge an explicitly versioned amendment into the read-only historical model.
  const am=d.amendment,ed=d.edition,gap=status.primary.edition_gap;
  if(am?.schema!=="ntd.amendment_overlay.v1"||ed?.schema!=="ntd.derived_edition.v1"||am.number!==6||am.base_document_id!==d.external.source_document_id||ed.base_edition_id!==am.base_edition_id||ed.amendment_pdf_sha256!==am.source.sha256||gap.amendment_source_sha256!==am.source.sha256||am.state!=="integrated_derived_edition_pending_final_acceptance"||ed.assembled_changes.join(",")!=="1,2,3,4,5,6")throw Error("Неверная редакция или источник изменения № 6");
  const paragraphs=new Map(),additionsByLine=new Map(),amRefs=new Map(),amSymbols=new Map();
  const insert=(m,x)=>{if(!x.id||m.has(x.id))throw Error("Повторный ID дополнения: "+x.id);m.set(x.id,x)};
  for(const op of am.operations){
   const a=op.anchor;
   if(op.operation!=="append"||!pages.get(a.base_pdf_page)?.some(l=>l.number===a.after_base_line&&l.text.startsWith(a.base_line_prefix)))throw Error("Устарел якорь изменения "+op.id);
   for(const p of op.paragraphs){const x={...p,target:op.target,anchor:a};insert(paragraphs,x);add(additionsByLine,a.after_base_line,x)}
  }
  for(const x of am.external_documents){
   const refs=am.reference_occurrences.filter(r=>r.external_document_id===x.id);
   insert(externals,{...x,content_status:"not_loaded",source_layer:"amendment_6",cited_designations:[...new Set(refs.map(r=>r.as_cited))],explicit_editions:x.source_date?[]:[x.designation],occurrence_ids:refs.map(r=>r.id)});
   statusById.set(x.id,{document_id:x.id,examined_edition:x.designation,status_for_examined_edition:x.status==="active_on_2026-12-29"?"active":"not_verified",edition_match:x.source_date?"identity_requires_review":"exact_identifier",evidence:x.evidence.map(e=>({...e,checked_on:am.checked_on})),note:x.source_date?"В извещении: "+x.source_date+"; примечание базы данных: "+x.candidate_date:null});
   const review=status.stage9_6?.amendment_reviews?.find(r=>r.document_id===x.id);if(review)statusById.set(x.id,{...statusById.get(x.id),...review,note:[statusById.get(x.id).note,review.finding].filter(Boolean).join(" · "),stage9_6_assessment:review.assessment});
  }
  for(const e of am.relationships){if(!paragraphs.has(e.source_id)||!externals.has(e.target_id))throw Error("Разорвана связь "+e.id);insert(edges,e);add(entityEdges,e.target_id,e)}
  for(const r of am.reference_occurrences){
   const p=paragraphs.get(r.paragraph_id),e=edges.get(r.relationship_id);
   if(!p||!externals.has(r.external_document_id)||!e||e.source_id!==p.id||e.target_id!==r.external_document_id||e.occurrence_id!==r.id||cp(p.text,r.char_start,r.char_end_exclusive)!==r.as_cited)throw Error("Устарела ссылка дополнения "+r.id);
   const x={...r,source_layer:"amendment_6",source_object_id:p.id,cited_designation_key:r.as_cited,pdf:{page:r.source_page,raw:r.as_cited},local_anchors:{amendment:{paragraph_id:p.id,char_start:r.char_start,char_end_exclusive:r.char_end_exclusive,raw:r.as_cited}}};
   insert(occ,x);add(byExternal,x.external_document_id,x);add(byObject,p.id,x);add(amRefs,p.id,x);
  }
  for(const r of am.symbols){
   const p=paragraphs.get(r.paragraph_id);
   if(!p||!externals.has(r.external_document_id)||cp(p.text,r.char_start,r.char_end_exclusive)!==r.notation)throw Error("Устарело обозначение дополнения "+r.id);
   const x={...r,source_layer:"amendment_6",meaning:r.meaning_as_stated,unit:null};insert(symbols,x);add(amSymbols,p.id,x);
  }
  if(externals.size!==ed.counts.external_documents||occ.size!==ed.counts.reference_occurrences||edges.size!==ed.counts.reference_relationships||symbols.size!==ed.counts.symbol_records||paragraphs.size!==ed.counts.amendment_paragraphs)throw Error("Неполная производная редакция");
  const items=[];
  for(const p of pages.keys())items.push({type:"page",id:String(p),label:"Страница "+p,search:"страница "+p});
  for(const o of objects.values())items.push({type:o.type,id:o.id,label:o.caption_source_text||({formula:"Формула",relation:"Соотношение"}[o.type]||o.type)+" "+(o.source_clause||o.number||o.id),search:[o.id,o.number,o.source_clause,o.expression_original,o.caption_source_text].join(" ")});
  for(const x of externals.values())items.push({type:"external",id:x.id,label:x.designation,search:[x.id,x.designation,x.title_source,...(x.cited_designations||[]),...(x.aliases||[])].join(" ")});
  for(const x of symbols.values())items.push({type:"symbol",id:x.id,label:x.notation,search:[x.id,x.notation,x.meaning,x.unit].join(" ")});
  for(const p of paragraphs.values())items.push({type:"amendment",id:p.id,label:"Изм. № 6 · "+p.target+" · "+p.text.slice(0,100),search:[p.id,p.target,p.text,"БВАИ 039.2024"].join(" ")});
  function find(q,kind="all"){const s=q.trim().toLocaleLowerCase("ru");return items.filter(x=>(kind==="all"||x.type===kind)&&(!s||(x.label+" "+x.search).toLocaleLowerCase("ru").includes(s)))}
  function locate(x){const a=x.local_anchors;if(a.amendment)return {type:"amendment",id:a.amendment.paragraph_id,focus:x.id};if(a.table_cell)return {type:"object",id:a.table_cell.table_id,focus:x.id};if(a.document)return {type:"page",id:String(x.pdf.page),focus:x.id};throw Error("Нет локатора "+x.id)}
  return {d,objects,externals,status,statusById,occ,edges,math,symbols,lines,pages,lineRefs,tableRefs,byExternal,byObject,markers,entityEdges,paragraphs,additionsByLine,amRefs,amSymbols,items,find,locate};
 }
 return {TX,paths,cp,key,model}
})();
if(typeof module!=="undefined"&&module.exports)module.exports=DoxyNavigation;
if(typeof document!=="undefined"){
 const $=id=>document.getElementById(id), E=(tag,txt,cls)=>{const a=document.createElement(tag);if(txt!==undefined)a.textContent=txt;if(cls)a.className=cls;return a};
 const base=new URL("../",location.href), cache=new Map();let M, history=[],current,seq=0;
 const get=async p=>{if(!/^(?:text|tables|figures|symbols|formulas|references)\/[\w.\-/\u0400-\u04ff]+$/.test(p)||p.split("/").includes(".."))throw Error("Недопустимый путь "+p);if(!cache.has(p)){const r=await fetch(new URL(p,base));if(!r.ok)throw Error("Файл недоступен: "+p+" ("+r.status+")");const t=(await r.text()).replace(/^\uFEFF/,"");cache.set(p,p.endsWith(".json")?JSON.parse(t):t)}return cache.get(p)};
 const detail=$("detail"),append=(tag,txt,cls)=>{const a=E(tag,txt,cls);detail.append(a);return a},btn=(label,action,cls="link")=>{const b=E("button",label,cls);b.onclick=action;return b};
 const go=(type,id,focus)=>navigate({type,id:String(id),focus}),xref=x=>go("external",x.external_document_id,x.id),source=x=>navigate(M.locate(x));
 const objectLink=id=>btn(M.objects.get(id)?.caption_source_text||M.objects.get(id)?.source_clause||id,()=>go("object",id));
 const extLink=id=>btn(M.externals.get(id)?.designation||id,()=>go("external",id));
 const pLink=p=>btn("Стр. "+p,()=>go("page",p));
 function row(label,button,parent=detail){const r=E("div",undefined,"row");r.append(E("span",label),button);parent.append(r)}
 function highlight(parent,txt,xs,focus,withMarkers=false){
  const chars=Array.from(txt), pieces=[];
  for(const x of xs){const a=x.local_anchors.document||x.local_anchors.table_cell||x.local_anchors.amendment;pieces.push({start:a.char_start,end:a.char_end_exclusive,x})}
  if(withMarkers){const rx=/\[\[(OBJECT(?:_REF)?):(TABLE|FIGURE|FORMULA|RELATION):([^\]]+)\]\]/g;for(const m of txt.matchAll(rx)){const start=Array.from(txt.slice(0,m.index)).length;pieces.push({start,end:start+Array.from(m[0]).length,id:m[3]})}}
  let at=0;for(const p of pieces.sort((x,y)=>x.start-y.start)){if(p.start<at)continue;parent.append(document.createTextNode(chars.slice(at,p.start).join("")));if(p.id)parent.append(objectLink(p.id));else{const label=chars.slice(p.start,p.end).join(""),b=btn(label,()=>xref(p.x));b.dataset.xref=p.x.id;if(p.x.id===focus)b.style.background="#ffe5a0";parent.append(b)}at=p.end}parent.append(document.createTextNode(chars.slice(at).join("")));
 }
 function showAmendmentParagraph(p,focus){
  const block=append("section",undefined,"amendment");block.dataset.amendment=p.id;
  block.append(E("p","Изм. № 6 · п. "+p.target+" · извещение БВАИ 039.2024, стр. 1","meta"));
  const text=E("div",undefined,"line");block.append(text);highlight(text,p.text,M.amRefs.get(p.id)||[],focus);
  for(const x of M.amSymbols.get(p.id)||[]){const b=btn(x.notation,()=>go("symbol",x.id));b.dataset.amSymbol=x.id;block.append(b)}
  for(const n of M.d.amendment.transcription_notes.filter(n=>n.paragraph_id===p.id)){if(n.editor_note)block.append(E("p",n.editor_note,"warning"));else if(n.visual_transcription)block.append(E("p","Обозначения сверены визуально: "+n.visual_transcription,"meta"))}
 }
 function showPage(id,focus){const p=+id,ls=M.pages.get(p);if(!ls)throw Error("Страница отсутствует");const fx=M.occ.get(focus),n=fx?.local_anchors.document?.line_1based;append("h2","Страница PDF "+p);$("page").value=id;for(const l of ls){const e=append("div",undefined,"line"+(l.number===n?" focus":""));e.dataset.line=l.number;highlight(e,l.text,M.lineRefs.get(l.number)||[],focus,true);for(const p of M.additionsByLine.get(l.number)||[])showAmendmentParagraph(p,focus)}if(n)detail.querySelector('[data-line="'+n+'"]')?.scrollIntoView({block:"center"});const aid=fx?.local_anchors.amendment?.paragraph_id||(M.paragraphs.has(focus)?focus:null);if(aid)detail.querySelector('[data-amendment="'+aid+'"]')?.scrollIntoView({block:"center"})}
 function occurrenceList(xs){if(!xs.length){append("p","Вхождений нет.","meta");return}for(const x of xs){const a=x.local_anchors.table_cell,am=x.local_anchors.amendment,loc=am?"извещение № 6 · п. "+M.paragraphs.get(am.paragraph_id).target:a?"таблица "+a.table_number+" · строка "+(a.row_index+1)+", ячейка "+(a.cell_index+1):"строка "+x.local_anchors.document?.line_1based;const r=E("div",undefined,"row");r.dataset.occurrence=x.id;r.append(btn((am?"стр. извещения "+x.pdf.page:x.pdf.page)+" · "+loc,()=>source(x)),E("span",(x.pdf.raw||x.cited_designation_key)+" · "+x.reference_type));detail.append(r)}}
 function showExternal(id,focus){const x=M.externals.get(id);if(!x)throw Error("Внешний документ не найден");append("h2",x.designation);if(x.title_source)append("p",x.title_source);append("p","Содержание: "+x.content_status+" · "+(x.source_layer==="amendment_6"?"изменение № 6":"исторический ссылочный реестр")+". Статус редакции см. ниже. Это запись ссылочного реестра, а не текст внешнего документа.","warning");const st=M.statusById.get(id);const labels={active:"Действует",withdrawn_in_rf:"Утратил силу в РФ",replaced:"Заменён",cancelled:"Отменён",not_verified:"Не подтверждён"};const matching={exact_cited_edition:"Совпадает с редакцией в источнике",undated_reference_candidate:"Кандидат для недатированной ссылки",exact_identifier:"Совпадает обозначение",identity_requires_review:"Идентификация требует проверки",not_assessed:"Не проверено"};append("h3","Проверка нормативного статуса");append("p",(st.examined_edition||"Редакция не установлена")+" · "+(labels[st.status_for_examined_edition]||"Не подтверждён")+" · "+(matching[st.edition_match]||st.edition_match));if(st.catalog_status)append("p",st.catalog_status==="listed_by_issuer"?"Включён в перечень держателя":"Указан держателем как предшественник");if(st.successor_candidate)append("p","Сведения о замене: "+st.successor_candidate+" (не автоматическая подмена)");if(st.successor_registry?.introduced_on)append("p","Дата введения проверенной новой редакции: "+st.successor_registry.introduced_on);if(st.review_candidates)append("p","Мест употребления для анализа: "+st.review_candidates.length);if(st.stage9_6_assessment){const reviewLabels={official_evidence:"Официальное свидетельство (проверяйте область)",secondary_evidence:"Вторичный источник",candidate_evidence:"Кандидат / применение изготовителем",source_only:"Только исходная ссылка"};append("p","Этап 9.6: "+(reviewLabels[st.review_state]||st.review_state),"meta")}if(st.note)append("p",st.note);append("p","Применимость к требованиям источника не оценена.","meta");for(const e of st.evidence){const r=append("p",e.finding+" · "+e.checked_on+(e.filename?" · "+e.filename+", стр. "+e.page+", поз. "+e.position:""));try{const u=new URL(e.url);if(u.protocol==="https:"){const a=E("a"," Источник");a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";r.append(a)}}catch(_){}}append("p","Обозначения в источнике: "+(x.cited_designations||[]).join("; "));append("p","Явно указанные редакции: "+((x.explicit_editions||[]).join("; ")||"Не установлены"));append("h3","Вхождения и обратные ссылки");occurrenceList(M.byExternal.get(id)||[]);append("h3","Связи с другими документами");for(const e of M.entityEdges.get(id)||[]){const other=e.source_id===id?e.target_id:e.source_id;if(M.externals.has(other))row((e.source_id===id?"→ ":"← ")+e.type,extLink(other));else if(M.paragraphs.has(other))row(e.type,btn("Изм. № 6 · "+M.paragraphs.get(other).target,()=>go("amendment",other)));}if(focus)detail.querySelector('[data-occurrence="'+focus+'"]')?.scrollIntoView({block:"center"})}
 async function showObject(id,focus,token){const o=M.objects.get(id);if(!o)throw Error("Объект не найден");append("h2",o.caption_source_text||o.id);append("p",o.id+" · "+o.status,"meta");if(o.source_pdf_page)detail.append(pLink(o.source_pdf_page));if(o.status==="excluded_in_source"){append("p","Исключено в источнике; файл объекта отсутствует.","warning");return}
  if(o.type==="table"){const obj=(await get(o.file_path)).table;if(token!==seq)return;append("p",obj.title||"");const wrap=append("div",undefined,"tablewrap"),table=E("table");wrap.append(table);
   for(let r=0;r<obj.rows.length;r++){const tr=E("tr");table.append(tr);for(let c=0;c<obj.rows[r].cells.length;c++){const a=obj.rows[r].cells[c],cell=E(a.kind==="header"?"th":"td"),xs=M.tableRefs.get(DoxyNavigation.key(id,DoxyNavigation.key(r,c)))||[];cell.rowSpan=a.rowspan||1;cell.colSpan=a.colspan||1;cell.dataset.row=r;cell.dataset.cell=c;tr.append(cell);
    for(const x of xs)if(DoxyNavigation.cp(a.text,x.local_anchors.table_cell.char_start,x.local_anchors.table_cell.char_end_exclusive)!==x.local_anchors.table_cell.raw)throw Error("Устарел локатор "+x.id);
    if(xs.length)highlight(cell,a.text,xs,focus);else if(a.source_graphic_asset){const im=E("img");im.src=new URL(a.source_graphic_asset,base);im.alt=a.text||"Графическое обозначение";cell.append(im,E("div",a.text||""))}else if(a.segments?.length){for(const s of a.segments){let child=E("span",s.text);for(const [k,t] of [["sub","sub"],["sup","sup"],["italic","i"],["bold","b"]])if(s.marks?.[k]){const e=E(t);e.append(child);child=e}cell.append(child)}}else cell.textContent=a.text||"";
    if(xs.some(x=>x.id===focus))cell.classList.add("focus");
   }}if(obj.notes)append("p",typeof obj.notes==="string"?obj.notes:JSON.stringify(obj.notes,null,2));if(focus)detail.querySelector("td.focus,th.focus")?.scrollIntoView({block:"center"});
  }else if(o.type==="figure"){const im=append("img");im.src=new URL(o.file_path,base);im.alt=o.caption_source_text;im.onerror=()=>{im.replaceWith(E("p","Рисунок недоступен: "+o.file_path,"warning"))}}
  else {const x=M.math.get(id);if(!x)throw Error("Нет записи в реестре");append("p",x.expression_original,"expr");append("p",x.purpose||x.meaning||"");if(x.expression_latex)append("p",x.expression_latex,"meta");for(const v of x.variables||[])append("p",v.symbol+" — "+(v.meaning||"")+" · "+(v.unit??""));for(const c of x.conditions||[])append("p",typeof c==="string"?c:JSON.stringify(c));}
  append("h3","Связанные объекты");for(const ch of o.nested_objects||[])detail.append(objectLink(ch));if(o.nested_in)detail.append(objectLink(o.nested_in));for(const l of M.markers.get(id)||[])row(l.marker_mode+" · строка "+l.document_line,pLink(l.page));append("h3","Внешние документы");for(const x of M.byObject.get(id)||[])row(x.cited_designation_key,extLink(x.external_document_id));
 }
 function showSymbol(id){const x=M.symbols.get(id);if(!x)throw Error("Нет обозначения");append("h2",x.notation);append("p",(x.meaning??"Значение не установлено")+" · "+(x.unit??"Единица не установлена"));append("p",x.id,"meta");if(x.source_layer==="amendment_6"){append("p","Определение и единица не удостоверены; контекст изменения № 6.");row("Место употребления · "+x.target,btn("Открыть текст",()=>go("amendment",x.paragraph_id)));row("Внешний документ",extLink(x.external_document_id));return}append("h3","Точные табличные локаторы");for(const a of x.matches||[]){row("Таблица "+a.table_number+" · "+a.raw_cell_text+" · "+(a.local_semantics?.meaning??"")+" · "+(a.local_semantics?.unit??""),btn("Открыть",()=>go("object",a.table_id)))}if(!x.matches?.length)append("p","Для этой записи нет точных локаторов расширения.","meta")}
 async function navigate(v,record=true){if(record&&current)history.push(current);current=v;$("back").disabled=!history.length;const token=++seq;detail.replaceChildren();try{if(v.type==="page")showPage(v.id,v.focus);else if(v.type==="amendment"){const p=M.paragraphs.get(v.id);if(!p)throw Error("Абзац дополнения отсутствует");showPage(String(p.anchor.base_pdf_page),v.focus||p.id)}else if(v.type==="external")showExternal(v.id,v.focus);else if(v.type==="symbol")showSymbol(v.id);else await showObject(v.id,v.focus,token)}catch(e){if(token===seq){detail.replaceChildren();append("p",e.message,"warning")}}}
 function search(){const xs=M.find($("query").value,$("kind").value);$("count").textContent=xs.length+" результатов";const r=$("results");r.replaceChildren();for(const x of xs){const b=btn(x.label,()=>go(["page","external","symbol","amendment"].includes(x.type)?x.type:"object",x.id),"result");b.dataset.id=x.id;b.append(E("small",x.type+" · "+x.id));r.append(b)}}
 async function init(){try{const d=Object.fromEntries(await Promise.all(Object.entries(DoxyNavigation.paths).map(async([k,p])=>[k,await get(p)])));M=DoxyNavigation.model(d);const gap=M.status.primary.edition_gap;if(M.status.release_gate?.state==="blocked")$("revision-status").textContent="Производная редакция 1–6 · исторический PDF 1–5 + извещение № 6 · нормативная проверка не завершена";$("status").textContent="Данные загружены · только чтение";for(const p of M.pages.keys()){$("page").append(new Option(p,p))}$("query").oninput=search;$("kind").onchange=search;$("go").onclick=()=>go("page",$("page").value);$("home").onclick=()=>go("page",1);$("amendment").onclick=()=>go("amendment","am6:p:2");$("back").onclick=()=>{const v=history.pop();if(v)navigate(v,false)};search();go("page",1)}catch(e){$("status").textContent="Ошибка загрузки";detail.replaceChildren(E("p",e.message,"warning"),E("p","Откройте через python tools/serve_doxy.py --root ."))}}
 init();
}
