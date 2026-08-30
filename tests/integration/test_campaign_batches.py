"""Explicit campaign batches (Phase 3; DATA_MODEL §3/§10.6).

Gate 3 invariant: the explicit selected count equals the immutable batch
membership — selection is never implicit and never expands to all contacts.
"""

import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.api.routes.api_v1_campaigns import CampaignCreateBody
from app.core.config import Settings
from app.core.crypto import encrypt_str
from app.db.models import (
    CampaignBatch,
    CampaignBatchContact,
    Contact,
    Job,
    MessageDraft,
    Outreach,
    ResumeAsset,
    ResumeVersion,
)
from app.providers.base import provider_capabilities_for_kind
from app.providers.fake import FakeProvider
from app.services import (
    approval_service,
    campaign_preparation_service,
    campaign_service,
    drafting_service,
    operation_service,
    resume_service,
    send_orchestrator,
    tenancy,
)
from app.workers.handlers import build_handler
from app.workers.runner import run_once
from tests.integration.conftest import requires_db
from tests.integration.helpers import import_csv

pytestmark = [requires_db, pytest.mark.integration]

PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF"


def test_campaign_creation_contract_requires_explicit_contacts() -> None:
    with pytest.raises(ValidationError):
        CampaignCreateBody(
            name="missing selection",
            template_version_id=uuid.uuid4(),
            sending_identity_id=uuid.uuid4(),
        )


async def test_campaign_rejects_sender_that_is_not_ready(db, base) -> None:
    base.identity.health = "auth_failed"
    await db.commit()
    with pytest.raises(campaign_service.CampaignError, match="sending_identity_not_ready"):
        await campaign_service.create_campaign(
            db,
            name="blocked-sender",
            template_version_id=base.tv.id,
            sending_identity_id=base.identity.id,
            contact_ids=[uuid.uuid4()],
            actor="user:owner",
        )


async def test_resume_is_encrypted_reviewed_and_hash_bound(db, base, fernet) -> None:
    version = await resume_service.upload_resume(
        db,
        user_id=base.user.id,
        filename="resume.pdf",
        content=PDF_BYTES,
        content_type="application/pdf",
        label="v1",
        max_bytes=1024,
        fernet=fernet,
    )
    asset = await db.get(ResumeAsset, version.asset_id)
    assert asset is not None and asset.blob_enc is not None and asset.blob_enc != PDF_BYTES.decode()
    assert version.is_approved is False
    await resume_service.record_scan_result(
        db,
        asset_id=version.asset_id,
        result=resume_service.ScanResult(
            outcome="clean",
            content_sha256=asset.sha256,
            scanner_name="test-scanner",
            scanner_version="1.0",
            policy_version="test-pdf-v1",
        ),
    )
    await resume_service.approve_resume(db, version=version, fernet=fernet)
    _, _, restored = await resume_service.verify_reviewed_resume(
        db, version_id=version.id, fernet=fernet
    )
    assert restored == PDF_BYTES

    asset.sha256 = "0" * 64
    with pytest.raises(resume_service.ResumeError, match="hash_mismatch"):
        await resume_service.verify_reviewed_resume(db, version_id=version.id, fernet=fernet)


