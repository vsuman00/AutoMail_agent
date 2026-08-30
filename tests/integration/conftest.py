"""Integration fixtures: real Postgres (Docker), per-test schema reset, base seed."""

import asyncio
import os
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.models  # noqa: F401 — register all models
from app.core.clock import FrozenClock
from app.core.config import Settings
from app.core.crypto import email_hash, encrypt_str, generate_master_key, get_fernet, hmac_pepper
from app.db.base import Base
from app.db.models import (
    CandidateClaim,
    CandidateProfile,
    JurisdictionPolicy,
    MessageTemplate,
    SendingIdentity,
    TemplateVersion,
    UserAccount,
)
from app.domain.jurisdiction import JURISDICTION_DEFAULTS
from app.domain.mx import MxResult
from app.domain.templates import lint_template

TEST_URL = os.environ.get(
    "AUTOMAIL_TEST_DATABASE_URL",
    "postgresql+asyncpg://automail:automail@localhost:5432/automail_test",
)


def _db_available() -> bool:
    async def probe() -> None:
        engine = create_async_engine(TEST_URL)
        async with engine.connect():
            pass
        await engine.dispose()

    try:
        asyncio.run(probe())
        return True
    except Exception:
        return False


DB_AVAILABLE = _db_available()
requires_db = pytest.mark.skipif(not DB_AVAILABLE, reason="test database not reachable")

SEED_SUBJECT = "Exploring {{role_title}} roles at {{company_name}}"
SEED_BODY = (
    "Hi {{recipient_first_name}},\n\nI'm {{sender_name}}. {{claim_sentence}}\n\n"
    "--\n{{sender_name}}\n{{sender_address}}\n{{opt_out_line}}\n"
)


class FakeMx:
    """Deterministic MX for tests — everything resolves."""

    def check(self, domain: str) -> MxResult:
        return MxResult("ok", ("mx.test",))


@pytest.fixture
def master_key(monkeypatch: pytest.MonkeyPatch) -> str:
    key = generate_master_key()
    monkeypatch.setenv("AUTOMAIL_MASTER_KEY", key)
    monkeypatch.setattr("app.core.crypto._key_from_keyring", lambda: None)
    return key


@pytest.fixture
def fernet(master_key: str):
    return get_fernet(env="dev")


@pytest.fixture
def pepper(master_key: str) -> bytes:
    return hmac_pepper(master_key.encode())


@pytest.fixture
def settings() -> Settings:
    return Settings(env="dev", llm_mode="off")


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(datetime(2026, 8, 14, 9, 0, tzinfo=UTC))


@pytest.fixture
async def db_factory(master_key: str):
    engine = create_async_engine(TEST_URL)
    async with engine.begin() as conn:
        # Migration tests leave database-level workspace FKs that may not be
        # represented by the current ORM metadata. Drop the isolated test
        # schema with CASCADE so fixture cleanup cannot depend on drop ordering.
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.fixture
async def db(db_factory):
    async with db_factory() as session:
        yield session


@pytest.fixture
async def base(db, fernet, pepper, clock) -> SimpleNamespace:
    """Owner + identity (with postal address) + profile + verified claim +
    linted active template v1 + jurisdiction matrix. The common precondition."""
    user = UserAccount(
        email_enc=encrypt_str(fernet, "owner@x.com"),
        email_hash=email_hash(pepper, "owner@x.com"),
        display_name="Owner",
        role="owner",
    )
    db.add(user)
    await db.flush()
    identity = SendingIdentity(
        user_id=user.id,
        email_enc=encrypt_str(fernet, "owner@x.com"),
        email_hash=email_hash(pepper, "owner@x.com"),
        display_name="Owner",
        physical_postal_address_enc=encrypt_str(fernet, "1 Main St, City, ST 12345"),
    )
    db.add(identity)
    profile = CandidateProfile(user_id=user.id, full_name="Owner", headline="AI Engineer Intern")
    db.add(profile)
    await db.flush()
    claim = CandidateClaim(
        profile_id=profile.id,
        claim_text="Built a RAG pipeline during my AI engineering internship.",
        claim_type="project",
        hard_gated=False,
        source="user-approved resume",
        verified_by_user=True,
    )
    db.add(claim)
    template = MessageTemplate(name="initial-outreach")
    db.add(template)
    await db.flush()
    assert lint_template(SEED_SUBJECT, SEED_BODY).ok
    tv = TemplateVersion(
        template_id=template.id,
        version_no=1,
        subject_tpl=SEED_SUBJECT,
        body_tpl=SEED_BODY,
        lint_status="passed",
        active=True,
    )
    db.add(tv)
    for row in JURISDICTION_DEFAULTS:
        db.add(JurisdictionPolicy(**row))
    await db.commit()
    return SimpleNamespace(
        user=user,
        identity=identity,
        profile=profile,
        claim=claim,
        template=template,
        tv=tv,
        clock=clock,
    )
