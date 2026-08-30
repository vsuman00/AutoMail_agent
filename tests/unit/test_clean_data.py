import pytest

from app.core.config import Settings
from scripts.clean_data import CLEANUP_CONFIRMATION, cleanup_target


def test_cleanup_target_accepts_only_confirmed_local_dev_database() -> None:
    target = cleanup_target(
        Settings(
            env="staging",
            database_url="postgresql+asyncpg://user:secret@localhost:5432/automail_dev",
            api_token="token",
            staging_allowlist=["test@example.com"],
        ),
        CLEANUP_CONFIRMATION,
    )
    assert target == "staging localhost:5432/automail_dev"


@pytest.mark.parametrize(
    ("settings", "confirmation", "message"),
    [
        (Settings(), "", "confirmation"),
        (
            Settings(
                env="prod",
                database_url="postgresql+asyncpg://user:secret@localhost/automail_dev",
            ),
            CLEANUP_CONFIRMATION,
            "production",
        ),
        (
            Settings(database_url="postgresql+asyncpg://user:secret@db.internal/automail_dev"),
            CLEANUP_CONFIRMATION,
            "local host",
        ),
        (
            Settings(database_url="postgresql+asyncpg://user:secret@localhost/automail"),
            CLEANUP_CONFIRMATION,
            "automail_dev",
        ),
    ],
)
def test_cleanup_target_rejects_unsafe_targets(
    settings: Settings, confirmation: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        cleanup_target(settings, confirmation)