async def test_approved_pdf_is_delivered_as_the_exact_provider_attachment(
    db, base, fernet, pepper, clock
) -> None:
    await import_csv(db, base, fernet, pepper, clock)
    contact = (await db.scalars(select(Contact))).first()
    assert contact is not None
    campaign = await campaign_service.create_campaign(
        db,
        name="pdf-send",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[contact.id],
        actor="user:owner",
    )
    version = await resume_service.upload_resume(
        db,
        user_id=base.user.id,
        filename="resume.pdf",
        content=PDF_BYTES,
        content_type="application/pdf",
        label="v1",
        max_bytes=1024,
        fernet=fernet,
    )
    asset = await db.get(ResumeAsset, version.asset_id)
    assert asset is not None
    await resume_service.record_scan_result(
        db,
        asset_id=version.asset_id,
        result=resume_service.ScanResult(
            outcome="clean",
            content_sha256=asset.sha256,
            scanner_name="test-scanner",
            scanner_version="1.0",
            policy_version="test-pdf-v1",
        ),
    )
    await resume_service.approve_resume(db, version=version, fernet=fernet)
    batch = await campaign_service.create_batch(
        db,
        campaign=campaign,
        contact_ids=[contact.id],
        actor="user:owner",
        attachment_mode="attachment",
        resume_version_id=version.id,
    )
    await campaign_service.run_eligibility(db, campaign=campaign, actor="user:owner", clock=clock)
    await campaign_service.approve_campaign(
        db,
        campaign=campaign,
        identity=base.identity,
        actor="user:owner",
        clock=clock,
        provider_capabilities=provider_capabilities_for_kind("fake"),
    )
    outreaches = await campaign_service.start_campaign(
        db, campaign=campaign, identity=base.identity, batch=batch, actor="user:owner"
    )
    outreach = outreaches[0]
    draft = await drafting_service.generate_draft(
        db,
        outreach=outreach,
        campaign=campaign,
        contact=contact,
        company_name="Acme Corp",
        identity=base.identity,
        profile=base.profile,
        claims=[base.claim],
        template_version=base.tv,
        fernet=fernet,
        clock=clock,
        actor="user:owner",
    )
    assert draft.attachment_mode == "attachment"
    assert draft.attachment_sha256 == asset.sha256
    await approval_service.decide(
        db,
        draft=draft,
        outreach=outreach,
        decision="approved",
        decided_by="user:owner",
        clock=clock,
    )
    await campaign_service.enqueue_approved(
        db, campaign=campaign, batch=batch, actor="user:owner", clock=clock
    )
    await db.commit()
    provider = FakeProvider()
    attempt = await send_orchestrator.execute_send(
        db, outreach_id=outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    assert attempt.result == "accepted"
    attachment = provider.calls[0].attachment
    assert attachment is not None
    assert attachment.content == PDF_BYTES
    assert attachment.sha256 == asset.sha256


async def test_campaign_service_rejects_empty_selection(db, base) -> None:
    with pytest.raises(campaign_service.CampaignError, match="explicit non-empty"):
        await campaign_service.create_campaign(
            db,
            name="empty",
            template_version_id=base.tv.id,
            sending_identity_id=base.identity.id,
            contact_ids=[],
            actor="user:owner",
        )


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


async def test_sealed_batch_limits_start_and_enqueue(db, base, fernet, pepper, clock) -> None:
    await import_csv(db, base, fernet, pepper, clock)
    contacts = (await db.scalars(select(Contact).order_by(Contact.display_name))).all()
    campaign = await campaign_service.create_campaign(
        db,
        name="bounded-send",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[contact.id for contact in contacts],
        actor="user:owner",
    )
    batch = await campaign_service.create_batch(
        db, campaign=campaign, contact_ids=[contacts[0].id], actor="user:owner"
    )
    await campaign_service.run_eligibility(db, campaign=campaign, actor="user:owner", clock=clock)
    await campaign_service.approve_campaign(
        db, campaign=campaign, identity=base.identity, actor="user:owner", clock=clock
    )

    outreaches = await campaign_service.start_campaign(
        db, campaign=campaign, identity=base.identity, batch=batch, actor="user:owner"
    )
    assert len(outreaches) == 1
    selected_member = await db.scalar(
        select(CampaignBatchContact).where(CampaignBatchContact.batch_id == batch.id)
    )
    assert selected_member is not None
    assert outreaches[0].campaign_contact_id == selected_member.campaign_contact_id

    outreaches[0].state = "APPROVED"
    enqueued = await campaign_service.enqueue_approved(
        db, campaign=campaign, batch=batch, actor="user:owner", clock=clock
    )
    await db.commit()

    assert enqueued == 1
    jobs = (await db.scalars(select(Job).where(Job.queue == "send"))).all()
    assert len(jobs) == 1
    assert jobs[0].payload["batch_id"] == str(batch.id)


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


async def test_unsupported_attachment_mode_fails_before_campaign_approval(
    db, base, fernet, pepper, clock
) -> None:
    await import_csv(db, base, fernet, pepper, clock)
    contacts = (await db.scalars(select(Contact))).all()
    campaign = await campaign_service.create_campaign(
        db,
        name="unsupported-attach",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[contacts[0].id],
        actor="user:owner",
    )
    asset = ResumeAsset(
        user_id=base.user.id,
        storage_path="resume/test.pdf",
        mime_type="application/pdf",
        size_bytes=10,
        scan_status="clean",
        sha256="a" * 64,
        blob_enc=encrypt_str(fernet, "dGVzdA=="),
    )
    db.add(asset)
    await db.flush()
    version = ResumeVersion(asset_id=asset.id, label="approved", is_approved=True)
    db.add(version)
    await db.flush()
    await campaign_service.create_batch(
        db,
        campaign=campaign,
        contact_ids=[contacts[0].id],
        actor="user:owner",
        attachment_mode="attachment",
        resume_version_id=version.id,
    )
    await campaign_service.run_eligibility(db, campaign=campaign, actor="user:owner", clock=clock)
    with pytest.raises(campaign_service.CampaignError, match="does not support PDF attachments"):
        await campaign_service.approve_campaign(
            db, campaign=campaign, identity=base.identity, actor="user:owner", clock=clock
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


async def test_selected_batch_preparation_is_durable_and_bounded(
    db, db_factory, base, fernet, pepper, clock
) -> None:
    await import_csv(db, base, fernet, pepper, clock)
    contacts = (await db.scalars(select(Contact).order_by(Contact.display_name))).all()
    campaign = await campaign_service.create_campaign(
        db,
        name="durable-preparation",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[contact.id for contact in contacts],
        actor="user:owner",
    )
    batch = await campaign_service.create_batch(
        db, campaign=campaign, contact_ids=[contacts[0].id], actor="user:owner"
    )
    await campaign_service.run_eligibility(db, campaign=campaign, actor="user:owner", clock=clock)
    await campaign_service.approve_campaign(
        db,
        campaign=campaign,
        identity=base.identity,
        actor="user:owner",
        clock=clock,
    )
    outreaches = await campaign_service.start_campaign(
        db, campaign=campaign, identity=base.identity, batch=batch, actor="user:owner"
    )
    assert len(outreaches) == 1

    context = await tenancy.resolve_community_context(db)
    operation, created = await operation_service.create_operation(
        db,
        context,
        op_type=campaign_preparation_service.PREPARATION_OPERATION_TYPE,
        idempotency_key=f"campaign.prepare:{campaign.id}:{batch.id}",
        target_type="campaign_batch",
        target_id=batch.id,
        progress_total=len(outreaches),
        actor="user:owner",
        detail={"campaign_id": str(campaign.id), "batch_id": str(batch.id)},
        clock=clock,
    )
    assert created
    await campaign_preparation_service.enqueue_batch_jobs(
        db,
        campaign=campaign,
        batch=batch,
        operation=operation,
        outreach_ids=[outreach.id for outreach in outreaches],
        clock=clock,
    )
    await db.commit()

    settings = Settings(env="dev", llm_mode="off")
    handler = build_handler(
        "campaign_prepare",
        settings,
        send_provider=FakeProvider(),
        inbound_provider=FakeProvider(),
    )
    assert await run_once(
        db_factory,
        campaign_preparation_service.PREPARATION_QUEUE,
        worker_id="prepare-test",
        clock=clock,
        handler=handler,
    )

    await db.refresh(operation)
    await db.refresh(outreaches[0])
    assert operation.state == "succeeded"
    assert operation.progress_done == 1
    assert outreaches[0].state == "READY_FOR_REVIEW"
    assert await db.scalar(select(MessageDraft).where(MessageDraft.outreach_id == outreaches[0].id))
    assert await db.scalar(
        select(Outreach).where(Outreach.campaign_contact_id == outreaches[0].campaign_contact_id)
    )
    # The unselected campaign member never acquired an outreach row.
    assert len((await db.scalars(select(Outreach))).all()) == 1
