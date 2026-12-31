import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from bot.db.database import create_engine, create_tables


@pytest_asyncio.fixture
async def sessions(tmp_path):
    engine = create_engine(tmp_path / "data/bot.sqlite3")
    try:
        await create_tables(engine)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
