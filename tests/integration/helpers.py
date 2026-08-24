"""Shared integration helpers: import fixtures and campaign advancement."""

from types import SimpleNamespace

from sqlalchemy import select

from app.db.models import Contact
from app.services import (
    approval_service,
    campaign_service,
    drafting_service,
    import_service,
)
from tests.integration.conftest import FakeMx

CSV_GOOD = """email,name,company,title,region
recruiter@acme.com,Jane Doe,Acme Corp,Talent Partner,US
bob@widgets.co.uk,Bob Smith,Widgets Ltd,Recruiter,GB
"""


async def import_csv(db, base, fernet, pepper, clock, csv_text: str = CSV_GOOD):
    return await import_service.run_import(
        db,
        user_id=base.user.id,
        filename="test.csv",
        content=csv_text.encode(),
        source_type="csv",
        clock=clock,
        fernet=fernet,
        pepper=pepper,
        mx=FakeMx(),
    )


async def advance_to_sendable(db, base, fernet, pepper, clock) -> SimpleNamespace:
    """Drive one US contact all the way to an APPROVED→SCHEDULED outreach."""
    await import_csv(db, base, fernet, pepper, clock)
    contact = await db.scalar(select(Contact).where(Contact.display_name == "Jane Doe"))
    campaign = await campaign_service.create_campaign(
        db,
        name="pilot",
        template_version_id=base.tv.id,
        sending_identity_id=base.identity.id,
        contact_ids=[contact.id],
        actor="user:owner",
    )
    batch = await campaign_service.create_batch(
        db, campaign=campaign, contact_ids=[contact.id], actor="user:owner"
    )
    await campaign_service.run_eligibility(db, campaign=campaign, actor="user:owner", clock=clock)
    await campaign_service.approve_campaign(
        db, campaign=campaign, identity=base.identity, actor="user:owner", clock=clock
    )
    outreaches = await campaign_service.start_campaign(
        db, campaign=campaign, identity=base.identity, batch=batch, actor="user:owner"
    )
    outreach = outreaches[0]
    from app.db.models import CampaignContact

    cc = await db.get(CampaignContact, outreach.campaign_contact_id)
    contact_row = await db.get(Contact, cc.contact_id)
    draft = await drafting_service.generate_draft(
        db,
        outreach=outreach,
        campaign=campaign,
        contact=contact_row,
        company_name="Acme Corp",
        identity=base.identity,
        profile=base.profile,
        claims=[base.claim],
        template_version=base.tv,
        fernet=fernet,
        clock=clock,
        actor="user:owner",
    )
    approval = await approval_service.decide(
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
    return SimpleNamespace(
        campaign=campaign,
        batch=batch,
        outreach=outreach,
        draft=draft,
        approval=approval,
        contact=contact_row,
    )
