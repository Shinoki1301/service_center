from datetime import date, timedelta
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, StringVar
from sqlalchemy.exc import SQLAlchemyError

from app.services import reports
from app.services.report_export import export
from app.ui.workspace import explain
from app.ui.style import column


class ReportsTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=12)
        self.app = app
        self.report = None
        self.title = StringVar()
        self.start = StringVar(value=str(date.today() - timedelta(days=365)))
        self.end = StringVar(value=str(date.today()))
        self.minimum = StringVar(value="2")
        top = ttk.Frame(self)
        top.pack(fill="x")
        select = ttk.Combobox(top, state="readonly", values=reports.ACCESS[app.user.rolname],
                              textvariable=self.title, width=48)
        select.pack(side="left", fill="x", expand=True)
        select.current(0)
        self.csv = ttk.Button(top, text="Сохранить CSV", command=lambda: self.save("csv"))
        self.xlsx = ttk.Button(top, text="Сохранить XLSX", command=lambda: self.save("xlsx"))
        self.csv.pack(side="left", padx=6)
        self.xlsx.pack(side="left")
        filters = ttk.Frame(self)
        filters.pack(fill="x", pady=12)
        for label, variable in [("С", self.start), ("по", self.end)]:
            ttk.Label(filters, text=label).pack(side="left")
            ttk.Entry(filters, textvariable=variable, width=13).pack(side="left", padx=6)
        ttk.Label(filters, text="ГГГГ-ММ-ДД").pack(side="left")
        ttk.Button(filters, text="Сформировать", style="Primary.TButton", command=self.build).pack(side="right")
        self.threshold = ttk.Frame(filters)
        ttk.Label(self.threshold, text="Минимум заказов").pack(side="left")
        ttk.Entry(self.threshold, textvariable=self.minimum, width=6).pack(side="left", padx=5)
        self.info = ttk.Label(self)
        self.info.pack(side="bottom", anchor="w", pady=8)
        grid = ttk.Frame(self)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=1)
        grid.rowconfigure(0, weight=1)
        self.table = ttk.Treeview(grid, show="headings")
        self.table.grid(row=0, column=0, sticky="nsew")
        y = ttk.Scrollbar(grid, command=self.table.yview)
        x = ttk.Scrollbar(grid, orient="horizontal", command=self.table.xview)
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        for variable in (self.title, self.start, self.end, self.minimum):
            variable.trace_add("write", self.reset)
        self.reset()

    def reset(self, *args):
        self.report = None
        self.table.delete(*self.table.get_children())
        self.table["columns"] = ()
        self.csv.config(state="disabled")
        self.xlsx.config(state="disabled")
        self.info.config(text="Выберите период и нажмите «Сформировать».")
        if self.title.get() == reports.FAULTS:
            self.threshold.pack(side="left", padx=10)
        else:
            self.threshold.pack_forget()

    def build(self):
        self.reset()
        try:
            r = reports.generate(self.app.engine, self.title.get(), self.start.get(),
                                 self.end.get(), self.minimum.get())
        except (SQLAlchemyError, ValueError) as error:
            messagebox.showerror("Отчёты", explain(error), parent=self)
            return
        self.report = r
        self.table["columns"] = [f"c{i}" for i in range(len(r.columns))]
        for i, name in enumerate(r.columns):
            key = f"c{i}"
            self.table.heading(key, text=name)
            column(self.table, key, name)
        self.table.tag_configure("odd", background="#f5f8fc")
        for i, row in enumerate(r.rows):
            self.table.insert("", "end", tags=("odd",) if i % 2 else (), values=[str(value) for value in row])
        summary = f"Строк: {len(r.rows)}"
        if r.title == reports.REPEATS:
            summary += f"   ·   По гарантии: {sum(row[-1] == 'Да' for row in r.rows)}"
        if not r.rows:
            summary = "За выбранный период данных нет"
        self.info.config(text=f"{summary}   ·   {r.created}   ·   {r.author}")
        self.csv.config(state="normal")
        self.xlsx.config(state="normal")

    def save(self, suffix):
        try:
            folder = Path(__file__).resolve().parents[2] / "exports"
            folder.mkdir(exist_ok=True)
            stamp = self.report.created.strftime("%Y-%m-%d_%H-%M-%S")
            path = filedialog.asksaveasfilename(
                parent=self, initialdir=str(folder), defaultextension="."+suffix,
                initialfile=f"{self.report.title}_{stamp}.{suffix}",
                filetypes=[(suffix.upper(),"*."+suffix)])
            if path:
                if Path(path).suffix.lower() != "."+suffix:
                    raise ValueError(f"Используйте расширение .{suffix}")
                export(self.app.engine, path, self.report)
                messagebox.showinfo("Готово", f"Сохранено в {path}", parent=self)
        except OSError:
            messagebox.showerror("Экспорт", "Проверьте доступ к папке и закройте файл в Excel.", parent=self)
        except (SQLAlchemyError, ValueError) as error:
            messagebox.showerror("Экспорт", explain(error), parent=self)
