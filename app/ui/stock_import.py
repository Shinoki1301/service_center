from pathlib import Path
from tkinter import ttk, filedialog, messagebox

from sqlalchemy.exc import SQLAlchemyError

from app.services import stock_import as service
from app.ui.workspace import explain
from app.ui.style import column


class ImportTab(ttk.Frame):
    def __init__(self, parent, app, workspace):
        super().__init__(parent, padding=12)
        self.app = app
        self.workspace = workspace
        self.path = None
        self.rows = []
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        ttk.Button(bar, text="Выбрать CSV", command=self.choose).pack(side="left")
        self.submit = ttk.Button(bar, text="Провести поставку", style="Primary.TButton", command=self.post, state="disabled")
        self.submit.pack(side="right")
        self.name = ttk.Label(bar, text="Файл не выбран")
        self.name.pack(side="left", padx=12)
        ttk.Label(self, text="CSV в UTF-8   ·   sku;quantity   ·   Количество прибавляется к остатку.").pack(
            anchor="w", pady=8)
        self.status = ttk.Label(self, text="Выберите файл для предварительной проверки.", wraplength=800)
        self.status.pack(side="bottom", anchor="w", pady=6)
        grid = ttk.Frame(self)
        grid.pack(fill="both", expand=True)
        grid.rowconfigure(0, weight=1)
        grid.columnconfigure(0, weight=1)
        labels = ["Строка", "Артикул", "Деталь", "Было", "Приход", "Станет", "Проверка"]
        self.table = ttk.Treeview(grid, show="headings", columns=labels)
        for label in labels:
            self.table.heading(label, text=label)
            column(self.table, label, label)
        self.table.tag_configure("error", background="#fff1ef", foreground="#942820")
        self.table.grid(row=0, column=0, sticky="nsew")
        y = ttk.Scrollbar(grid, command=self.table.yview)
        x = ttk.Scrollbar(grid, orient="horizontal", command=self.table.xview)
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=y.set, xscrollcommand=x.set)

    def log(self, status, detail=""):
        try:
            file = service.protocol(self.path, self.app.engine.url.username, self.rows, status, detail)
            self.status.config(text=f"{status}. {detail}  Протокол в exports/imports/{file.name}")
        except OSError:
            self.status.config(text=f"{status}. {detail}  Не удалось записать протокол.")
            messagebox.showwarning("Протокол", f"{status}. Проверьте доступ к папке exports/imports.", parent=self)

    def render(self):
        self.table.delete(*self.table.get_children())
        for row in self.rows:
            before = row.stock if row.stock is not None else "—"
            after = "—" if row.error else row.stock + int(row.amount)
            values = [row.line or "—", row.sku, row.name, before, row.amount, after, row.error or "OK"]
            self.table.insert("", "end", values=values, tags=("error",) if row.error else ())

    def choose(self):
        path = filedialog.askopenfilename(parent=self, title="Поставка запчастей",
                                          filetypes=[("CSV", "*.csv")])
        if not path:
            return
        self.path = path
        self.name.config(text=Path(path).name)
        self.submit.config(state="disabled")
        self.rows = []
        self.table.delete(*self.table.get_children())
        try:
            self.rows = service.preview(self.app.engine, path)
        except (OSError, SQLAlchemyError, ValueError) as error:
            self.log("Не загружено", "Файл недоступен." if isinstance(error,OSError) else explain(error))
            return
        self.render()
        errors = sum(bool(row.error) for row in self.rows)
        if errors:
            self.log("Не загружено", f"Ошибок: {errors}. Остатки не изменены.")
        else:
            amount = sum(int(row.amount) for row in self.rows)
            self.status.config(text=f"Проверено позиций: {len(self.rows)}. Приход: {amount} шт. Изменений пока нет.")
            self.submit.config(state="normal")

    def post(self):
        if not messagebox.askyesno("Поставка", "Прибавить проверенные количества к остаткам? "
                                  "Повторная загрузка файла оформит ещё одну поставку.", parent=self):
            return
        self.submit.config(state="disabled")
        try:
            service.post(self.app.engine, self.rows)
        except ValueError as error:
            self.render()
            self.log("Поставка отменена", str(error))
        except SQLAlchemyError as error:
            self.log("Ошибка базы данных", explain(error) + " Сверьте остатки перед повтором.")
        else:
            self.log("Поставка проведена", f"Позиций: {len(self.rows)}.")
            self.workspace.load(self.workspace.index)
