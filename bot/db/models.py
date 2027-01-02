from datetime import date, datetime

from sqlalchemy import BigInteger, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    course_code: Mapped[str]


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (UniqueConstraint("group_id", "full_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    full_name: Mapped[str]
    # До регистрации студента в боте эти два поля остаются пустыми.
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    registered_at: Mapped[datetime | None]


class Lab(Base):
    __tablename__ = "labs"
    __table_args__ = (UniqueConstraint("group_id", "course_code", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    course_code: Mapped[str]
    number: Mapped[str]
    title: Mapped[str]
    deadline: Mapped[date]


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"))
    file_path: Mapped[str] = mapped_column(unique=True)
    submitted_at: Mapped[datetime]
    is_late: Mapped[bool]
    status: Mapped[str]


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("student_id", "course_code", "lecture_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    course_code: Mapped[str]
    lecture_date: Mapped[date]
    present: Mapped[bool]


class Broadcast(Base):
    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Пустая группа означает рассылку всем зарегистрированным студентам.
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id"))
    course_code: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    file_id: Mapped[str | None]
    scheduled_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]


class Delivery(Base):
    """Отдельная запись для каждого получателя рассылки."""

    __tablename__ = "deliveries"

    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id"), primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    status: Mapped[str] = mapped_column(default="pending")


class Course(Base):
    """Дополнительная дисциплина группы. Основная остаётся в groups."""
    __tablename__ = "courses"
    __table_args__ = (UniqueConstraint("group_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    code: Mapped[str]


class Review(Base):
    __tablename__ = "reviews"

    work_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), primary_key=True)
    result: Mapped[str]
    grade: Mapped[int | None]
    comment: Mapped[str]
    revision: Mapped[int]


class Reminder(Base):
    __tablename__ = "reminders"

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), primary_key=True)
    deadline: Mapped[date] = mapped_column(primary_key=True)


class Invitation(Base):
    __tablename__ = "invitations"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    expires: Mapped[datetime]
    user_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    name: Mapped[str | None]
    approved: Mapped[bool] = mapped_column(default=False)
