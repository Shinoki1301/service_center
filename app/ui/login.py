import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import psycopg2
from sqlalchemy.exc import SQLAlchemyError

from app.services import auth
from app.ui import style
from app.ui.workspace import Workspace
from app.ui.reports import ReportsTab
from app.ui.stock_import import ImportTab
from app.ui.backup import BackupTab


class Application(tk.Tk):
    def __init__(self):
        super().__init__()
        style.setup(self)
        self.title("Сервисный центр")
        self.engine = None
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.panel = ttk.Frame(self, padding=0)
        self.panel.pack(fill="both", expand=True)
        self.logout()

    def clear(self):
        self.unbind("<Return>")
        for widget in self.panel.winfo_children():
            widget.destroy()

    def heading(self, user=""):
        bar = ttk.Frame(self.panel, style="Header.TFrame", padding=(20, 12))
        bar.pack(fill="x")
        ttk.Label(bar, text="Сервисный центр", style="Header.TLabel").pack(side="left")
        if user:
            ttk.Label(bar, text=user, style="User.TLabel").pack(side="right")

    def logout(self):
        if self.engine is not None:
            self.engine.dispose()
        self.engine = None
        self.user = None
        self.clear()
        self.heading()
        form = ttk.Frame(self.panel, padding=(42, 22))
        form.pack(fill="both", expand=True)
        ttk.Label(form, text="Вход для сотрудников", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 15))
        ttk.Label(form, text="Логин сотрудника").pack(anchor="w")
        self.login = ttk.Entry(form)
        self.login.pack(fill="x", pady=(5, 14))
        ttk.Label(form, text="Пароль").pack(anchor="w")
        self.password = ttk.Entry(form, show="*")
        self.password.pack(fill="x", pady=(5, 18))
        ttk.Button(form, text="Войти", style="Primary.TButton", command=self.enter).pack(fill="x")
        self.bind("<Return>", lambda event: self.enter())
        self.update_idletasks()
        height = max(340, self.panel.winfo_reqheight() + 10)
        self.minsize(480, height)
        x = max(0, (self.winfo_screenwidth() - 500) // 2)
        y = max(0, (self.winfo_screenheight() - height - 50) // 2)
        self.geometry(f"500x{height}+{x}+{y}")
        self.login.focus_set()

    def enter(self):
        try:
            self.engine, self.user = auth.sign_in(self.login.get().strip(), self.password.get())
        except (ValueError, SQLAlchemyError, psycopg2.Error):
            self.password.delete(0, "end")
            messagebox.showerror("Вход", "Проверьте логин, пароль, блокировку и доступность PostgreSQL.")
        else:
            self.home()

    def home(self):
        self.clear()
        width = min(1340, self.winfo_screenwidth() - 48)
        height = min(800, self.winfo_screenheight() - 95)
        self.minsize(min(960, width), min(575, height))
        self.geometry(f"{width}x{height}+{(self.winfo_screenwidth()-width)//2}+20")
        self.heading(f"{auth.ROLES[self.user.rolname]}    /    {self.engine.url.username}")
        notebook = ttk.Notebook(self.panel)
        notebook.pack(fill="both", expand=True, padx=14, pady=(14, 0))
        workspace = Workspace(notebook, self)
        notebook.add(workspace, text="  Рабочее место  ")
        if self.user.rolname == "sc_storekeeper":
            notebook.add(ImportTab(notebook, self, workspace), text="  Импорт поставки  ")
        notebook.add(ReportsTab(notebook,self),text="  Отчёты  ")
        if self.user.rolname == "sc_admin":
            access = ttk.Frame(notebook,padding=15)
            notebook.add(access,text="  Сотрудники  ")
            notebook.add(BackupTab(notebook, self), text="  Резервные копии  ")
            notebook.select(access)

            ttk.Label(access, text="Доступ сотрудников").pack(anchor="w")
            try:
                self.staff_list(access)
            except (SQLAlchemyError, UnicodeError):
                messagebox.showerror("Ошибка", "Не удалось получить список сотрудников.")
        bar = ttk.Frame(self.panel, padding=(18, 8))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="Сменить пароль", command=self.change).pack(side="left")
        ttk.Button(bar, text="Выйти", command=self.logout).pack(side="right")

    def staff_list(self, panel):
        frame = ttk.Frame(panel)
        frame.pack(fill="both", expand=True, pady=8)
        tree = ttk.Treeview(frame, columns=("login", "state"), show="headings", selectmode="browse", height=10)
        tree.heading("login", text="Логин")
        tree.heading("state", text="Доступ")
        scroll = ttk.Scrollbar(frame, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        accounts = dict(auth.accounts(self.engine))
        tree.tag_configure("blocked", foreground="#a72b35", background="#fff2f2")
        tree.tag_configure("odd", background="#f5f8fc")
        for i, (login, active) in enumerate(accounts.items()):
            state = "Вход разрешён" if active else "Заблокирован"
            tree.insert("", "end", iid=login, values=(login, state),
                        tags=("blocked",) if not active else ("odd",) if i % 2 else ())

        def select_user(event):
            if tree.selection():
                login = tree.selection()[0]
                action = "Заблокировать" if accounts[login] else "Разблокировать"
                button.configure(text=f"{action} {login}", state="normal",
                                 command=lambda: self.toggle(login, accounts[login]))
            else:
                button.configure(state="disabled")

        button = ttk.Button(panel, text="Выберите сотрудника", state="disabled")
        button.pack(anchor="e")
        tree.bind("<<TreeviewSelect>>", select_user)

    def toggle(self, login, active):
        action = "Заблокировать" if active else "Разблокировать"
        if messagebox.askyesno("Доступ", f"{action} {login}?"):
            try:
                auth.set_enabled(self.engine, login, not active)
            except (SQLAlchemyError, UnicodeError):
                messagebox.showerror("Ошибка", "Не удалось изменить доступ.")
            else:
                self.home()

    def change(self):
        new = simpledialog.askstring("Смена пароля", "Новый пароль от 12 символов", show="*", parent=self)
        if new is not None:
            repeat = simpledialog.askstring("Смена пароля", "Повторите пароль", show="*", parent=self)
            if new != repeat or len(new) < 12 or not new.strip():
                messagebox.showwarning("Пароль", "Пароли должны совпадать и содержать от 12 символов.")
            else:
                try:
                    auth.change_password(self.engine, new)
                except (ValueError, SQLAlchemyError, psycopg2.Error):
                    messagebox.showerror("Ошибка", "Не удалось изменить пароль. Проверьте доступ.")
                else:
                    self.logout()
                    messagebox.showinfo("Готово", "Войдите с новым паролем.")

    def close(self):
        if self.engine is not None:
            self.engine.dispose()
        self.destroy()
