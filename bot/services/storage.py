import asyncio
import stat
import zlib
from datetime import datetime
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED

from bot.db import repository
from bot.services.parser import WorkError, WorkName

MB = 1024 * 1024
LINK_LIMIT = 20 * MB


def check_zip(data: bytes, limit: int):
    if len(data) > limit:
        raise WorkError(f"Файл превышает лимит {limit // MB} МБ.")
    if not data.startswith(b"PK\x03\x04"):
        raise WorkError("Пришлите непустой ZIP-архив.")

    try:
        with ZipFile(BytesIO(data)) as archive:
            items = archive.infolist()
            if len(items) > 4000 or sum(item.file_size for item in items) > 150 * MB:
                raise WorkError("В ZIP больше 4000 записей или более 150 МБ после распаковки.")
            if not any(not item.is_dir() for item in items):
                raise WorkError("В архиве нет файлов.")

            for item in items:
                path = PurePosixPath(item.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts or ":" in item.filename:
                    raise WorkError("Внутри архива есть недопустимый путь.")
                if stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1:
                    raise WorkError("Уберите из ZIP символические ссылки и шифрование.")
                if item.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise WorkError("Пересоздайте ZIP с обычным сжатием Deflate.")

            # Читаем файлы для проверки CRC, содержимое на диск не извлекаем.
            if archive.testzip() is not None:
                raise WorkError("В ZIP повреждён один из файлов.")
    except (BadZipFile, RuntimeError, EOFError, OSError, zlib.error, UnicodeError) as error:
        raise WorkError("Не удалось прочитать ZIP. Создайте архив заново.") from error


def save_zip(root: Path, name: WorkName, submitted_at: datetime, data: bytes) -> Path:
    folder = Path(name.group) / name.course / name.number
    if not (root / folder).resolve().is_relative_to(root.resolve()):
        raise WorkError("Не удалось определить папку для работы.")
    (root / folder).mkdir(parents=True, exist_ok=True)
    stem = f"{name.surname}_{submitted_at:%Y-%m-%d_%H-%M}"

    # Две попытки в одну минуту должны храниться отдельно.
    attempt = 1
    while True:
        suffix = "" if attempt == 1 else f"_{attempt}"
        path = folder / f"{stem}{suffix}.zip"
        try:
            file = (root / path).open("xb")
        except FileExistsError:
            attempt += 1
            continue
        try:
            with file:
                file.write(data)
        except OSError:
            (root / path).unlink(missing_ok=True)
            raise
        return path


async def save_work(sessions, root, student_id, lab, name, submitted_at, data, limit):
    await asyncio.to_thread(check_zip, data, limit)
    path = await asyncio.to_thread(save_zip, root, name, submitted_at, data)
    try:
        async with sessions.begin() as session:
            work = repository.add_submission(session, student_id, lab, path.as_posix(), submitted_at)
    except Exception:
        # При откате транзакции удаляем только файл этой попытки.
        (root / path).unlink(missing_ok=True)
        raise
    return work
