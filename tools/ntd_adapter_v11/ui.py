"""Submit local inputs to an independent desktop background process."""
import os, uuid, tkinter as tk
from tkinter import filedialog,ttk,messagebox
from pathlib import Path
import adapter, background as bg, vision_review, revisions, monitor_sources
work=bg.workspace()
bg.prepare(work)
bg.launch(work,[str(Path(__file__).with_name("background.py")),"--workspace",str(work)])
root=tk.Tk();root.title("Doxy — обработка НТД v1.1");root.geometry("830x690")
f=ttk.Frame(root,padding=24);f.pack(fill="both",expand=True)
ttk.Label(f,text="Нормативные документы",font=("Segoe UI",18,"bold")).pack(anchor="w")
ttk.Label(f,text=f"Хранилище: {work}\nПосле загрузки окно можно закрыть — фоновая обработка продолжится. Старые пакеты автоматически получат визуальные доказательства и, если настроена модель, ИИ-рецензию.",wraplength=630).pack(anchor="w",pady=8)
status=tk.StringVar(value="Выберите исходные материалы.")
def select():
    paths=filedialog.askopenfilenames(filetypes=[("Нормативные документы","*.pdf *.docx *.txt *.png *.jpg *.jpeg *.tif *.tiff"),("Все файлы","*.*")])
    if not paths:return
    try:
        job=bg.enqueue(work,paths);status.set(f"Добавлено в очередь: {len(paths)}. По окончании появится уведомление.\nЗадание {job[:8]}")
    except Exception as e:messagebox.showerror("Doxy",str(e))
ttk.Button(f,text="Загрузить исходный материал",command=select).pack(anchor="w",pady=3)
ttk.Label(f,textvariable=status,wraplength=630).pack(anchor="w",pady=8)
def open_folder(path):
    if os.name=="nt":os.startfile(str(path))
buttons=ttk.Frame(f);buttons.pack(fill="x")
ttk.Button(buttons,text="Отчёты",command=lambda:open_folder(work/"reports")).pack(side="left",padx=(0,8))
ttk.Button(buttons,text="Хранилище",command=lambda:open_folder(work)).pack(side="left")
ttk.Button(buttons,text="База знаний",command=lambda:bg.launch(work,[str(Path(__file__).with_name("knowledge_ui.py"))])).pack(side="left",padx=8)
def open_revisions():
    try:
        p,m=revisions.snapshot(work,check_current=True)
        if os.name=="nt":os.startfile(str(p/"index.html"))
    except Exception as e:messagebox.showinfo("Doxy","Реестр ещё формируется или требует обновления: "+str(e))
ttk.Button(buttons,text="Редакции и изменения",command=open_revisions).pack(side="left",padx=4)
def request_revisions():
    p=work/"revisions"/"rebuild.request";p.parent.mkdir(parents=True,exist_ok=True);p.touch()
    status.set("Запрошено обновление редакций и изменений.")
ttk.Button(buttons,text="Обновить редакции",command=request_revisions).pack(side="left",padx=4)
ttk.Separator(f).pack(fill="x",pady=15)
ttk.Label(f,text="Мониторинг внешних источников",font=("Segoe UI",12,"bold")).pack(anchor="w")
cfg=bg.settings(work)
days=tk.StringVar(value=str(cfg["monitor_interval_days"]));enabled=tk.BooleanVar(value=cfg["monitor_enabled"])
line=ttk.Frame(f);line.pack(fill="x",pady=8)
ttk.Checkbutton(line,text="Включён",variable=enabled).pack(side="left")
ttk.Label(line,text="Интервал (дней):").pack(side="left",padx=(15,5))
ttk.Spinbox(line,from_=1,to=365,textvariable=days,width=6).pack(side="left")
def save():
    try:
        n=int(days.get())
        if not 1<=n<=365:raise ValueError("Введите целое число от 1 до 365")
        cfg=bg.settings(work);cfg.update(monitor_interval_days=n,monitor_enabled=enabled.get());adapter.jsonwrite(work/"settings.json",cfg);status.set("Настройки сохранены.")
    except Exception as e:messagebox.showerror("Doxy",str(e))
