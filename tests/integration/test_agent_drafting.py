"""Phase 4 integration: agent drafting + fallback (Gate 4).

Gate 4 criteria demonstrated here:
- LLM-off run still produces approvable deterministic drafts.
- A seeded hallucination (title inflation) is rejected by QA and the run falls
  back to the deterministic draft without persisting a bogus agent_run.
- Budget breach falls back to deterministic drafting.
- A good agent draft is persisted with agent_run provenance + claim references.
"""

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app.agents.gateway import Gateway, HttpLlmProvider
from app.core.config import Settings
from app.db.models import (
    AgentRun,
    CandidateClaim,
    DraftClaimReference,
    Job,
)
from app.services import drafting_service
from tests.integration.conftest import requires_db
from tests.integration.helpers import import_csv

pytestmark = [requires_db, pytest.mark.integration]


def _envelope(content: str) -> dict:
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }


class _StubProvider:
    name = "stub"

    def __init__(self, raw: str) -> None:
        self.raw = raw
        self.calls = 0

    async def complete(self, prompt: str, *, model: str):
        from app.agents.gateway import ProviderResponse

        self.calls += 1
        return ProviderResponse(model_id=model, raw=self.raw, tokens_in=10, tokens_out=5)


def _gateway(raw: str, *, settings: Settings) -> Gateway:
    from app.core.clock import FrozenClock

    return Gateway(
        provider=_StubProvider(raw),
        settings=settings,
        clock=FrozenClock(datetime(2026, 8, 18, 10, 0, tzinfo=UTC)),
    )


async def _make_outreach(db, base, fernet, pepper, clock):
    """Import + campaign to the DRAFTING state; return (campaign, outreach)."""
    from app.db.models import CampaignContact, Contact
    from app.services import campaign_service

    await import_csv(db, base, fernet, pepper, clock)
    contact = await db.scalar(select(Contact).where(Contact.display_name == "Jane Doe"))
    campaign = await campaign_service.create_campaign(
        db,
        name="agent-pilot",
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
    member = await db.get(CampaignContact, outreach.campaign_contact_id)
    contact_row = await db.get(Contact, member.contact_id)
    return campaign, outreach, contact_row


def _good_output(claim_id: str) -> str:
    return json.dumps(
        {
            "subject": "Exploring {{role_title}} roles at {{company_name}}",
            "body": (
                "Hi {{recipient_first_name}},\n\nI'm {{sender_name}}. {{claim_sentence}}\n\n"
                "--\n{{sender_name}}\n{{sender_address}}\n{{opt_out_line}}\n"
            ),
            "claim_ids_used": [claim_id],
            "link_urls_used": [],
            "confidence": 0.8,
            "warnings": [],
        }
    )


async def test_llm_off_still_produces_approvable_deterministic_draft(
    db, base, fernet, pepper, clock
) -> None:
    """Gate 4: with llm_mode=off the full flow works without any LLM (CI default)."""
    settings = Settings(env="dev", llm_mode="off")
    campaign, outreach, contact = await _make_outreach(db, base, fernet, pepper, clock)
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
        settings=settings,
        gateway=None,  # no gateway even offered
    )
    assert draft.origin == "deterministic"
    assert draft.qa_status in ("passed", "warned")
    assert outreach.state == "READY_FOR_REVIEW"
    assert (await db.scalar(select(AgentRun))) is None


async def test_good_agent_draft_persists_provenance_and_claim_refs(
    db, base, fernet, pepper, clock
) -> None:
    settings = Settings(env="dev", llm_mode="free", llm_provider="ollama")
    campaign, outreach, contact = await _make_outreach(db, base, fernet, pepper, clock)
    gateway = _gateway(_good_output(str(base.claim.id)), settings=settings)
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
        settings=settings,
        gateway=gateway,
    )
    assert draft.origin == "agent"
    assert draft.agent_run_id is not None
    run = await db.get(AgentRun, draft.agent_run_id)
    assert run is not None and run.agent == "drafting"
    refs = (
        (
            await db.execute(
                select(DraftClaimReference).where(DraftClaimReference.draft_id == draft.id)
            )
        )
        .scalars()
        .all()
    )
    assert {str(r.claim_id) for r in refs} == {str(base.claim.id)}
    # A draft_qa job is enqueued for the deterministic re-check.
    job = await db.scalar(select(Job).where(Job.idempotency_key == f"job:draft_qa:{draft.id}"))
    assert job is not None and job.queue == "draft_qa"


