"""Non-blocking to the worker, independent local result notification."""
import os,sys,tkinter as tk
from tkinter import ttk
from pathlib import Path
p=Path(sys.argv[1]);message=sys.argv[2]
root=tk.Tk();root.title("Doxy — обработка завершена");root.geometry("510x190")
root.attributes("-topmost",True)
f=ttk.Frame(root,padding=18);f.pack(fill="both",expand=True)
ttk.Label(f,text="Doxy: отчёт готов",font=("Segoe UI",15,"bold")).pack(anchor="w")
ttk.Label(f,text=message,wraplength=460).pack(anchor="w",pady=12)
def open_report():
    if os.name=="nt":os.startfile(str(p))
    root.destroy()
ttk.Button(f,text="Открыть отчёт",command=open_report).pack(side="left")
ttk.Button(f,text="Закрыть",command=root.destroy).pack(side="right")
root.mainloop()
