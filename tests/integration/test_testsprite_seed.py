"""Deterministic browser-test fixtures for the TestSprite report scenarios."""

import pytest
from sqlalchemy import func, select

from app.db.models import (
    Approval,
    Campaign,
    ConversationThread,
    DeadLetterItem,
    DeliveryEvent,
    MessageDraft,
    Outreach,
    RecoveryRun,
    SpreadsheetDocument,
    SyncConflict,
)
from scripts.seed_testsprite import seed_scenarios
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]


async def test_seed_scenarios_materializes_every_report_prerequisite(
    db, fernet, pepper, clock
) -> None:
    fixture = await seed_scenarios(db, fernet=fernet, pepper=pepper, clock=clock)
    await db.commit()

    assert await db.get(Campaign, fixture.batch_campaign_id) is not None
    assert await db.get(Campaign, fixture.audit_campaign_id) is not None
    assert await db.get(Outreach, fixture.audit_outreach_id) is not None
    assert await db.get(MessageDraft, fixture.approve_draft_id) is not None
    assert await db.get(MessageDraft, fixture.reject_draft_id) is not None
    assert await db.get(ConversationThread, fixture.paused_thread_id) is not None
    assert await db.get(DeadLetterItem, fixture.dead_letter_id) is not None
    assert await db.get(SyncConflict, fixture.sync_conflict_id) is not None
    assert await db.get(RecoveryRun, fixture.recovery_run_id) is not None

    assert await db.scalar(select(func.count()).select_from(Approval)) == 1
    assert await db.scalar(select(func.count()).select_from(DeliveryEvent)) == 1
    assert await db.scalar(select(func.count()).select_from(SpreadsheetDocument)) == 1
