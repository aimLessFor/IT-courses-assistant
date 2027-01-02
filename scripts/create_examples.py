"""Создать примеры для загрузки в бот, не меняя существующие файлы."""
import csv
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

STUDENTS = [
    ("group", "full_name"),
    ("09-615", "Иванов Иван Иванович"),
    ("09-615", "Петров Олег Игоревич"),
    ("09-615", "Смирнова Анна Павловна"),
    ("09-616", "Орлова Мария Петровна"),
    ("09-616", "Соколов Павел Олегович"),
]
LABS = [
    ("course_code", "lab_number", "title", "deadline"),
    ("PY", "lab01", "Списки и словари", "2027-02-01"),
    ("PY", "lab02", "Строки и файлы", "2027-02-15"),
    ("PY", "lab03", "Таблицы", "2027-03-01"),
]


def create_examples(folder: Path):
    folder.mkdir(exist_ok=True, parents=True)
    for name, rows in [("students.csv", STUDENTS), ("labs_deadlines.csv", LABS)]:
        path = folder / name
        if not path.exists():
            with path.open("x", encoding="utf-8-sig", newline="") as file:
                csv.writer(file).writerows(rows)

    examples = {
        "lab01": "numbers = [2, 4, 4, 6]\nprint({n: numbers.count(n) for n in numbers})\n",
        "lab02": "text = 'Python и его библиотеки'\nprint(text.upper().split())\n",
    }
    for number, code in examples.items():
        path = folder / f"PY_{number}_Ivanov_09-615.zip"
        if not path.exists():
            with ZipFile(path, "x", ZIP_DEFLATED) as archive:
                archive.writestr("main.py", code)

    demo = folder / "PY_lab06_Volkova_09-615.zip"
    if not demo.exists():
        with ZipFile(demo, "x", ZIP_DEFLATED) as archive:
            archive.writestr("main.py", "print('Demo API')\n")

    path = folder / "students.xlsx"
    if path.exists():
        return
    book = Workbook()
    sheet = book.active
    sheet.title = "Студенты"
    for row in STUDENTS:
        sheet.append(row)
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="204B6B")
    sheet.column_dimensions["A"].width = 14
    sheet.column_dimensions["B"].width = 36
    sheet.freeze_panes = "A2"
    with path.open("xb") as file:
        book.save(file)
    book.close()


if __name__ == "__main__":
    create_examples(Path(__file__).resolve().parents[1] / "data" / "examples")
