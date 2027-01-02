from collections import defaultdict
from io import BytesIO

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from bot.db.models import Lab, Student, Submission, Review
from bot.services.reviews import feedback
from bot.db.repository import group_students
from bot.services.attendance import get_marks, totals


async def report_data(session, group, day=None):
    students = await group_students(session, group.id)
    marks = await get_marks(session, group, day)
    names = {student.id: student.full_name for student in students}
    visits = [(group.code, group.course_code, m.lecture_date, names[m.student_id],
               "Присутствует" if m.present else "Отсутствует") for m in marks]
    sheets = {"Посещаемость": (["Группа", "Курс", "Дата", "ФИО", "Отметка"], visits)}
    if day is not None:
        return sheets

    labs = list(await session.scalars(
        select(Lab).filter_by(group_id=group.id, course_code=group.course_code)
    ))
    query = (
        select(Submission, Lab, Review).join(Lab, Lab.id == Submission.lab_id)
        .join(Student, Student.id == Submission.student_id).outerjoin(Review, Review.work_id == Submission.id)
        .where(Student.group_id == group.id, Lab.group_id == group.id,
               Lab.course_code == group.course_code)
        .order_by(Submission.submitted_at, Submission.id)
    )
    works = []
    passed = defaultdict(set)
    for work, lab, review in await session.execute(query):
        info = feedback(review)
        passed[work.student_id].add(lab.id)
        works.append((group.code, group.course_code, names[work.student_id], lab.number,
                      lab.title, lab.deadline, work.submitted_at, work.status, work.file_path,
                      info["result"], info["grade"], info["comment"]))

    people, _, _ = totals(students, marks)
    summary = []
    for student, row in zip(students, people):
        name, visits, missed, percent = row
        count = len(passed[student.id])
        summary.append((group.code, group.course_code, name, count, len(labs) - count,
                        visits, missed, percent))
    return {
        "Сданные работы": (["Группа", "Курс", "ФИО", "Задание", "Тема", "Дедлайн",
                            "Дата сдачи", "Статус", "Файл", "Проверка", "Оценка", "Комментарий"], works),
        **sheets,
        "Сводка по студентам": (["Группа", "Курс", "ФИО", "Сдано", "Не сдано",
                                "Посещено", "Пропущено", "Посещаемость, %"], summary),
    }


def excel_file(sheets):
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for title, (columns, rows) in sheets.items():
            table = pd.DataFrame(rows, columns=columns)
            table.to_excel(writer, sheet_name=title, index=False)
            sheet = writer.sheets[title]
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for index, column in enumerate(sheet.columns, 1):
                header = column[0]
                header.fill = PatternFill("solid", fgColor="145664")
                header.font = Font(bold=True, color="FFFFFF")
                width = max(len(str(cell.value)) for cell in column)
                sheet.column_dimensions[get_column_letter(index)].width = min(60, width + 5)
                for cell in column[1:]:
                    # Тема задания из CSV должна оставаться текстом, даже если начинается с "=".
                    if cell.data_type == "f":
                        cell.data_type = "s"
    return buf.getvalue()
