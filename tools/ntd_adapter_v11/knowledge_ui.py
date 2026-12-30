"""Offline desktop search and evidence viewer. Does not execute normative rules."""
import json, os, tkinter as tk
from tkinter import ttk,messagebox
from pathlib import Path
import knowledge, background as bg
work=bg.workspace()
root=tk.Tk();root.title("Doxy — база знаний v0.6");root.geometry("1090x730");root.minsize(890,600)
frame=ttk.Frame(root,padding=15);frame.pack(fill="both",expand=True)
ttk.Label(frame,text="База нормативных знаний",font=("Segoe UI",18,"bold")).pack(anchor="w")
ttk.Label(frame,text="Поиск по кандидатам. Официальный статус и применимость не подтверждены.").pack(anchor="w",pady=(0,8))
status=tk.StringVar(value="Ожидание построения индекса")
bar=ttk.Frame(frame);bar.pack(fill="x")
ttk.Label(bar,textvariable=status,wraplength=790).pack(side="left",fill="x",expand=True)
def rebuild():
    p=work/"knowledge"/"rebuild.request";p.parent.mkdir(parents=True,exist_ok=True);p.touch()
    status.set("Запрошено обновление; дождитесь отчёта.")
ttk.Button(bar,text="Перестроить индекс",command=rebuild).pack(side="right")
tabs=ttk.Notebook(frame);tabs.pack(fill="both",expand=True,pady=8)
searchtab=ttk.Frame(tabs,padding=8);reftab=ttk.Frame(tabs,padding=8);tabs.add(searchtab,text="Поиск и доказательства");tabs.add(reftab,text="Внешние ссылки")
srch=ttk.Frame(searchtab);srch.pack(fill="x")
query=tk.StringVar();doc=tk.StringVar(value="Все документы");kind=tk.StringVar(value="Все типы")
ttk.Label(srch,text="Запрос:").pack(side="left");qe=ttk.Entry(srch,textvariable=query,width=30);qe.pack(side="left",fill="x",expand=True,padx=5)
kinds={"Все типы":None,"Требования":"requirement","Пункты":"clause","Определения":"definition","Строки таблиц":"table_row","Формулы":"formula","Внешние ссылки":"external_reference","Внутренние ссылки":"internal_reference"}
ttk.Combobox(srch,textvariable=kind,values=list(kinds),state="readonly",width=20).pack(side="left",padx=4)
filterrow=ttk.Frame(searchtab);filterrow.pack(fill="x",pady=6)
docs=ttk.Combobox(filterrow,textvariable=doc,state="readonly",width=35);docs.pack(side="left",padx=(0,12))
quarantine=tk.BooleanVar();amendments=tk.BooleanVar()
ttk.Checkbutton(filterrow,text="Показать карантин",variable=quarantine).pack(side="left")
ttk.Checkbutton(filterrow,text="Показать извещения",variable=amendments).pack(side="left",padx=8)
def make_tree(parent,cols,labels,widths):
    holder=ttk.Frame(parent);holder.pack(fill="both",expand=True)
    view=ttk.Treeview(holder,columns=cols,show="headings",height=9,selectmode="browse")
    sc=ttk.Scrollbar(holder,orient="vertical",command=view.yview);view.configure(yscrollcommand=sc.set)
    for k,t,w in zip(cols,labels,widths):view.heading(k,text=t);view.column(k,width=w,stretch=(k==cols[-1]))
    view.pack(side="left",fill="both",expand=True);sc.pack(side="right",fill="y");return view
results=make_tree(searchtab,("doc","type","page","text"),("Документ","Тип","Страницы","Фрагмент"),(190,100,75,600))
records={};selected={};current_generation=None
detail=tk.Text(searchtab,height=10,wrap="word",state="disabled",font=("Segoe UI",10));detail.pack(fill="both",expand=True,pady=6)
def show(text):
    detail.configure(state="normal");detail.delete("1.0","end");detail.insert("end",text);detail.configure(state="disabled")
def search():
    global current_generation,selected
    try:
        v=knowledge.search(work,query.get(),None if doc.get()=="Все документы" else doc.get(),kinds[kind.get()],100,quarantine.get(),amendments.get())
        current_generation=v["generation"];selected={};records.clear();results.delete(*results.get_children())
        for i,r in enumerate(v["results"]):
            key=str(i);records[key]=r
            results.insert("","end",iid=key,values=((r["designation"] or "Не определено")+" • "+r["digest"][:8],next((k for k,x in kinds.items() if x==r["kind"]),r["kind"]),", ".join(map(str,r["locator"]["pages"])),r["text"].replace("\n"," ")[:250]))
        show(f"Найдено записей в выборке: {len(records)}. Выберите строку для проверки оригинала. Предел выдачи — 100.")
    except Exception as e:show(str(e))
ttk.Button(srch,text="Найти",command=search).pack(side="left",padx=4)
qe.bind("<Return>",lambda _:search())
def select(_=None):
    global selected
    sel=results.selection()
    if not sel:return
    try:
        selected=knowledge.evidence(work,records[sel[0]]["id"],current_generation)
        r=selected["entry"];d=selected["document"]
        fragments="\n".join(f"[стр. {x['page'] or '—'}] {x['text']}" for x in selected["source_lines"]) or str(r["locator"].get("cell",r["locator"].get("cells","Нет отдельных текстовых строк")))
        refs="\n".join(x["as_cited"]+" — "+ref_labels.get(x["state"],x["state"]) for x in selected["external_references"])
        show(f"{d['designation_candidate']} | {d['source_original_name']}\nСостояние: {d['state']} | SHA-256: {d['source_sha256']}\nКандидат:\n{r['text']}\n\nИсходные фрагменты ({r['locator']['precision']}):\n{fragments}\n\nВнешние ссылки:\n{refs or 'Нет связанных вхождений'}\n\nПроверены хеши, нормативная сила не подтверждена.")
    except Exception as e:selected={};show(str(e))
