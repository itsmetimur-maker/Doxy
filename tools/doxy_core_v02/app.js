"use strict";
const $=id=>document.getElementById(id);
const value=id=>$(id).value;
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
const clear=id=>$(id).replaceChildren();
const put=(id,t)=>{$(id).textContent=t};
const notice=(t,error=false)=>{put("notice",t);$("notice").hidden=!t;$("notice").classList.toggle("error",error)};
const api=async(path,data={})=>{const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-Doxy-Token":document.querySelector("meta[name=doxy-token]").content},body:JSON.stringify(data)});const result=await r.json();if(!r.ok)throw Error(result.error||"Ошибка сервиса");return result};
function bind(id,action){$(id).addEventListener("click",async()=>{const b=$(id);b.disabled=true;notice("");try{await action()}catch(e){notice(e.message,true)}finally{b.disabled=false}})}
const tabNames={consult:"Техническая консультация",check:"Проверка документов",draft:"Составление документов",tasks:"Организация работы",status:"База и настройки"};
document.querySelectorAll("[data-tab]").forEach(b=>b.addEventListener("click",()=>{const tab=b.dataset.tab;Object.keys(tabNames).forEach(t=>$(t).hidden=t!==tab);document.querySelectorAll("[data-tab]").forEach(x=>x.classList.toggle("active",x===b));put("page-title",tabNames[tab]);notice("");(tab==="check"?loadReviews():tab==="draft"?loadDrafts():tab==="tasks"?loadTasks():tab==="status"?status():Promise.resolve()).catch(e=>notice(e.message,true))}));
function line(parent,t,cls){parent.append(node("p",t,cls))}
function evidence(s,b){b.disabled=true;api("evidence",{layer:s.layer,entry_id:s.entry_id,generation:s.generation}).then(e=>{const p=$("evidence-body");p.replaceChildren();line(p,e.designation+" · "+e.edition);line(p,typeof e.locator==="string"?e.locator:JSON.stringify(e.locator),"sub");line(p,"SHA-256: "+e.source_sha256,"sub");p.append(node("pre",e.text));line(p,"Статус нормативного допуска: заблокирован.","caution");$("evidence").showModal()}).catch(e=>notice(e.message,true)).finally(()=>b.disabled=false)}
$("evidence-close").onclick=()=>$("evidence").close();
function sources(id,items){const p=$(id);p.replaceChildren();if(!items.length){line(p,"Нет совпадений.");return}for(const s of items){const c=node("article",undefined,"card source");c.append(node("span",s.layer==="curated"?"Ручной аудит":"Автоматический кандидат","tag"),node("h3",s.ref+" · "+s.designation),node("p",s.label,"sub"),node("p",s.text),node("p",s.locator,"sub"));const b=node("button","Открыть доказательство");b.onclick=()=>evidence(s,b);c.append(b);p.append(c)}}
bind("ask",async()=>{const r=await api("consult",{question:value("question"),query:value("query"),use_ai:$("use-ai").checked});const p=$("consult-answer");p.replaceChildren();p.hidden=false;p.append(node("h2",r.mode==="ai_draft_unverified"?"Проект ИИ-рецензии":"Поиск по НТД"));line(p,r.message);if(r.model_error)line(p,r.model_error,"caution");if(r.model_answer){for(const x of r.model_answer.observations)line(p,x.text+" ["+x.refs.join(", ")+"]");line(p,r.model_answer.limitations,"caution")}line(p,r.warning,"caution");sources("consult-results",r.sources)});
async function base64(f){if(f.size>10485760)throw Error("Файл больше 10 МиБ");return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(",")[1]);r.onerror=()=>reject(Error("Ошибка чтения файла"));r.readAsDataURL(f)})}
let currentReview=null, linkTarget=null, reviewProfiles=[];
const outcomes={keyword_found:"Маркер найден",keyword_missing:"Маркер не найден",observation:"Кандидат в замечание",reference:"Ссылка на НТД",manual:"Ручное наблюдение"};
const reviewStates={pending:"Ожидает рассмотрения",confirmed:"Наблюдение подтверждено",dismissed:"Замечание отклонено",resolved:"Замечание отработано"};
const co=(a)=>a?a.coordinate+(a.start?", символы "+a.start+"–"+a.end:" (ручная координата)"):"Нет точной координаты: признак не найден или относится ко всему документу";
async function loadReviews(){
    if(!reviewProfiles.length){const r=await api("review-profiles");reviewProfiles=r.profiles;const p=$("review-profile");p.replaceChildren();for(const x of r.profiles){const o=node("option",x.title);o.value=x.id;p.append(o)}profileInfo()}
    const p=$("review-list");p.replaceChildren();const r=await api("review-list");
    if(!r.reviews.length)line(p,"Дел пока нет.","sub");
    for(const x of r.reviews){const b=node("button",x.title+" · ред. "+x.revision,"list-button");b.onclick=async()=>{try{renderReview(await api("review-get",{id:x.id}));notice("Дело открыто.")}catch(e){notice(e.message,true)}};p.append(b)}
}
function profileInfo(){const p=reviewProfiles.find(x=>x.id===value("review-profile"));put("profile-info",p?p.checks.join(" · "):"")}
$("review-profile").onchange=profileInfo;
bind("review-refresh",loadReviews);
bind("check-run",async()=>{
    const f=$("check-file").files[0];
    const r=await api("review-create",{title:value("review-title"),profile:value("review-profile"),custom:value("review-custom"),text:value("check-text"),...(f?{filename:f.name,data:await base64(f)}:{})});
    renderReview(r);await loadReviews();notice("Дело сохранено. Результаты требуют рассмотрения специалистом.");
});
function renderReview(r){
    currentReview=r;$("check-result").hidden=false;put("review-case-title",r.title);put("review-case-info",r.profile_title+" · ред. "+r.revision+" · "+r.source.name);
    const p=$("review-summary");p.replaceChildren();for(const [k,v] of Object.entries(reviewStates)){const c=node("div",undefined,"metric");c.append(node("strong",r.findings.filter(f=>f.status===k).length),node("span",v));p.append(c)}
    const w=$("review-warnings");w.replaceChildren();line(w,"SHA-256: "+r.source.sha256,"sub");line(w,"Извлечено символов: "+r.source.extracted_chars);for(const x of r.warnings)line(w,x,"caution");
    const h=$("review-history");h.replaceChildren();if(!r.events.length)line(h,"Нет изменений.","sub");for(const e of [...r.events].reverse())line(h,"Ред. "+e.revision+" · "+e.time+" · "+({review:"Решение",link:"Привязка НТД",manual:"Ручное наблюдение"}[e.action]||e.action)+" · "+e.finding_id);
    renderFindings();
}
function renderFindings(){
    if(!currentReview)return;const p=$("review-findings");p.replaceChildren();const filter=value("review-filter"),q=value("review-find").toLowerCase().trim();
    const rows=currentReview.findings.filter(f=>(filter==="all"||filter===f.status||(filter==="attention"&&f.outcome!=="keyword_found"))&&(!q||JSON.stringify(f).toLowerCase().includes(q)));
    if(!rows.length)line(p,"Нет подходящих пунктов.");
    for(const f of rows){
        const c=node("article",undefined,"review-finding");const head=node("div",undefined,"review-heading");head.append(node("h3",f.id+" · "+f.title),node("span",outcomes[f.outcome],"tag "+(f.outcome==="keyword_found"?"":"auto")));c.append(head);
        line(c,f.detail);line(c,co(f.anchor),"sub");if(f.anchor?.quote)c.append(node("pre",f.anchor.quote,"quote"));if(f.reference)line(c,"Обозначение: "+f.reference.designation+" · редакция и применимость не подтверждены.","sub");
        for(const x of f.links){const link=node("div",undefined,"linked");line(link,x.designation+" · "+x.edition,"sub");line(link,typeof x.locator==="string"?x.locator:JSON.stringify(x.locator),"sub");line(link,x.excerpt);const ev=node("button","Проверить источник");ev.onclick=()=>evidence(x,ev);link.append(ev);c.append(link)}
        const form=node("div",undefined,"review-decision"),select=node("select");for(const [k,v] of Object.entries(reviewStates)){const o=node("option",v);o.value=k;select.append(o)}select.value=f.status;
        const note=node("textarea");note.rows=2;note.maxLength=2000;note.placeholder="Обоснование решения (обязательно, кроме ожидания)";note.value=f.note;
        const save=node("button","Сохранить решение"),link=node("button","Привязать НТД");
        save.onclick=async()=>{save.disabled=true;try{const r=await api("review-update",{id:currentReview.id,revision:currentReview.revision,finding_id:f.id,status:select.value,note:note.value});renderReview(r);await loadReviews();notice("Решение сохранено.")}catch(e){notice(e.message,true)}finally{save.disabled=false}};
        link.onclick=()=>{linkTarget={id:currentReview.id,finding_id:f.id};put("review-link-target",f.id+" · "+f.title);$("review-link-query").value=f.reference?.designation||"";clear("review-link-results");$("review-link-dialog").showModal()};
        form.append(select,note,save,link);c.append(form);p.append(c)
    }
}
$("review-filter").onchange=renderFindings;$("review-find").oninput=renderFindings;
bind("manual-add",async()=>{if(!currentReview)throw Error("Откройте дело");renderReview(await api("review-manual",{id:currentReview.id,revision:currentReview.revision,title:value("manual-title"),coordinate:value("manual-coordinate"),detail:value("manual-detail")}));for(const id of ["manual-title","manual-coordinate","manual-detail"])$(id).value="";await loadReviews();notice("Ручное наблюдение добавлено.")});
$("review-link-close").onclick=()=>$("review-link-dialog").close();
bind("review-link-search",async()=>{const {sources:items}=await api("search",{query:value("review-link-query"),limit:4});const p=$("review-link-results");p.replaceChildren();if(!items.length)line(p,"Нет совпадений; уточните ключевые слова.");for(const x of items){const c=node("article",undefined,"review-finding");c.append(node("h3",x.designation+" · "+x.label),node("p",x.layer+" · "+x.edition,"sub"),node("p",x.text),node("p",x.locator,"sub"));const b=node("button","Привязать как кандидат");b.onclick=async()=>{b.disabled=true;try{if(!currentReview||currentReview.id!==linkTarget.id)throw Error("Дело изменилось");renderReview(await api("review-link",{id:linkTarget.id,revision:currentReview.revision,finding_id:linkTarget.finding_id,layer:x.layer,entry_id:x.entry_id,generation:x.generation}));$("review-link-dialog").close();await loadReviews();notice("Источник сохранён с контрольной суммой.")}catch(e){line(c,e.message,"caution")}finally{b.disabled=false}};c.append(b);p.append(c)}});
for(const f of ["md","docx","json"])bind("review-"+f,async()=>{if(!currentReview)throw Error("Откройте дело");const r=await api("review-export",{id:currentReview.id,format:f});const bytes=Uint8Array.from(atob(r.base64),c=>c.charCodeAt(0));const u=URL.createObjectURL(new Blob([bytes]));const a=node("a");a.href=u;a.download=r.filename;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)});
function diagram(steps){const d=$("diagram");d.replaceChildren();if(!steps.length)return;d.append(node("h3","Последовательность работы"));steps.forEach((s,i)=>{if(i)d.append(node("div","↓","arrow"));d.append(node("div",s,"step"))})}
bind("draft-run",async()=>{const r=await api("draft",{kind:value("draft-kind"),title:value("draft-title"),recipient:value("draft-to"),purpose:value("draft-purpose"),observations:value("draft-facts"),steps:value("draft-steps")});$("draft-output").value=r.draft;diagram(r.steps);notice(r.warning)});
async function loadDrafts(){const p=$("draft-list");p.replaceChildren();const r=await api("draft-list");if(!r.drafts.length)line(p,"Нет сохранённых черновиков.","sub");for(const x of r.drafts){const b=node("button",x.title,"list-button");b.onclick=async()=>{try{const d=await api("get-draft",{id:x.id});$("draft-title").value=d.title;$("draft-output").value=d.text;diagram([]);notice("Открыт ранее сохранённый черновик.")}catch(e){notice(e.message,true)}};p.append(b)}}
bind("draft-save",async()=>{await api("save-draft",{title:value("draft-title"),text:value("draft-output")});await loadDrafts();notice("Черновик сохранён локально.");});
bind("draft-download",async()=>{if(!value("draft-output").trim())throw Error("Черновик пуст");const u=URL.createObjectURL(new Blob([value("draft-output")],{type:"text/markdown;charset=utf-8"}));const a=node("a");a.href=u;a.download="Doxy_draft.md";a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)});
const states={planned:"Запланирована",active:"В работе",done:"Выполнена",archived:"Архив"};const priorities={low:"Низкий",normal:"Обычный",high:"Высокий"};
function editTask(t){for(const k of ["id","title","detail","due","priority","state"])$("task-"+k).value=t[k]||({priority:"normal",state:"planned"}[k]||"");put("task-form-heading",t.id?"Редактирование задачи":"Новая задача")}
async function loadTasks(){const {tasks}=await api("tasks");const p=$("task-list");p.replaceChildren();put("task-summary","Всего: "+tasks.length+" · В работе: "+tasks.filter(t=>t.state==="active").length+" · Выполнено: "+tasks.filter(t=>t.state==="done").length);if(!tasks.length)line(p,"Нет задач.","sub");for(const t of tasks){const c=node("div",undefined,"task-item");c.append(node("h3",t.title),node("p",states[t.state]+" · "+priorities[t.priority]+(t.due?" · до "+t.due:""),"sub"),node("p",t.detail));const b=node("button","Изменить");b.onclick=()=>editTask(t);c.append(b);p.append(c)}}
bind("task-save",async()=>{const d={};for(const k of ["id","title","detail","due","priority","state"])d[k]=value("task-"+k);await api("task-save",d);editTask({});await loadTasks();notice("Задача сохранена.")});
$("task-reset").onclick=()=>editTask({});
function modelInfo(m){$("model").value=m.model||"";put("model-status",m.model?"Подключена: "+m.model+" · "+m.digest:"Модель не подключена. Доступен поиск с доказательствами.");$("use-ai").disabled=!m.model;if(!m.model)$("use-ai").checked=false}
async function status(){try{const r=await api("status");const i=r.integration;put("service-status","База подключена · требуется рецензия");const p=$("metrics");p.replaceChildren();for(const [k,v] of Object.entries({"Проверенных файлов базового набора":i.baseline_files,"Ручных записей":i.curated_records,"Физических исходников":i.physical_sources,"Индексированных":i.indexed_sources,"В карантине":i.quarantined_sources,"Записей автоматического слоя":i.knowledge_entries}))line(p,k+": "+v);line(p,"Нормативный допуск: заблокирован","caution");const d=$("documents");d.replaceChildren();for(const x of i.documents)line(d,(x.designation||"Без обозначения")+" · "+x.kind+" · "+x.state,"sub");modelInfo(r.model);put("consult-info","Доступны "+i.curated_records+" ручных записей и "+i.knowledge_entries+" автоматических кандидатов.")}catch(e){put("service-status","База требует проверки");throw e}}
bind("refresh",status);bind("model-save",async()=>{modelInfo(await api("model",{model:value("model")}));notice("Локальная модель проверена.")});bind("model-disable",async()=>{modelInfo(await api("model",{model:null}));notice("ИИ-модель отключена.")});
$("use-ai").disabled=true;status().catch(e=>notice(e.message,true));
