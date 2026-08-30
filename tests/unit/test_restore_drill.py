import pytest

from scripts.restore_drill import DRILL_DB_PREFIX, _scratch_database_url


def test_restore_drill_uses_a_distinct_scratch_database() -> None:
    source = "postgresql+asyncpg://automail:automail@localhost:5432/automail_dev"

    scratch = _scratch_database_url(source)

    assert scratch.startswith(
        f"postgresql+asyncpg://automail:automail@localhost:5432/{DRILL_DB_PREFIX}"
    )
    assert scratch != source


def test_restore_drill_refuses_configured_scratch_database() -> None:
    source = f"postgresql+asyncpg://automail:automail@localhost:5432/{DRILL_DB_PREFIX}existing"

    with pytest.raises(RuntimeError, match="configured database"):
        _scratch_database_url(source)


def test_restore_drill_requires_a_database_url() -> None:
    with pytest.raises(RuntimeError, match="database URL"):
        _scratch_database_url("postgresql+asyncpg://automail:automail@localhost:5432/")
