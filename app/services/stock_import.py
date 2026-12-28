"""Импорт одной поставки. Количество в CSV прибавляется к остатку."""
import csv
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Part, PartStock

MAX_INT = 2147483647


@dataclass
class Line:
    line: int
    sku: str
    amount: str
    error: str = ""
    name: str = ""
    stock: int | None = None
    part_id: int | None = None


def read_csv(path):
    rows = []
    line = 1
    try:
        with open(path, encoding="utf-8-sig", newline="") as file:
            reader = csv.reader(file, delimiter=";", strict=True)
            header = next(reader, [])
            if [x.strip().lower() for x in header] != ["sku", "quantity"]:
                return [Line(1, "", "", "Первая строка должна быть sku;quantity")]
            line = 2
            for values in reader:
                start = line
                line = reader.line_num + 1
                if not values:
                    continue
                sku = values[0].strip()
                amount = values[1].strip() if len(values) >= 2 else ""
                row = Line(start, sku, amount)
                if len(values) != 2:
                    row.error = "Ожидаются ровно два поля"
                elif not sku or len(sku) > 60 or not sku.isprintable():
                    row.error = "Артикул должен содержать от 1 до 60 печатных символов"
                elif not amount.isascii() or not amount.isdigit() or len(amount) > 10 or not 1 <= int(amount) <= MAX_INT:
                    row.error = "Количество должно быть целым числом от 1 до 2147483647"
                rows.append(row)
    except UnicodeDecodeError:
        return [Line(0, "", "", "Не удалось прочитать файл. Сохраните CSV в UTF-8")]
    except csv.Error:
        rows.append(Line(line, "", "", "Ошибка структуры CSV или кавычек"))
    if not rows:
        rows.append(Line(1, "", "", "После заголовка отсутствуют данные"))
    counts = Counter(row.sku for row in rows if row.sku)
    for row in rows:
        if not row.error and counts[row.sku] > 1:
            row.error = "Артикул повторяется в файле"
    return rows


def preview(engine, path):
    rows = read_csv(path)
    codes = [row.sku for row in rows if not row.error]
    found = {}
    with Session(engine) as session:
        for i in range(0, len(codes), 1000):
            query = (select(Part.sku, Part.id, Part.name, PartStock.quantity)
                     .outerjoin(PartStock, PartStock.part_id == Part.id)
                     .where(Part.sku.in_(codes[i:i+1000])))
            for sku, part_id, name, stock in session.execute(query):
                found[sku] = (part_id, name, stock)
    for row in rows:
        if not row.error:
            if row.sku not in found:
                row.error = "Артикул не найден в справочнике"
            else:
                row.part_id, row.name, row.stock = found[row.sku]
                if row.stock is None:
                    row.error = "Отсутствует запись складского остатка"
                elif row.stock + int(row.amount) > MAX_INT:
                    row.error = "Итоговый остаток превышает предел PostgreSQL integer"
    return rows


def post(engine, rows):
    if not rows or any(row.error for row in rows):
        raise ValueError("Исправьте ошибки и заново выберите файл.")
    # Один порядок блокировок для параллельных поставок.
    with Session(engine) as session, session.begin():
        for row in sorted(rows, key=lambda x: x.part_id):
            query = (select(PartStock).join(Part, Part.id == PartStock.part_id)
                     .where(Part.id == row.part_id, Part.sku == row.sku, Part.name == row.name)
                     .with_for_update())
            stock = session.scalar(query)
            if stock is None or stock.quantity != row.stock:
                row.error = "Карточка или остаток изменились. Повторите проверку файла"
                raise ValueError(f"Строка {row.line}. {row.error}.")
            stock.quantity += int(row.amount)
            session.flush()


def protocol(path, login, rows, status, detail=""):
    now = datetime.now()
    folder = Path(__file__).resolve().parents[2] / "exports" / "imports"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"import_{now:%Y%m%d_%H%M%S_%f}.txt"
    rejected = sum(bool(row.error) for row in rows)
    lines = [
        f"Дата и время: {now:%Y-%m-%d %H:%M:%S}", f"Сотрудник: {login}",
        f"Файл: {Path(path).name}", f"Результат: {status}",
        f"Строк с ошибками: {rejected}", detail,
        "Строка | Артикул | Приход | Результат",
    ]
    for row in rows:
        result = row.error or status
        lines.append(f"{row.line or '—'} | {row.sku!r} | {row.amount!r} | {result}")
    target.write_text("\n".join(lines)+"\n", encoding="utf-8-sig")
    return target