async def test_hallucinated_title_draft_falls_back_without_agent_run(
    db, base, fernet, pepper, clock
) -> None:
    """Gate 4: seeded title inflation must be blocked AND must not persist the
    forged output — drafting falls back to deterministic."""
    settings = Settings(env="dev", llm_mode="free", llm_provider="ollama")
    campaign, outreach, contact = await _make_outreach(db, base, fernet, pepper, clock)
    title_claim = CandidateClaim(
        profile_id=base.profile.id,
        claim_text="AI Engineer Intern (title exactly as held)",
        claim_type="title",
        hard_gated=True,
        source="resume",
        verified_by_user=True,
    )
    db.add(title_claim)
    await db.commit()

    inflated = json.dumps(
        {
            "subject": "Exploring {{role_title}} roles at {{company_name}}",
            "body": (
                "Hi {{recipient_first_name}},\n\nI'm an AI Engineer and I build a lot.\n\n"
                "--\n{{sender_name}}\n{{sender_address}}\n{{opt_out_line}}\n"
            ),
            "claim_ids_used": [str(title_claim.id)],
            "link_urls_used": [],
            "confidence": 0.6,
            "warnings": [],
        }
    )
    gateway = _gateway(inflated, settings=settings)
    draft = await drafting_service.generate_draft(
        db,
        outreach=outreach,
        campaign=campaign,
        contact=contact,
        company_name="Acme Corp",
        identity=base.identity,
        profile=base.profile,
        claims=[base.claim, title_claim],
        template_version=base.tv,
        fernet=fernet,
        clock=clock,
        actor="user:owner",
        settings=settings,
        gateway=gateway,
    )
    assert draft.origin == "deterministic"  # fallback engaged
    assert draft.agent_run_id is None
    assert (await db.scalar(select(AgentRun))) is None  # forged output never persisted


async def test_budget_breach_falls_back_to_deterministic(db, base, fernet, pepper, clock) -> None:
    """Gate 4: daily budget breaker ⇒ drafting falls back; sends are unaffected."""
    settings = Settings(env="dev", llm_mode="paid", llm_daily_budget_usd=0.05)
    campaign, outreach, contact = await _make_outreach(db, base, fernet, pepper, clock)
    from app.core.clock import FrozenClock

    frozen = FrozenClock(datetime(2026, 8, 18, tzinfo=UTC))
    db.add(
        AgentRun(
            request_id=f"seed:{uuid.uuid4()}",
            agent="drafting",
            entity_id=uuid.uuid4(),
            input_snapshot_hash="0" * 64,
            output={},
            output_schema_version="1",
            model_id="gpt-4o-mini",
            prompt_version="draft-v1",
            cost_usd=Decimal("0.10"),  # already over the $0.05 budget today
            created_at=frozen.now().replace(hour=10),  # inside the frozen day
        )
    )
    await db.commit()

    transport = httpx.MockTransport(
        lambda r: httpx.Response(200, json=_envelope(_good_output(str(base.claim.id))))
    )
    provider = HttpLlmProvider(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key="k",
        paid=True,
        client=httpx.AsyncClient(transport=transport),
    )
    gateway = Gateway(provider=provider, settings=settings, clock=frozen)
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
        settings=settings,
        gateway=gateway,
    )
    assert draft.origin == "deterministic"
    assert draft.agent_run_id is None
    # exactly one agent_run row remains: the budget seed, not a new paid call
    rows = (await db.execute(select(AgentRun))).scalars().all()
    assert len(rows) == 1
    assert rows[0].cost_usd == Decimal("0.10")
