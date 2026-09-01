"""Seed deterministic records for the maintained TestSprite browser scenarios.

The CLI is intentionally restricted to a dedicated ``automail_e2e`` database.
It resets that database's public schema, so development and production data are
never touched.

Usage:
    AUTOMAIL_DATABASE_URL=postgresql+asyncpg://automail:automail@localhost:5432/automail_e2e \
    AUTOMAIL_MASTER_KEY=<test-key> .venv/bin/python scripts/seed_testsprite.py
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import app.db.models  # noqa: F401 - register every table before create_all
from app.core.clock import Clock, SystemClock
from app.core.config import get_settings
from app.core.crypto import email_hash, encrypt_str, get_fernet, get_pepper
from app.db.base import Base
from app.db.models import (
    Approval,
    AuditEvent,
    Campaign,
    CampaignContact,
    CandidateClaim,
    CandidateProfile,
    Contact,
    ConversationThread,
    DeadLetterItem,
    DeliveryEvent,
    DraftClaimReference,
    InboundMessage,
    Job,
    JurisdictionPolicy,
    MessageDraft,
    MessageTemplate,
    Outreach,
    RecoveryRun,
    SafetyControl,
    SendAttempt,
    SendingIdentity,
    SpreadsheetConnection,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SyncConflict,
    TemplateVersion,
    UserAccount,
)
from app.db.session import make_engine, make_session_factory
from app.domain.jurisdiction import JURISDICTION_DEFAULTS


def _id(number: int) -> uuid.UUID:
    return uuid.UUID(f"00000000-0000-4000-8000-{number:012d}")


@dataclass(frozen=True)
class TestSpriteFixture:
    batch_campaign_id: uuid.UUID = _id(20)
    audit_campaign_id: uuid.UUID = _id(21)
    review_campaign_id: uuid.UUID = _id(22)
    audit_outreach_id: uuid.UUID = _id(40)
    approve_draft_id: uuid.UUID = _id(50)
    reject_draft_id: uuid.UUID = _id(51)
    paused_thread_id: uuid.UUID = _id(60)
    dead_letter_id: uuid.UUID = _id(62)
    sync_conflict_id: uuid.UUID = _id(66)
    recovery_run_id: uuid.UUID = _id(67)


FIXTURE = TestSpriteFixture()

SUBJECT = "Exploring {{role_title}} roles at {{company_name}}"
BODY = (
    "Hi {{recipient_first_name}},\n\nI'm {{sender_name}}. {{claim_sentence}}\n\n"
    "--\n{{sender_name}}\n{{sender_address}}\n{{opt_out_line}}\n"
)


def _contact(
    *,
    number: int,
    user_id: uuid.UUID,
    email: str,
    name: str,
    title: str,
    fernet,
    pepper: bytes,
    clock: Clock,
) -> Contact:
    return Contact(
        id=_id(number),
        user_id=user_id,
        normalized_email_hash=email_hash(pepper, email),
        email_enc=encrypt_str(fernet, email),
        display_name=name,
        job_title=title,
        source_type="manual",
        source_reference="testsprite:e2e",
        source_collected_at=clock.now(),
        region="US",
        outreach_basis="legitimate_interest",
        validation={"syntax": "ok", "mx": "ok", "disposable": False},
        status="imported",
    )


def _draft(
    *,
    draft_id: uuid.UUID,
    outreach_id: uuid.UUID,
    subject: str,
    body: str,
    content_hash: str,
    fernet,
) -> MessageDraft:
    return MessageDraft(
        id=draft_id,
        outreach_id=outreach_id,
        subject_enc=encrypt_str(fernet, subject),
        body_enc=encrypt_str(fernet, body),
        content_hash=content_hash,
        qa_status="passed",
        origin="deterministic",
    )


async def seed_scenarios(
    session: AsyncSession, *, fernet, pepper: bytes, clock: Clock
) -> TestSpriteFixture:
    """Populate one empty schema with independent records for every blocked case."""
    if await session.scalar(select(UserAccount.id).limit(1)) is not None:
        raise RuntimeError("TestSprite fixtures require an empty dedicated database")

    user = UserAccount(
        id=_id(1),
        email_enc=encrypt_str(fernet, "owner@example.com"),
        email_hash=email_hash(pepper, "owner@example.com"),
        display_name="E2E Owner",
        role="owner",
    )
    session.add(user)
    await session.flush()
    identity = SendingIdentity(
        id=_id(2),
        user_id=user.id,
        email_enc=encrypt_str(fernet, "owner@example.com"),
        email_hash=email_hash(pepper, "owner@example.com"),
        display_name="E2E Owner",
        physical_postal_address_enc=encrypt_str(fernet, "1 Test Lane, Test City, TS 00001"),
        health="healthy",
    )
    profile = CandidateProfile(
        id=_id(3),
        user_id=user.id,
        full_name="E2E Owner",
        headline="AI Engineer",
    )
    session.add_all([identity, profile])
    await session.flush()
    verified_claim = CandidateClaim(
        id=_id(4),
        profile_id=profile.id,
        claim_text="Built a deterministic outreach safety pipeline.",
        claim_type="project",
        hard_gated=False,
        source="testsprite fixture",
        verified_by_user=True,
    )
    unverified_claim = CandidateClaim(
        id=_id(5),
        profile_id=profile.id,
        claim_text="Led an unverified migration project.",
        claim_type="achievement",
        hard_gated=False,
        source="testsprite fixture",
        verified_by_user=False,
    )
    template = MessageTemplate(id=_id(6), name="testsprite-initial-outreach")
    session.add(template)
    await session.flush()
    template_version = TemplateVersion(
        id=_id(7),
        template_id=template.id,
        version_no=1,
        subject_tpl=SUBJECT,
        body_tpl=BODY,
        lint_status="passed",
        active=True,
    )
    session.add_all([verified_claim, unverified_claim, template_version])
    session.add_all(JurisdictionPolicy(**row) for row in JURISDICTION_DEFAULTS)
    await session.flush()

    contacts = [
        _contact(
            number=10,
            user_id=user.id,
            email="batch.alice@example.com",
            name="Batch Alice",
            title="Recruiter",
            fernet=fernet,
            pepper=pepper,
            clock=clock,
        ),
        _contact(
            number=11,
            user_id=user.id,
            email="batch.bob@example.com",
            name="Batch Bob",
            title="Talent Partner",
            fernet=fernet,
            pepper=pepper,
            clock=clock,
        ),
        _contact(
            number=12,
            user_id=user.id,
            email="audit.alex@example.com",
            name="Audit Alex",
            title="Hiring Manager",
            fernet=fernet,
            pepper=pepper,
            clock=clock,
        ),
        _contact(
            number=13,
            user_id=user.id,
            email="approve.avery@example.com",
            name="Approve Avery",
            title="Technical Recruiter",
            fernet=fernet,
            pepper=pepper,
            clock=clock,
        ),
        _contact(
            number=14,
            user_id=user.id,
            email="reject.riley@example.com",
            name="Reject Riley",
            title="Recruiting Lead",
            fernet=fernet,
            pepper=pepper,
            clock=clock,
        ),
    ]
    session.add_all(contacts)
    await session.flush()

    batch_campaign = Campaign(
        id=FIXTURE.batch_campaign_id,
        name="E2E Sealed Batch Campaign",
        state="DRAFT",
        template_version_id=template_version.id,
        sending_identity_id=identity.id,
    )
    audit_campaign = Campaign(
        id=FIXTURE.audit_campaign_id,
        name="E2E Outreach Audit Campaign",
        state="RUNNING",
        template_version_id=template_version.id,
        sending_identity_id=identity.id,
    )
    review_campaign = Campaign(
        id=FIXTURE.review_campaign_id,
        name="E2E Draft Review Campaign",
        state="RUNNING",
        template_version_id=template_version.id,
        sending_identity_id=identity.id,
    )
    session.add_all([batch_campaign, audit_campaign, review_campaign])
    await session.flush()

    members = [
        CampaignContact(id=_id(30), campaign_id=batch_campaign.id, contact_id=contacts[0].id),
        CampaignContact(id=_id(31), campaign_id=batch_campaign.id, contact_id=contacts[1].id),
        CampaignContact(
            id=_id(32),
            campaign_id=audit_campaign.id,
            contact_id=contacts[2].id,
            eligibility="eligible",
        ),
        CampaignContact(
            id=_id(33),
            campaign_id=review_campaign.id,
            contact_id=contacts[3].id,
            eligibility="eligible",
        ),
        CampaignContact(
            id=_id(34),
            campaign_id=review_campaign.id,
            contact_id=contacts[4].id,
            eligibility="eligible",
        ),
    ]
    session.add_all(members)
    await session.flush()

    audit_outreach = Outreach(
        id=FIXTURE.audit_outreach_id,
        campaign_contact_id=members[2].id,
        state="PROVIDER_ACCEPTED",
        rfc_message_id="<testsprite-audit@example.com>",
        provider_message_id="provider-testsprite-audit",
        thread_id="thread-testsprite-audit",
    )
    approve_outreach = Outreach(
        id=_id(41),
        campaign_contact_id=members[3].id,
        state="READY_FOR_REVIEW",
        rfc_message_id="<testsprite-approve@example.com>",
    )
    reject_outreach = Outreach(
        id=_id(42),
        campaign_contact_id=members[4].id,
        state="READY_FOR_REVIEW",
        rfc_message_id="<testsprite-reject@example.com>",
    )
    session.add_all([audit_outreach, approve_outreach, reject_outreach])
    await session.flush()

    audit_draft = _draft(
        draft_id=_id(49),
        outreach_id=audit_outreach.id,
        subject="E2E Approved Audit Draft",
        body="Approved audit fixture body.",
        content_hash="a" * 64,
        fernet=fernet,
    )
    approve_draft = _draft(
        draft_id=FIXTURE.approve_draft_id,
        outreach_id=approve_outreach.id,
        subject="E2E Approve Draft",
        body="Approve this deterministic fixture.",
        content_hash="b" * 64,
        fernet=fernet,
    )
    reject_draft = _draft(
        draft_id=FIXTURE.reject_draft_id,
        outreach_id=reject_outreach.id,
        subject="E2E Reject Draft",
        body="Reject this deterministic fixture with a reason.",
        content_hash="c" * 64,
        fernet=fernet,
    )
    session.add_all([audit_draft, approve_draft, reject_draft])
    await session.flush()
    session.add_all(
        [
            DraftClaimReference(draft_id=audit_draft.id, claim_id=verified_claim.id),
            DraftClaimReference(draft_id=approve_draft.id, claim_id=verified_claim.id),
            DraftClaimReference(draft_id=reject_draft.id, claim_id=verified_claim.id),
        ]
    )
    session.add(
        Approval(
            id=_id(52),
            draft_id=audit_draft.id,
            content_hash=audit_draft.content_hash,
            decision="approved",
            decided_by="user:e2e-reviewer",
            expires_at=clock.now() + timedelta(days=14),
            note="TestSprite approval evidence",
        )
    )
    session.add(
        SendAttempt(
            id=_id(53),
            outreach_id=audit_outreach.id,
            stage="initial",
            idempotency_key="testsprite:audit:initial",
            gate_snapshot={"policy": "passed"},
            provider_request_id="testsprite-provider-request",
            result="accepted",
        )
    )
    session.add(
        DeliveryEvent(
            id=_id(54),
            outreach_id=audit_outreach.id,
            kind="provider_accepted",
            provider="fake",
            external_key="testsprite-provider-event",
            raw_ref="provider-event:testsprite",
            occurred_at=clock.now(),
        )
    )
    session.add_all(
        [
            AuditEvent(
                id=_id(55),
                actor="user:e2e-reviewer",
                action="draft.approved",
                entity_type="message_draft",
                entity_id=audit_draft.id,
                correlation={"outreach_id": str(audit_outreach.id)},
                detail={"content_hash": audit_draft.content_hash},
            ),
            AuditEvent(
                id=_id(56),
                actor="system:provider",
                action="send.provider_accepted",
                entity_type="outreach",
                entity_id=audit_outreach.id,
                correlation={"outreach_id": str(audit_outreach.id)},
                detail={"provider": "fake"},
            ),
        ]
    )

    paused_thread = ConversationThread(
        id=FIXTURE.paused_thread_id,
        outreach_id=audit_outreach.id,
        provider_thread_id="testsprite-paused-thread",
        state="paused_review",
    )
    session.add(paused_thread)
    await session.flush()
    session.add(
        InboundMessage(
            id=_id(61),
            provider_message_id="testsprite-inbound-message",
            thread_id="testsprite-paused-thread",
            outreach_id=audit_outreach.id,
            conversation_thread_id=paused_thread.id,
            from_hash="d" * 64,
            classification="ambiguous",
            classification_confidence=0.5,
            classification_rationale="deterministic browser fixture",
            received_at=clock.now(),
        )
    )

    dead_job = Job(
        id=_id(63),
        queue="send",
        payload={"outreach_id": str(audit_outreach.id)},
        status="dead",
        attempts=5,
        max_attempts=5,
        last_error_code="testsprite_policy_block",
        idempotency_key="testsprite:dead-job",
        run_at=clock.now(),
        visible_at=clock.now(),
    )
    session.add(dead_job)
    await session.flush()
    session.add(
        DeadLetterItem(
            id=FIXTURE.dead_letter_id,
            job_id=dead_job.id,
            entity_id=audit_outreach.id,
            queue="send",
            attempts=5,
            error_class="testsprite_policy_block",
            redacted_detail="Deterministic replay fixture",
            first_failed_at=clock.now(),
            last_failed_at=clock.now(),
            suggested_action="Replay after reviewing policy",
            state="open",
        )
    )

    sheet_connection = SpreadsheetConnection(
        id=_id(64), user_id=user.id, provider="google_sheets", status="valid"
    )
    session.add(sheet_connection)
    await session.flush()
    sheet_document = SpreadsheetDocument(
        id=_id(65),
        user_id=user.id,
        connection_id=sheet_connection.id,
        external_id="testsprite-sheet-fixture",
        title="E2E Recruiter Tracker",
        sheet_tab="Sheet1",
        header_map={"email": "A", "name": "B"},
        direction_matrix={"email": "revalidate", "name": "sheet_owned"},
    )
    session.add(sheet_document)
    await session.flush()
    sheet_mapping = SpreadsheetRowMapping(
        id=_id(68),
        document_id=sheet_document.id,
        external_row_id="row-testsprite-1",
        contact_id=contacts[2].id,
        outreach_id=audit_outreach.id,
        state="pending_revalidation",
    )
    session.add(sheet_mapping)
    await session.flush()
    session.add(
        SyncConflict(
            id=FIXTURE.sync_conflict_id,
            document_id=sheet_document.id,
            row_mapping_id=sheet_mapping.id,
            field="email",
            sheet_value="audit.updated@example.com",
            platform_value="audit.alex@example.com",
        )
    )

    session.add(
        RecoveryRun(
            id=FIXTURE.recovery_run_id,
            source_archive="testsprite-e2e-backup.sql.gz.enc",
            state="pending",
            # The restore halt is established before the browser workflow
            # starts, matching recovery_service.begin()'s first checklist step.
            steps=[
                {
                    "step": "global_halt",
                    "at": clock.now().isoformat(),
                    "reason": "global halt on restore",
                }
            ],
            started_by="system:testsprite",
            notes="Deterministic recovery fixture",
        )
    )
    session.add(
        SafetyControl(
            id=_id(69),
            scope="global",
            halted=True,
            reason=f"db_restore:{FIXTURE.recovery_run_id}",
            set_by="system:restore",
        )
    )

    await session.flush()
    return FIXTURE


async def _reset_and_seed() -> None:
    settings = get_settings()
    database_url = make_url(settings.database_url)
    if database_url.database != "automail_e2e" or database_url.host not in {
        "127.0.0.1",
        "localhost",
    }:
        raise RuntimeError(
            "Refusing to reset database: AUTOMAIL_DATABASE_URL must target local automail_e2e"
        )
    admin_engine = create_async_engine(
        database_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    async with admin_engine.connect() as connection:
        exists = await connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = 'automail_e2e'")
        )
        if exists is None:
            await connection.execute(text("CREATE DATABASE automail_e2e"))
    await admin_engine.dispose()

    engine = make_engine(settings)
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
        await connection.run_sync(Base.metadata.create_all)
    factory = make_session_factory(engine)
    async with factory() as session:
        await seed_scenarios(
            session,
            fernet=get_fernet(env=settings.env),
            pepper=get_pepper(env=settings.env),
            clock=SystemClock(),
        )
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_reset_and_seed())
