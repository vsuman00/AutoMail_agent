"""Gate-0 migration test — runs when AUTOMAIL_TEST_DATABASE_URL points at the
Docker test database (make db-up). CI always provides it; locally it skips if
the database is not running.
"""

import asyncio
import os
import uuid

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command

TEST_URL = os.environ.get("AUTOMAIL_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_URL, reason="AUTOMAIL_TEST_DATABASE_URL not set")

INSERT_SQL = text(
    "INSERT INTO user_account (id, email_enc, email_hash, display_name, role, tz) "
    "VALUES (:id, :enc, :h, 'Owner', 'owner', 'UTC')"
)


def test_migration_up_down_up_and_uniqueness(monkeypatch: pytest.MonkeyPatch) -> None:
    assert TEST_URL
    monkeypatch.setenv("AUTOMAIL_DATABASE_URL", TEST_URL)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_URL)

    # hermetic: integration fixtures manage the same DB via create_all/drop_all,
    # so drop everything including alembic_version before replaying migrations
    async def _reset() -> None:
        engine = create_async_engine(TEST_URL)
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(_reset())

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    async def _check_unique() -> None:
        engine = create_async_engine(TEST_URL)
        async with engine.begin() as conn:
            await conn.execute(INSERT_SQL, {"id": uuid.uuid4(), "enc": "enc", "h": "a" * 64})
        with pytest.raises(IntegrityError):
            async with engine.begin() as conn:
                await conn.execute(INSERT_SQL, {"id": uuid.uuid4(), "enc": "x", "h": "a" * 64})
        async with engine.begin() as conn:
            rows = (await conn.execute(text("SELECT count(*) FROM user_account"))).scalar_one()
        await engine.dispose()
        assert rows == 1

    asyncio.run(_check_unique())
