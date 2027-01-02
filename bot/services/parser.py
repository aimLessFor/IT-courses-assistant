import csv
import re
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook
from pydantic import BaseModel, Field, ValidationError, field_validator

MAX_SIZE = 10 * 1024 * 1024
MAX_ROWS = 10_000
CSV_TYPES = {"text/csv", "text/plain", "application/csv", "application/vnd.ms-excel"}
XLSX_TYPES = {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/zip"}


class TableError(ValueError):
    """Ошибка в файле преподавателя, которую можно показать в чате."""


def group_code(text):
    # Телефон может автоматически заменить дефис на тире.
    text = re.sub(r"\s*[-‐‑‒–—−]\s*", "-", text.strip())
    return text.upper()


class StudentRow(BaseModel):
    group: str = Field(pattern=r"^[0-9A-ZА-ЯЁ]+(-[0-9A-ZА-ЯЁ]+)*$", max_length=24)
    full_name: str = Field(
        pattern=r"^[А-Яа-яЁёA-Za-z]+([- '’][А-Яа-яЁёA-Za-z]+)+$", max_length=100
    )
    course_code: str = Field(pattern=r"^[A-Z][A-Z0-9]{0,11}$")

    @field_validator("full_name")
    @classmethod
    def check_name(cls, value):
        if " " not in value:
            raise ValueError("Нужны фамилия и имя.")
        return value


class LabRow(BaseModel):
    course_code: str = Field(pattern=r"^[A-Z][A-Z0-9]{0,11}$")
    lab_number: str = Field(pattern=r"^lab(0[1-9]|[1-9][0-9]{1,2})$")
    title: str = Field(min_length=1, max_length=200)
    deadline: date

    @field_validator("deadline", mode="before")
    @classmethod
    def check_date(cls, value):
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Нужна дата ГГГГ-ММ-ДД.")
        return date.fromisoformat(value)


def check_file(name: str, mime: str | None, size: int | None, kind: str) -> str:
    if size is not None and size > MAX_SIZE:
        raise TableError("Размер документа превышает 10 МБ.")
    extension = Path(name).suffix.lower()
    if extension == ".csv":
        allowed = CSV_TYPES
    elif extension == ".xlsx" and kind == "students":
        allowed = XLSX_TYPES
    else:
        raise TableError("Для студентов нужен CSV или XLSX, для дедлайнов — CSV.")

    file_type = (mime or "").split(";")[0].strip().lower()
    if file_type and file_type not in allowed | {"application/octet-stream"}:
        raise TableError("Тип документа не соответствует расширению файла.")
    return extension


def read_excel(data: bytes):
    try:
        # XLSX — архив. До чтения ограничиваем объём распакованных данных.
        with ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 50 * 1024 * 1024:
                raise TableError("Содержимое XLSX превышает 50 МБ.")
        book = load_workbook(BytesIO(data), read_only=True, keep_links=False)
        try:
            sheet = book.worksheets[0]
            if (sheet.max_column or 0) > 3 or (sheet.max_row or 0) > MAX_ROWS + 1:
                raise TableError("Для списка нужен лист с 2–3 столбцами и максимум 10 000 строк данных.")
            for row in sheet.iter_rows(values_only=True):
                yield row
        finally:
            book.close()
    except TableError:
        raise
    except Exception as error:
        raise TableError("Не удалось открыть XLSX. Проверьте файл и первый лист.") from error


def read_csv(data: bytes):
    try:
        text = data.decode("utf-8-sig")
        delimiter = ";" if ";" in text.partition("\n")[0] else ","
        yield from csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
    except (UnicodeDecodeError, csv.Error) as error:
        raise TableError("Проверьте разделители и кодировку CSV. Нужен UTF-8.") from error


def parse_table(name, data, kind, default_course="PY", mime=None):
    extension = check_file(name, mime, len(data), kind)
    rows = read_excel(data) if extension == ".xlsx" else read_csv(data)
    students = kind == "students"
    required = ["group", "full_name"] if students else ["course_code", "lab_number", "title", "deadline"]
    header = [str(cell).strip().lower() for cell in next(rows, [])]
    allowed = [set(required)]
    if students:
        allowed.append(set(required + ["course_code"]))
    if set(header) not in allowed or len(header) != len(set(header)):
        raise TableError("Проверьте заголовок. Нужны столбцы " + ", ".join(required) + ".")

    result = []
    seen = set()
    for line, row in enumerate(rows, start=2):
        if line > MAX_ROWS + 1:
            raise TableError("В одном файле допускается до 10 000 строк данных.")
        values = ["" if cell is None else " ".join(str(cell).split()) for cell in row]
        if not any(values):
            continue
        if len(values) != len(header):
            raise TableError(f"Строка {line}. Число столбцов не совпадает с заголовком.")

        fields = dict(zip(header, values))
        fields["course_code"] = fields.get("course_code", default_course).upper()
        if students:
            fields["group"] = group_code(fields["group"])
        try:
            item = StudentRow(**fields) if students else LabRow(**fields)
        except ValidationError as error:
            field = error.errors()[0]["loc"][0]
            hint = {
                "deadline": " Укажите существующую дату в формате ГГГГ-ММ-ДД.",
                "lab_number": " Пример номера — lab01.",
                "full_name": " Укажите фамилию и имя полностью.",
            }.get(field, "")
            raise TableError(f"Строка {line}. Проверьте поле {field}.{hint}") from error

        if students:
            key = (item.group, item.full_name.casefold())
        else:
            key = (item.course_code, item.lab_number)
        if key in seen:
            raise TableError(f"Строка {line}. Такая запись уже есть в этом файле.")
        seen.add(key)
        result.append(item)

    if not result:
        raise TableError("В таблице есть заголовок, но нет данных.")
    return result


class WorkError(ValueError):
    """Сообщение для студента, если работу нельзя принять."""


class WorkName(BaseModel):
    course: str
    number: str
    surname: str
    group: str


ZIP_NAME = re.compile(
    r"(?P<course>[A-Z][A-Z0-9]{0,11})_"
    r"(?P<number>lab(?:0[1-9]|[1-9][0-9]{1,2}))_"
    r"(?P<surname>[А-Яа-яЁёA-Za-z'’-]{1,100})_"
    r"(?P<group>[0-9A-ZА-ЯЁ-]{1,24})\.(?i:zip)"
)
ZIP_TYPES = {"application/zip", "application/x-zip-compressed", "application/x-zip",
             "application/octet-stream"}


def parse_work_name(filename: str, mime: str | None = None) -> WorkName:
    match = ZIP_NAME.fullmatch(filename)
    if not match:
        raise WorkError("Проверьте имя архива. Пример — PY_lab01_Ivanov_09-615.zip.")
    if mime and mime.split(";")[0].strip().lower() not in ZIP_TYPES:
        raise WorkError("Ожидается ZIP. Проверьте тип файла и доступ по ссылке.")
    return WorkName(**match.groupdict())


def latin_name(surname: str) -> str:
    # Допускаем оба варианта написания, например Иванов и Ivanov.
    letters = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
    latin = "a b v g d e e zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya".split()
    mapping = dict(zip(letters, latin, strict=True))
    result = "".join(mapping.get(char, char) for char in surname.lower())
    return result.replace("_", "").title()


def check_material(document):
    """Проверка вложения преподавателя перед пересылкой по Telegram file_id."""
    if document.file_size is None or document.file_size > MAX_SIZE:
        raise TableError("Размер документа должен быть известен и не превышать 10 МБ.")
    types = {
        ".pdf": {"application/pdf"}, ".zip": ZIP_TYPES,
        ".csv": CSV_TYPES, ".xlsx": XLSX_TYPES,
        ".txt": {"text/plain"}, ".md": {"text/markdown", "text/plain"},
        ".py": {"text/x-python", "text/plain", "application/x-python-code"},
        ".ipynb": {"application/x-ipynb+json", "application/json", "text/plain"},
        ".doc": {"application/msword"}, ".ppt": {"application/vnd.ms-powerpoint"},
        ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
        ".pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
        ".png": {"image/png"}, ".jpg": {"image/jpeg"}, ".jpeg": {"image/jpeg"},
    }
    extension = Path(document.file_name or "").suffix.lower()
    mime = (document.mime_type or "").split(";")[0].strip().lower()
    if extension not in types:
        raise TableError("Формат не поддерживается. Пришлите PDF, таблицу, презентацию, текст, код, изображение или ZIP.")
    if mime and mime != "application/octet-stream" and mime not in types[extension]:
        raise TableError("Тип документа не соответствует расширению файла.")