ttk.Button(line,text="Сохранить",command=save).pack(side="left",padx=8)
def check():
    (work/"monitor"/"check_now.request").touch();status.set("Запрошена внеплановая проверка.")
ml=ttk.Frame(f);ml.pack(fill="x")
ttk.Button(ml,text="Проверить сейчас",command=check).pack(side="left")
def register_source():
    win=tk.Toplevel(root);win.title("Добавить прямой источник издателя");win.geometry("660x285")
    pane=ttk.Frame(win,padding=15);pane.pack(fill="both",expand=True)
    ids=tk.StringVar();url=tk.StringVar();designation=tk.StringVar();kind=tk.StringVar(value="document")
    for title,var in (("Идентификатор (латиница)",ids),("HTTPS URL PDF издателя",url),("Ожидаемое обозначение НТД",designation)):
        ttk.Label(pane,text=title).pack(anchor="w");ttk.Entry(pane,textvariable=var,width=75).pack(fill="x",pady=(0,5))
    ttk.Combobox(pane,textvariable=kind,values=["document","amendment"],state="readonly").pack(anchor="w")
    def add():
        try:
            monitor_sources.add(work,ids.get().strip(),url.get().strip(),kind.get(),designation.get().strip())
            status.set("Источник сохранён. Будет проверен по расписанию или по запросу.");win.destroy()
        except Exception as e:messagebox.showerror("Doxy",str(e),parent=win)
    ttk.Button(pane,text="Добавить источник",command=add).pack(anchor="w",pady=8)
ttk.Button(ml,text="Добавить прямой источник PDF",command=register_source).pack(side="left",padx=8)
next_check=tk.StringVar()
ttk.Label(f,textvariable=next_check,wraplength=620).pack(anchor="w",pady=6)
def refresh():
    try:
        st=adapter.read(work/"monitor"/"schedule.json")
        import datetime as dt
        value=dt.datetime.fromisoformat(st["next_due_at"]).astimezone().strftime("%d.%m.%Y %H:%M")
        next_check.set("Следующая плановая проверка: "+value if bg.settings(work)["monitor_enabled"] else "Плановый мониторинг отключён.")
    except Exception:next_check.set("Ожидание запуска фонового процесса…")
    root.after(3000,refresh)
ttk.Separator(f).pack(fill="x",pady=12)
ttk.Label(f,text="Локальная визуальная ИИ-рецензия",font=("Segoe UI",12,"bold")).pack(anchor="w")
try:vc=vision_review.config(work) or {}
except Exception:vc={}
vision_on=tk.BooleanVar(value=bool(vc));model=tk.StringVar(value=vc.get("model",""))
ttk.Label(f,text="Укажите имя уже установленной мультимодальной модели Ollama. Настройка выполняется один раз; все доступные фрагменты будут обрабатываться в фоне. Без модели галерея всё равно создаётся.",wraplength=690).pack(anchor="w",pady=5)
vl=ttk.Frame(f);vl.pack(fill="x",pady=4)
ttk.Checkbutton(vl,text="Включить",variable=vision_on).pack(side="left")
ttk.Entry(vl,textvariable=model,width=28).pack(side="left",padx=8)
def save_vision():
    try:
        import re
        name=model.get().strip()
        if vision_on.get() and (not re.fullmatch(r"[A-Za-z0-9._:/-]{1,120}",name) or "cloud" in name.lower()):
            raise ValueError("Укажите имя локальной модели, не облачной.")
        adapter.jsonwrite(work/"vision_settings.json",{"enabled":vision_on.get(),"model":name,"revision":uuid.uuid4().hex})
        status.set("Параметры ИИ сохранены. Новая ревизия рецензирования поставлена в очередь." if vision_on.get() else "ИИ-рецензия отключена; визуальные доказательства сохраняются.")
    except Exception as e:messagebox.showerror("Doxy",str(e))
ttk.Button(vl,text="Сохранить / повторить",command=save_vision).pack(side="left")
ttk.Label(f,text="Повторное сохранение создаёт новую ревизию. Прежние рецензии не удаляются.",wraplength=690).pack(anchor="w",pady=4)
refresh();root.mainloop()