results.bind("<<TreeviewSelect>>",select)
buttons=ttk.Frame(searchtab);buttons.pack(fill="x")
def open_evidence(which):
    if not selected:return
    try:
        # Revalidate on open; never open untrusted paths from document text.
        v=knowledge.evidence(work,selected["entry"]["id"],selected["generation"])
        if which=="source":path=v["source_path"]
        else:
            options=v["page_images"] if which=="page" else v["visual_crops"]
            if not options:messagebox.showinfo("Doxy","Нет изображения с привязкой.");return
            path=options[0]["path"]
        if os.name=="nt":os.startfile(str(knowledge.safe(work,path)))
    except Exception as e:messagebox.showerror("Doxy",str(e))
ttk.Button(buttons,text="Открыть оригинал",command=lambda:open_evidence("source")).pack(side="left")
ttk.Button(buttons,text="Первая исходная страница",command=lambda:open_evidence("page")).pack(side="left",padx=6)
ttk.Button(buttons,text="Первый визуальный фрагмент",command=lambda:open_evidence("crop")).pack(side="left")
ref_labels={"unique_exact_designation_candidate":"Один точный кандидат","multiple_source_candidates":"Несколько источников","amendment_only":"Загружено только извещение об изменении","target_not_loaded":"Не загружен","target_not_indexed":"Не индексирован","year_unspecified_candidates":"Год не указан, есть варианты","exact_designation_year_unspecified":"Совпадение без года","identity_unresolved":"Обозначение не определено","self_reference_candidate":"Самоупоминание"}
refbar=ttk.Frame(reftab);refbar.pack(fill="x")
refstate=tk.StringVar(value="Все")
ttk.Combobox(refbar,textvariable=refstate,values=["Все"]+list(ref_labels.values()),state="readonly",width=33).pack(side="left")
refview=make_tree(reftab,("target","state","n"),("Ссылка","Состояние","Кандидатов источников"),(280,300,120))
refdetail=tk.Text(reftab,height=12,wrap="word",state="disabled",font=("Segoe UI",10));refdetail.pack(fill="both",expand=True,pady=5)
refrows={};ref_offset=0;ref_generation=None
def ref_show(t):
    refdetail.configure(state="normal");refdetail.delete("1.0","end");refdetail.insert("end",t);refdetail.configure(state="disabled")
def load_references(reset=True):
    global ref_offset,ref_generation
    if reset:ref_offset=0
    try:
        st=next((k for k,v in ref_labels.items() if v==refstate.get()),None)
        v=knowledge.references(work,state=st,limit=100,offset=ref_offset);ref_generation=v["generation"]
        refrows.clear();refview.delete(*refview.get_children())
        for i,r in enumerate(v["results"]):
            refrows[str(i)]=r;refview.insert("","end",iid=str(i),values=(r["as_cited"],ref_labels.get(r["state"],r["state"]),len(r["candidate_source_sha256"])))
        ref_show(f"Записи {ref_offset+1}–{ref_offset+len(refrows)}. Выберите ссылку; точное обозначение не подтверждает редакцию.")
    except Exception as e:ref_show(str(e))
def move(n):
    global ref_offset
    ref_offset=max(0,ref_offset+n);load_references(False)
ttk.Button(refbar,text="Показать",command=load_references).pack(side="left",padx=6)
ttk.Button(refbar,text="Назад",command=lambda:move(-100)).pack(side="left")
ttk.Button(refbar,text="Далее",command=lambda:move(100)).pack(side="left",padx=6)
def ref_select(_):
    sel=refview.selection()
    if not sel:return
    try:
        x=refrows[sel[0]];v=knowledge.evidence(work,x["id"],ref_generation)
        ref_show(f"Источник: {v['document']['designation_candidate']}\nЦитата: {x['as_cited']}\nСтраницы: {x['source']['pages']}\nСостояние: {ref_labels.get(x['state'],x['state'])}\nКандидаты (SHA-256):\n"+"\n".join(x["candidate_source_sha256"])+"\n\nИсходные фрагменты:\n"+("\n".join(r["text"] for r in v["source_lines"]) or str(x["source"].get("cell","Нет доступных строк"))))
    except Exception as e:ref_show(str(e))
refview.bind("<<TreeviewSelect>>",ref_select)
def refresh():
    try:
        p,m=knowledge.snapshot(work,check_files=False)
        current=knowledge.fingerprint(knowledge.inventory(work))==m["inventory_sha256"]
        st=m["metrics"]
        status.set(f"{'Актуальный снимок' if current else 'Ожидание обновления'} • источников: {st['knowledge_sources']} • записей: {st['knowledge_entries']} • карантин: {st['knowledge_quarantined']}")
        dlist=sorted({d["designation_candidate"] for d in knowledge.adapter.read(p/"documents.json") if d["designation_candidate"]})
        docs.configure(values=["Все документы"]+dlist)
        if doc.get() not in ["Все документы"]+dlist:doc.set("Все документы")
    except Exception:status.set("Ожидание построения или восстановления индекса.")
    root.after(5000,refresh)
refresh();root.mainloop()
