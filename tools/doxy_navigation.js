"use strict";
const DoxyNavigation = (() => {
 const TX="text/STO_CKTI_10_002_2007_text_scan_v8/";
 const paths={manifest:TX+"manifest.json",index:TX+"objects_index.json",text:TX+"document.md",external:"references/document_registry.json",occurrences:"references/reference_occurrences.json",relationships:"references/reference_relationships.json",formulas:"formulas/formula_registry_changes_1_5.json",symbols:"symbols/symbol_dictionary.json",extension:"symbols/table_scoped_symbol_extension_v7.json"};
 const cp=(s,a,b)=>Array.from(s).slice(a,b).join("");
 const key=(a,b)=>a+"#"+b;
 function mapUnique(list){const m=new Map();for(const x of list){if(!x.id||m.has(x.id))throw Error("Повторный или пустой ID: "+x.id);m.set(x.id,x)}return m}
 function model(d){
  const objects=mapUnique(d.index.objects),externals=mapUnique(d.external.documents),occ=mapUnique(d.occurrences.occurrences),edges=mapUnique(d.relationships.relationships),math=mapUnique([...d.formulas.formulas,...d.formulas.normative_relations]),symbols=mapUnique([...d.symbols.symbols,...d.extension.symbols]);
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
  const items=[];
  for(const p of pages.keys())items.push({type:"page",id:String(p),label:"Страница "+p,search:"страница "+p});
  for(const o of objects.values())items.push({type:o.type,id:o.id,label:o.caption_source_text||({formula:"Формула",relation:"Соотношение"}[o.type]||o.type)+" "+(o.source_clause||o.number||o.id),search:[o.id,o.number,o.source_clause,o.expression_original,o.caption_source_text].join(" ")});
  for(const x of externals.values())items.push({type:"external",id:x.id,label:x.designation,search:[x.id,x.designation,x.title_source,...(x.cited_designations||[]),...(x.aliases||[])].join(" ")});
  for(const x of symbols.values())items.push({type:"symbol",id:x.id,label:x.notation,search:[x.id,x.notation,x.meaning,x.unit].join(" ")});
  function find(q,kind="all"){const s=q.trim().toLocaleLowerCase("ru");return items.filter(x=>(kind==="all"||x.type===kind)&&(!s||(x.label+" "+x.search).toLocaleLowerCase("ru").includes(s)))}
  function locate(x){const a=x.local_anchors;if(a.table_cell)return {type:"object",id:a.table_cell.table_id,focus:x.id};if(a.document)return {type:"page",id:String(x.pdf.page),focus:x.id};throw Error("Нет локатора "+x.id)}
  return {d,objects,externals,occ,edges,math,symbols,lines,pages,lineRefs,tableRefs,byExternal,byObject,markers,entityEdges,items,find,locate};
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
  for(const x of xs){const a=x.local_anchors.document||x.local_anchors.table_cell;pieces.push({start:a.char_start,end:a.char_end_exclusive,x})}
  if(withMarkers){const rx=/\[\[(OBJECT(?:_REF)?):(TABLE|FIGURE|FORMULA|RELATION):([^\]]+)\]\]/g;for(const m of txt.matchAll(rx)){const start=Array.from(txt.slice(0,m.index)).length;pieces.push({start,end:start+Array.from(m[0]).length,id:m[3]})}}
  let at=0;for(const p of pieces.sort((x,y)=>x.start-y.start)){if(p.start<at)continue;parent.append(document.createTextNode(chars.slice(at,p.start).join("")));if(p.id)parent.append(objectLink(p.id));else{const label=chars.slice(p.start,p.end).join(""),b=btn(label,()=>xref(p.x));b.dataset.xref=p.x.id;if(p.x.id===focus)b.style.background="#ffe5a0";parent.append(b)}at=p.end}parent.append(document.createTextNode(chars.slice(at).join("")));
 }
 function showPage(id,focus){const p=+id,ls=M.pages.get(p);if(!ls)throw Error("Страница отсутствует");const fx=M.occ.get(focus),n=fx?.local_anchors.document?.line_1based;append("h2","Страница PDF "+p);$("page").value=id;for(const l of ls){const e=append("div",undefined,"line"+(l.number===n?" focus":""));e.dataset.line=l.number;highlight(e,l.text,M.lineRefs.get(l.number)||[],focus,true)}if(n)detail.querySelector('[data-line="'+n+'"]')?.scrollIntoView({block:"center"})}
 function occurrenceList(xs){if(!xs.length){append("p","Вхождений нет.","meta");return}for(const x of xs){const a=x.local_anchors.table_cell,loc=a?"таблица "+a.table_number+" · строка "+(a.row_index+1)+", ячейка "+(a.cell_index+1):"строка "+x.local_anchors.document?.line_1based;const r=E("div",undefined,"row");r.dataset.occurrence=x.id;r.append(btn(x.pdf.page+" · "+loc,()=>source(x)),E("span",(x.pdf.raw||x.cited_designation_key)+" · "+x.reference_type));detail.append(r)}}
 function showExternal(id,focus){const x=M.externals.get(id);if(!x)throw Error("Внешний документ не найден");append("h2",x.designation);if(x.title_source)append("p",x.title_source);append("p","Содержание: "+x.content_status+" · официальный статус: "+x.validity_status+". Это запись ссылочного реестра, а не текст внешнего документа.","warning");append("p","Обозначения в источнике: "+(x.cited_designations||[]).join("; "));append("p","Явно указанные редакции: "+((x.explicit_editions||[]).join("; ")||"Не установлены"));append("h3","Вхождения и обратные ссылки");occurrenceList(M.byExternal.get(id)||[]);append("h3","Связи с другими документами");for(const e of M.entityEdges.get(id)||[]){const other=e.source_id===id?e.target_id:e.source_id;if(M.externals.has(other))row((e.source_id===id?"→ ":"← ")+e.type,extLink(other));}if(focus)detail.querySelector('[data-occurrence="'+focus+'"]')?.scrollIntoView({block:"center"})}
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
 function showSymbol(id){const x=M.symbols.get(id);if(!x)throw Error("Нет обозначения");append("h2",x.notation);append("p",(x.meaning??"Значение не установлено")+" · "+(x.unit??"Единица не установлена"));append("p",x.id,"meta");append("h3","Точные табличные локаторы");for(const a of x.matches||[]){row("Таблица "+a.table_number+" · "+a.raw_cell_text+" · "+(a.local_semantics?.meaning??"")+" · "+(a.local_semantics?.unit??""),btn("Открыть",()=>go("object",a.table_id)))}if(!x.matches?.length)append("p","Для этой записи нет точных локаторов расширения.","meta")}
 async function navigate(v,record=true){if(record&&current)history.push(current);current=v;$("back").disabled=!history.length;const token=++seq;detail.replaceChildren();try{if(v.type==="page")showPage(v.id,v.focus);else if(v.type==="external")showExternal(v.id,v.focus);else if(v.type==="symbol")showSymbol(v.id);else await showObject(v.id,v.focus,token)}catch(e){if(token===seq){detail.replaceChildren();append("p",e.message,"warning")}}}
 function search(){const xs=M.find($("query").value,$("kind").value);$("count").textContent=xs.length+" результатов";const r=$("results");r.replaceChildren();for(const x of xs){const b=btn(x.label,()=>go(["page","external","symbol"].includes(x.type)?x.type:"object",x.id),"result");b.dataset.id=x.id;b.append(E("small",x.type+" · "+x.id));r.append(b)}}
 async function init(){try{const d=Object.fromEntries(await Promise.all(Object.entries(DoxyNavigation.paths).map(async([k,p])=>[k,await get(p)])));M=DoxyNavigation.model(d);$("status").textContent="Данные загружены · только чтение";for(const p of M.pages.keys()){$("page").append(new Option(p,p))}$("query").oninput=search;$("kind").onchange=search;$("go").onclick=()=>go("page",$("page").value);$("home").onclick=()=>go("page",1);$("back").onclick=()=>{const v=history.pop();if(v)navigate(v,false)};search();go("page",1)}catch(e){$("status").textContent="Ошибка загрузки";detail.replaceChildren(E("p",e.message,"warning"),E("p","Откройте через python tools/serve_doxy.py --root ."))}}
 init();
}
