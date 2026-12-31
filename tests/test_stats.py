from datetime import date

import pytest

from bot.services.stats import split_stats, student_stats
from scripts.create_examples import create_examples


@pytest.mark.asyncio
async def test_stats_for_one_student(send, tmp_path, sessions):
    assert "/register" in (await send("/stats")).text
    create_examples(tmp_path)
    await send("/students", user=77)
    await send(user=77, document=tmp_path / "students.xlsx")
    await send("/register")
    await send("09-615")
    await send("Иванов Иван Иванович")
    assert "нет заданий" in (await send("/stats")).text
    await send("/labs", user=77)
    await send(user=77, document=tmp_path / "labs_deadlines.csv")
    assert "0 из 3" in (await send("/stats")).text
    for _ in range(2):
        await send(document=tmp_path / "PY_lab01_Ivanov_09-615.zip")
    text = (await send("/stats")).text
    assert "1 из 3" in text and "попыток 2" in text
    assert "в срок" in text and "не сдано" in text
    async with sessions() as session:
        lines = await student_stats(session, 42, date(2027, 2, 16))
        assert lines[3].startswith("01.03.2027 — lab03")
        assert "срок прошёл" in lines[-2]
    await send("/register", user=43)
    await send("09-615", user=43)
    await send("Петров Олег Игоревич", user=43)
    text = (await send("/stats", user=43)).text
    assert "0 из 3" in text and "Иванов" not in text


def test_split_long_stats():
    rows = [f"lab{i} " + "А" * 150 for i in range(60)]
    parts = list(split_stats(rows))
    assert len(parts) > 1 and all(len(part) < 4096 for part in parts)
    assert "\n".join(parts).splitlines() == rows
