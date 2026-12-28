"""Выгрузка уже сформированного отчёта без повторного расчёта."""
import csv
from decimal import Decimal
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.services.reports import check_access


def metadata(report):
    return [
        ("Отчёт", report.title),
        ("Параметры", report.filters),
        ("Сформирован", str(report.created)),
        ("Пользователь", report.author),
    ]


def csv_value(value):
    if isinstance(value, Decimal):
        return format(value, "f").replace(".", ",")
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_csv(path, report):
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerows(metadata(report))
        writer.writerow([])
        writer.writerow(report.columns)
        for row in report.rows:
            writer.writerow([csv_value(v) for v in row])


def write_xlsx(path, report):
    book = Workbook()
    sheet = book.active
    sheet.title = "Отчёт"
    for i, (name, value) in enumerate(metadata(report), 1):
        sheet.cell(i, 1, name).font = Font(bold=True, color="25486C")
        sheet.merge_cells(start_row=i, start_column=2, end_row=i, end_column=len(report.columns))
        cell = sheet.cell(i, 2, value)
        cell.data_type = "s"
    for i, name in enumerate(report.columns, 1):
        cell = sheet.cell(6, i, name)
        cell.fill = PatternFill("solid", fgColor="204661")
        cell.font = Font(color="FFFFFF", bold=True)
        width = max([len(name)+4, 20] + [len(str(r[i-1]))+3 for r in report.rows])
        sheet.column_dimensions[get_column_letter(i)].width = min(60, width)
    sheet.column_dimensions["B"].width = max(sheet.column_dimensions["B"].width, 40)
    for i, row in enumerate(report.rows, 7):
        for j, value in enumerate(row, 1):
            cell = sheet.cell(i, j, value)
            if isinstance(value, str):
                cell.data_type = "s"
            elif isinstance(value, Decimal):
                cell.number_format = '#,##0.00'
    sheet.freeze_panes = "A7"
    sheet.auto_filter.ref = f"A6:{get_column_letter(len(report.columns))}{sheet.max_row}"
    book.save(path)


def export(engine, path, report):
    with engine.connect() as conn:
        login, _ = check_access(conn, report.title)
    if login != report.author:
        raise ValueError("Сформируйте отчёт под своей учётной записью.")
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        write_csv(path, report)
    elif suffix == ".xlsx":
        write_xlsx(path, report)
    else:
        raise ValueError("Выберите формат CSV или XLSX.")
