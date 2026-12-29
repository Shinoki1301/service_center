"""Общее оформление стандартных виджетов Tkinter."""
from tkinter import ttk

INK = "#19324b"
BLUE = "#155baa"
LINE = "#cfdae6"
PALE = "#edf3f9"
FONT = ("Segoe UI", 10)


def setup(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(background=PALE)
    root.option_add("*Font", FONT)
    style.configure(".", font=FONT, foreground=INK, background="white", bordercolor=LINE)
    style.configure("Header.TFrame", background=INK)
    style.configure("Header.TLabel", foreground="white", background=INK, font=("Segoe UI", 15, "bold"))
    style.configure("User.TLabel", foreground="#e1edfc", background=INK)
    style.configure("Muted.TLabel", foreground="#50647a")
    style.configure("TButton", padding=(10, 5), width=0, borderwidth=1,
                    lightcolor="white", darkcolor="white")
    style.map("TButton", background=[("active", PALE)], foreground=[("disabled", "#78899a")])
    style.configure("Primary.TButton", background=BLUE, foreground="white", bordercolor=BLUE,
                    lightcolor=BLUE, darkcolor=BLUE)
    style.map("Primary.TButton", background=[("disabled", "#dce5ef"), ("pressed", INK), ("active", "#104987")],
              foreground=[("disabled", "#53667a")])
    style.configure("Danger.TButton", foreground="#a72b35")
    for name in ("TEntry", "TCombobox"):
        style.configure(name, padding=5, fieldbackground="white", arrowcolor=INK)
        style.map(name, bordercolor=[("focus", BLUE)], fieldbackground=[("readonly", "white")])
    style.map("TCombobox", selectbackground=[("readonly", "white")],
              selectforeground=[("readonly", INK)], foreground=[("readonly", INK)])
    style.configure("TNotebook", background="white", borderwidth=0)
    style.configure("TNotebook.Tab", padding=(12, 7), background=PALE)
    style.map("TNotebook.Tab", expand=[("selected", (0, 0, 0, 0))], padding=[("selected", (12, 7))], background=[("selected", BLUE)], foreground=[("selected", "white")])
    style.configure("Treeview", background="white", fieldbackground="white",
                    rowheight=max(29, int(root.winfo_fpixels("21p"))))
    style.map("Treeview", background=[("selected", "#cfe5ff")], foreground=[("selected", INK)])
    style.configure("Treeview.Heading", background=PALE, padding=(5, 6), font=("Segoe UI", 10, "bold"))


def column(tree, key, title, orders=False):
    widths = {"ID": 68, "Строка": 78, "Было": 70, "Приход": 85, "Станет": 78,
              "На складе": 110, "Свободно": 110, "Деталь": 370, "Проверка": 390,
              "Мастер": 275, "ФИО": 275, "Клиент": 275, "Статус": 205, "Номер": 166,
              "Талон": 196, "Серийный №": 175, "Принят": 226, "Дата": 226, "Проблема": 280,
              "Описание": 250, "Название": 245, "Неисправность": 260, "Модель": 215}
    if orders:
        widths.update({"ID": 56, "Номер": 141, "Статус": 164, "Серийный №": 125,
                       "Мастер": 220, "Проблема": 217, "Принят": 135, "Сумма, ₽": 105, "План": 94})
    fixed = title in ("ID", "Строка", "Было", "Приход", "Станет", "На складе", "Свободно")
    width = int(widths.get(title, 155) * max(1, tree.winfo_fpixels("1i") / 96))
    anchor = "center" if fixed else "w"
    tree.heading(key, anchor=anchor)
    tree.column(key, width=width, minwidth=width, stretch=not fixed, anchor=anchor)
