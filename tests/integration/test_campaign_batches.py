"""Explicit campaign batches (Phase 3; DATA_MODEL §3/§10.6).

Gate 3 invariant: the explicit selected count equals the immutable batch
membership — selection is never implicit and never expands to all contacts.
"""

import uuid

import pytest
from sqlalchemy import select

from app.db.models import CampaignBatch, CampaignBatchContact, Contact
from app.services import campaign_service
from tests.integration.conftest import requires_db
from tests.integration.helpers import import_csv

pytestmark = [requires_db, pytest.mark.integration]


async def test_batch_membership_equals_explicit_selection(db, base, fernet, pepper) -> None:
    await import_csv(db, base, fernet, pepper, base.clock)
    contacts = (await db.scalars(select(Contact).order_by(Contact.display_name))).all()
    assert len(contacts) == 2

    selected = [contacts[0].id]  # operator picks ONE of two — never "all"
    campaign = await campaign_service.create_campaign(
        db,
        name="batched",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[c.id for c in contacts],
        actor="user:owner",
    )
    batch = await campaign_service.create_batch(
        db, campaign=campaign, contact_ids=selected, actor="user:owner"
    )
    await db.commit()

    members = (
        await db.scalars(
            select(CampaignBatchContact.contact_id).where(CampaignBatchContact.batch_id == batch.id)
        )
    ).all()
    assert sorted(members) == sorted(selected)  # exactly the explicit selection
    assert batch.state == "sealed"
    assert batch.batch_no == 1
    assert batch.policy_snapshot["selected_count"] == 1


async def test_batch_rejects_non_members_and_empty_selection(db, base, fernet, pepper) -> None:
    await import_csv(db, base, fernet, pepper, base.clock)
    contacts = (await db.scalars(select(Contact))).all()
    campaign = await campaign_service.create_campaign(
        db,
        name="strict",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[contacts[0].id],  # campaign has ONE member
        actor="user:owner",
    )

    # Selecting a contact outside the campaign is rejected — no implicit add.
    with pytest.raises(campaign_service.CampaignError, match="not campaign members"):
        await campaign_service.create_batch(
            db, campaign=campaign, contact_ids=[uuid.uuid4()], actor="user:owner"
        )

    with pytest.raises(campaign_service.CampaignError, match="non-empty"):
        await campaign_service.create_batch(
            db, campaign=campaign, contact_ids=[], actor="user:owner"
        )


async def test_attachment_mode_requires_reviewed_resume(db, base, fernet, pepper) -> None:
    await import_csv(db, base, fernet, pepper, base.clock)
    contacts = (await db.scalars(select(Contact))).all()
    campaign = await campaign_service.create_campaign(
        db,
        name="attach",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[c.id for c in contacts],
        actor="user:owner",
    )

    with pytest.raises(campaign_service.CampaignError, match="reviewed resume_version_id"):
        await campaign_service.create_batch(
            db,
            campaign=campaign,
            contact_ids=[contacts[0].id],
            actor="user:owner",
            attachment_mode="attachment",
        )


async def test_batch_numbers_increment_per_campaign(db, base, fernet, pepper) -> None:
    await import_csv(db, base, fernet, pepper, base.clock)
    contacts = (await db.scalars(select(Contact))).all()
    campaign = await campaign_service.create_campaign(
        db,
        name="numbering",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[c.id for c in contacts],
        actor="user:owner",
    )
    b1 = await campaign_service.create_batch(
        db, campaign=campaign, contact_ids=[contacts[0].id], actor="user:owner"
    )
    b2 = await campaign_service.create_batch(
        db, campaign=campaign, contact_ids=[contacts[1].id], actor="user:owner"
    )
    await db.commit()

    rows = (
        await db.scalars(
            select(CampaignBatch)
            .where(CampaignBatch.campaign_id == campaign.id)
            .order_by(CampaignBatch.batch_no)
        )
    ).all()
    assert [b.batch_no for b in rows] == [1, 2]
    assert b1.id != b2.id
