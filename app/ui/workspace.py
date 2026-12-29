import tkinter as tk
from tkinter import ttk, messagebox
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import models as m
from app.ui.style import column
from app.services import catalog as c, orders as o


def explain(exc):
    if isinstance(exc, UnicodeError):
        return "Проверьте доступ к базе и блокировку учётной записи."
    if isinstance(exc, ValueError):
        return str(exc)
    err = getattr(exc,"orig",None)
    code = getattr(err,"pgcode",None)
    if code == "P0001":
        return err.diag.message_primary
    return {
        "23505":"Такая запись уже существует. Проверьте уникальные поля.",
        "23503":"Есть связанные записи либо выбранный объект удалён.",
        "23514":"Проверьте даты, количество и стоимость.",
        "42501":"У вашей роли нет прав на эту операцию.",
        "22003":"Слишком большое число.",
        "22001":"Слишком длинное значение.",
        "40P01":"Конфликт операций. Повторите действие.",
    }.get(code, f"Не удалось выполнить операцию. Проверьте подключение и доступ. Код {code or 'соединения'}.")


def show_text(parent, title, content):
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent.winfo_toplevel())
    box = tk.Text(win, relief="flat", spacing3=4, foreground="#19324b", width=82, height=24, wrap="word", padx=18, pady=14, font=("Segoe UI", 11))
    scroll = ttk.Scrollbar(win, command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right",fill="y")
    box.pack(fill="both",expand=True)
    box.tag_configure("section", font=("Segoe UI", 11, "bold"), foreground="#155baa", spacing1=5)
    box.tag_configure("title", font=("Segoe UI", 15, "bold"), spacing3=9)
    for i, line in enumerate(content.splitlines()):
        tag = ""
        if title == "Карточка заказа":
            if i == 0:
                tag = "title"
            elif line in ("История", "Диагностика", "Работы", "Резервы", "Списания"):
                tag = "section"
        box.insert("end", line + "\n", tag)
    box.configure(state="disabled")
    win.grab_set()


class Form(tk.Toplevel):
    def __init__(self, parent, title, fields, defaults, choices, optional, submit):
        super().__init__(parent)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(False,False)
        panel = ttk.Frame(self,padding=20)
        panel.pack()
        self.inputs = {}
        self.choices = choices
        self.optional = optional
        self.submit = submit
        ttk.Label(panel,text=title,font=("Segoe UI",14,"bold")).pack(anchor="w")
        for key,label in fields.items():
            suffix = " (ГГГГ-ММ-ДД)" if key in ("planned","purchase_date","hired_on") else ""
            ttk.Label(panel,text=label.rstrip(" *")+suffix+(" (необязательно)" if key in optional else "")).pack(anchor="w",pady=(7,2))
            value = defaults.get(key)
            if key in choices:
                items = choices[key]
                widget = ttk.Combobox(panel,width=57,values=list(items),height=10)
                widget.set(next((name for name,pk in items.items() if pk == value),""))
                widget.bind("<KeyRelease>",lambda e, values=items: self.filter(e,values))
            else:
                widget = ttk.Entry(panel,width=60)
                if value is not None:
                    widget.insert(0,str(value))
            widget.pack(fill="x")
            self.inputs[key] = widget
        if choices:
            ttk.Label(panel,text="Введите часть названия и раскройте список стрелкой.").pack(anchor="w",pady=6)
        ttk.Button(panel,text="Сохранить",style="Primary.TButton",command=self.save).pack(fill="x",pady=(14,0))
        self.bind("<Escape>",lambda e:self.destroy())
        self.update_idletasks()
        root = parent.winfo_toplevel()
        x = root.winfo_rootx() + (root.winfo_width() - self.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - self.winfo_reqheight()) // 2
        self.geometry(f"+{max(0,x)}+{max(0,y)}")
        self.grab_set()
        next(iter(self.inputs.values())).focus_set()

    def filter(self,event,values):
        if event.keysym not in ("Up","Down","Return","Tab","Escape"):
            term = event.widget.get().casefold()
            event.widget["values"] = [v for v in values if term in v.casefold()]

    def save(self):
        try:
            data = {}
            for key,widget in self.inputs.items():
                value = widget.get().strip()
                if not value and key not in self.optional:
                    widget.focus_set()
                    raise ValueError("Заполните обязательное поле.")
                if key in self.choices:
                    if value not in self.choices[key]:
                        widget.focus_set()
                        raise ValueError("Выберите значение из списка.")
                    value = self.choices[key][value]
                data[key] = value
            self.submit(data)
        except (ValueError,SQLAlchemyError) as exc:
            messagebox.showwarning("Проверка",explain(exc),parent=self)
        else:
            self.destroy()


class Workspace(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(8, 4))
        self.app = app
        self.role = app.user.rolname
        self.sections = c.SECTIONS[self.role]
        nav = ttk.Frame(self)
        nav.pack(fill="x",pady=8)
        self.category = ttk.Combobox(nav,state="readonly",values=[c.TITLES[x] for x in self.sections],width=19)
        self.category.pack(side="left")
        self.category.current(0)
        self.category.bind("<<ComboboxSelected>>",self.switch)
        self.field = ttk.Combobox(nav,state="readonly",width=16)
        self.field.pack(side="left",padx=6)
        self.term = ttk.Entry(nav,width=24)
        self.term.pack(side="left",fill="x",expand=True)
        self.term.bind("<Return>",lambda e:self.load(0))
        self.exact = tk.BooleanVar()
        ttk.Checkbutton(nav,text="Точно",variable=self.exact).pack(side="left",padx=5)
        ttk.Button(nav,text="Найти",style="Primary.TButton",command=lambda:self.load(0)).pack(side="left")
        ttk.Button(nav,text="Сбросить",command=self.switch).pack(side="left",padx=4)
        self.tools = ttk.Frame(self)
        self.tools.pack(fill="x",pady=6)
        footer = ttk.Frame(self)
        footer.pack(side="bottom",fill="x",pady=8)
        self.info = ttk.Label(footer, style="Muted.TLabel")
        self.info.pack(side="left")
        self.pages = {}
        for label,delta in [("Далее",1),("Назад",-1),("Обновить",0)]:
            button = ttk.Button(footer, text=label, command=lambda d=delta:self.load(self.index+d))
            button.pack(side="right", padx=(5, 0))
            self.pages[delta] = button
        grid = ttk.Frame(self)
        grid.pack(fill="both",expand=True)
        grid.columnconfigure(0,weight=1)
        grid.rowconfigure(0,weight=1)
        self.tree = ttk.Treeview(grid,show="headings",selectmode="browse")
        self.tree.tag_configure("odd", background="#f5f8fc")
        self.tree.grid(row=0,column=0,sticky="nsew")
        sy = ttk.Scrollbar(grid,command=self.tree.yview)
        sx = ttk.Scrollbar(grid,orient="horizontal",command=self.tree.xview)
        sy.grid(row=0,column=1,sticky="ns")
        sx.grid(row=1,column=0,sticky="ew")
        self.tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        self.tree.bind("<<TreeviewSelect>>",self.toolbar)
        self.tree.bind("<Double-1>",self.open_row)
        self.switch()

    def switch(self,event=None):
        self.category.selection_clear()
        self.model = self.sections[self.category.current()]
        self.sort, self.desc, self.index = 0, True, 0
        self.term.delete(0,"end")
        self.exact.set(False)
        self.labels = c.listing(self.model)[1]
        self.field["values"] = ["Все поля",*self.labels]
        self.field.current(0)
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = [f"c{i}" for i in range(len(self.labels))]
        for i,label in enumerate(self.labels):
            column(self.tree, f"c{i}", label, orders=self.model is c.O)
        self.load(0)

    def order_by(self,i):
        self.desc = not self.desc if self.sort==i else False
        self.sort = i
        self.load(0)

    def load(self,index,select_id=None):
        try:
            with Session(self.app.engine) as s:
                rows,total,self.index = c.page(s,self.model,self.term.get().strip(),self.field.current(),
                                               self.exact.get(),self.sort,self.desc,index)
        except (SQLAlchemyError,ValueError) as exc:
            self.tree.delete(*self.tree.get_children())
            self.info.config(text="Данные недоступны")
            self.toolbar()
            messagebox.showerror("Список",explain(exc))
            return
        for i,label in enumerate(self.labels):
            arrow = (" ↓" if self.desc else " ↑") if i==self.sort else ""
            self.tree.heading(f"c{i}",text=label+arrow,command=lambda n=i:self.order_by(n))
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(rows):
            values = ["" if v is None else str(v) for v in row]
            if self.model is c.O:
                values[6] = row[6].strftime("%Y-%m-%d %H:%M")
            self.tree.insert("", "end", iid=str(row[0]), tags=("odd",) if i % 2 else (), values=values)
        if select_id and self.tree.exists(str(select_id)):
            self.tree.selection_set(str(select_id))
            self.tree.see(str(select_id))
        self.pages[-1].configure(state="disabled" if self.index == 0 else "normal")
        self.pages[1].configure(state="disabled" if (self.index+1)*c.PAGE >= total else "normal")
        self.info.config(text=f"Записей {total}     Страница {self.index+1} из {max(1,(total+c.PAGE-1)//c.PAGE)}")
        self.toolbar()

    def toolbar(self,event=None):
        for widget in self.tools.winfo_children():
            widget.destroy()
        selected = self.tree.selection()
        pk = int(selected[0]) if selected else None
        buttons = []
        if self.model in c.FIELDS:
            buttons = ["Добавить"]
            if pk:
                buttons += ["Изменить","Удалить"]
                if self.model is m.Part:
                    buttons += ["Поступление","Инвентаризация"]
        elif self.model is c.O:
            if self.role == o.DESK:
                buttons.append(o.NEW)
            if pk:
                buttons += ["Карточка",*o.actions(self.role,self.tree.set(str(pk),"c2"))]
        if not buttons:
            ttk.Label(self.tools,text="Выберите строку для просмотра").pack(side="left")
        for name in buttons:
            style = "TButton"
            if name in ("Добавить", o.NEW, o.ISSUE, o.READY):
                style = "Primary.TButton"
            elif name in ("Удалить", o.CANCEL):
                style = "Danger.TButton"
            ttk.Button(self.tools, text=name, style=style, command=lambda a=name:self.run(a,pk)).pack(side="left",padx=(0,4))

    def open_row(self,event):
        row = self.tree.identify_row(event.y)
        if row:
            self.run("Карточка" if self.model is c.O else "Изменить" if self.model in c.FIELDS else "Просмотр",int(row))

    def run(self,action,pk):
        try:
            self.prepare(action,pk)
        except (SQLAlchemyError,ValueError) as exc:
            messagebox.showerror("Операция",explain(exc))

    def prepare(self,action,pk):
        model = self.model
        if action in ("Добавить",o.NEW):
            pk = None
        if action == "Просмотр":
            values = self.tree.item(str(pk),"values")
            show_text(self,c.TITLES[model],"\n".join(f"{k} — {v}" for k,v in zip(self.labels,values)))
            return
        if action == "Удалить":
            if messagebox.askyesno("Удаление",f"Удалить запись № {pk} из раздела «{c.TITLES[model]}»?"):
                with Session(self.app.engine) as s, s.begin():
                    c.remove(s,model,pk)
                self.load(self.index)
            return
        defaults,choices,optional = {},{},set()
        with Session(self.app.engine) as s:
            if action == "Карточка":
                show_text(self,"Карточка заказа",o.details(s,pk,self.role))
                return
            if model is c.O:
                fields = o.FORM.get(action,{})
                optional = {key for key,label in fields.items() if label.endswith("*")}
                if pk:
                    order = s.get(c.O,pk)
                    if not order:
                        raise ValueError("Обновите список.")
                    defaults.update(responsible_master_id=order.responsible_master_id,
                                    problem_description=order.problem_description,planned=order.planned_issue_date,
                                    days=90,qty=1,terms="Гарантия на выполненные работы")
                    if action == o.AGREE:
                        total = o.calculate_order_total(s,pk)
                        defaults["cost"] = max(total,order.estimated_cost or 0,order.agreed_cost or 0)
                    if "reserve" in fields:
                        choices["reserve"] = {
                            f"{r.id} · {s.get(m.Part,r.part_id).name} · {r.quantity} шт.": r.id
                            for r in o.active(s,pk)}
            elif action in ("Поступление","Инвентаризация"):
                fields = {"quantity":"Добавить единиц" if action=="Поступление" else "Новый физический остаток"}
            else:
                fields = c.FIELDS[model].copy()
                if pk:
                    fields.pop("quantity",None)
                    obj = s.get(model,pk)
                    if not obj:
                        raise ValueError("Обновите список.")
                    defaults = {k:getattr(obj,k) for k in fields}
                else:
                    defaults = {"quantity":0,"is_active":True}
                optional = {k for k in fields if k!="quantity" and model.__table__.c[k].nullable}
            for key in fields:
                if key.endswith("_id") or key=="is_active":
                    choices[key] = c.options(s,key)
                if key in choices and not choices[key]:
                    raise ValueError(f"Нет вариантов для поля «{fields[key]}».")
        def submit(data):
            target = pk
            with Session(self.app.engine) as s, s.begin():
                if model is c.O:
                    target = o.apply_action(s,self.app.user,pk,action,data)
                elif action in ("Поступление","Инвентаризация"):
                    c.adjust_stock(s,pk,data["quantity"],action=="Поступление")
                else:
                    target = c.save(s,model,pk,data)
            if pk is None:
                self.term.delete(0,"end")
                self.sort,self.desc = 0,True
            self.load(self.index if pk else 0,target)
        if fields:
            Form(self,action+" · "+c.TITLES[model],fields,defaults,choices,optional,submit)
        elif messagebox.askyesno("Заказ",f"Заказ № {pk}. Выполнить действие «{action}»?"):
            submit({})
