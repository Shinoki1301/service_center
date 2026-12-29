"""Администратор запускает копирование в фоне и видит журнал."""
from queue import Queue
from threading import Thread
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.services import backup


class BackupTab(ttk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,padding=14)
        self.app = app
        self.results = Queue()
        ttk.Label(self, text="База service_center  ·  Хранение последних 7 копий",
                  font=("Segoe UI",12,"bold")).pack(anchor="w")
        bar = ttk.Frame(self)
        bar.pack(fill="x",pady=12)
        self.cloud = ttk.Button(bar,style="Primary.TButton",text="Создать и отправить на Яндекс Диск",
                                command=lambda:self.start(False))
        self.local = ttk.Button(bar,text="Только локально",command=lambda:self.start(True))
        self.cloud.pack(side="left")
        self.local.pack(side="left",padx=8)
        ttk.Button(bar,text="Обновить журнал",command=self.refresh).pack(side="right")
        self.state = ttk.Label(self,text="Журнал операций",wraplength=790)
        self.state.pack(anchor="w",pady=5)
        self.history = ScrolledText(self,relief="flat",background="#f2f6fb",foreground="#19324b",padx=12,pady=10,spacing3=4,height=10,width=80,wrap="word",font=("Consolas",10))
        self.history.pack(fill="both",expand=True)
        self.refresh()
        for path in (backup.ALERT, backup.RESTORE_ALERT):
            if path.exists():
                messagebox.showwarning("Резервные копии",path.read_text(encoding="utf-8"),parent=app)

    def refresh(self):
        content = backup.LOG.read_text(encoding="utf-8") if backup.LOG.exists() else "Копий пока нет."
        self.history.configure(state="normal")
        self.history.delete("1.0","end")
        self.history.insert("end","\n".join(content.splitlines()[-100:]))
        self.history.see("end")
        self.history.configure(state="disabled")

    def start(self,local):
        try:
            with self.app.engine.connect() as conn:
                if not conn.scalar(text("SELECT pg_has_role(session_user,'sc_admin','USAGE')")):
                    raise ValueError
        except (SQLAlchemyError,ValueError):
            messagebox.showerror("Доступ","Проверьте вход администратора и подключение.",parent=self)
            return
        self.cloud.config(state="disabled")
        self.local.config(state="disabled")
        self.state.config(text="Создаётся резервная копия…")
        Thread(target=self.worker,args=(local,)).start()
        self.after(250,self.check)

    def worker(self,local):
        try:
            path = backup.run(local=local)
            self.results.put((True, ("Локально" if local else "Локально и на Диске")+" — "+path.name))
        except (RuntimeError,OSError) as exc:
            self.results.put((False,str(exc)))

    def check(self):
        if self.results.empty():
            self.after(250,self.check)
            return
        ok, message = self.results.get()
        self.state.config(text=message)
        self.cloud.config(state="normal")
        self.local.config(state="normal")
        self.refresh()
        if not ok:
            messagebox.showerror("Резервное копирование",message,parent=self)
