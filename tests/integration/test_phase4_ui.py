"""Claim registry UI + deterministic QA queue handler + metrics endpoint."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.db.models import CandidateClaim, DeliveryEvent, DraftClaimReference, MessageDraft
from app.main import create_app
from app.workers.handlers import handle_draft_qa
from app.workers.runner import run_once
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration]


@pytest.fixture
async def api_app(settings: Settings, db_factory) -> FastAPI:
    app = create_app(settings)
    app.state.session_factory = db_factory
    return app


@pytest.fixture
async def api(api_app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=api_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


RESUME_BLOCK = """Experience
- Built a data pipeline that reduced latency at Northwind Labs, 2024-2025
- AI Engineer Intern at Acme Corp
Skills
- Python, SQL, distributed systems (present)
"""


async def test_claims_import_verify_lifecycle(db, base, api) -> None:
    """Import parses lines deterministically (no LLM), all unverified; verify sets
    verified_by_user; retire/dispute change status; hard-gated badge follows type."""
    resp = await api.post("/ui/claims/import", data={"resume_block": RESUME_BLOCK})
    assert resp.status_code == 303

    claims = (
        (await db.execute(select(CandidateClaim).where(CandidateClaim.source == "resume_import")))
        .scalars()
        .all()
    )
    assert len(claims) == 3  # header words and section titles skipped
    assert all(not c.verified_by_user for c in claims)
    intern = next(c for c in claims if "AI Engineer Intern" in c.claim_text)
    assert intern.claim_type == "title" and intern.hard_gated
    dated = next(c for c in claims if "2024" in c.claim_text)
    assert dated.hard_gated  # date_range is hard-gated

    resp = await api.post(f"/ui/claims/{intern.id}/verify")
    assert resp.status_code == 303
    await db.refresh(intern)
    assert intern.verified_by_user is True

    resp = await api.post(f"/ui/claims/{dated.id}/dispute")
    assert resp.status_code == 303
    await db.refresh(dated)
    assert dated.status == "disputed"

    resp = await api.post(f"/ui/claims/{intern.id}/retire")
    await db.refresh(intern)
    assert intern.status == "retired"

    resp = await api.post(f"/ui/claims/{intern.id}/reactivate")
    await db.refresh(intern)
    assert intern.status == "active"


async def test_claims_page_renders(db, api) -> None:
    resp = await api.get("/ui/claims")
    assert resp.status_code == 200
    assert "Claim registry" in resp.text


async def test_draft_qa_handler_marks_rejected(db, db_factory, base, fernet, pepper, clock) -> None:
    """The deterministic QA worker re-checks and can demote a draft — a
    hard-gated sentence without a claim reference is rejected and the
    send gate would refuse it afterward."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    draft = await db.get(MessageDraft, ctx.draft.id)
    assert draft is not None
    # Simulate an agent having written a hard-gated fact with no claim reference:
    # drop the claim links, inject a fake employer claim sentence into the body.
    await db.execute(delete(DraftClaimReference).where(DraftClaimReference.draft_id == draft.id))
    from app.core.crypto import decrypt_str, encrypt_str

    body = decrypt_str(fernet, draft.body_enc)
    draft.body_enc = encrypt_str(fernet, body + " I am a Senior Staff Engineer at Google.")
    # Hard-gated claim in registry — its text must NOT be a substring of the body
    # so the verbatim gate fires (referenced but paraphrased ⇒ forgery).
    db.add(
        CandidateClaim(
            profile_id=base.profile.id,
            claim_text="Senior Staff Engineer, Google (2024–present)",
            claim_type="employer",
            hard_gated=True,
            source="test",
            verified_by_user=True,
        )
    )
    await db.commit()
    # Re-create the claim reference so rule 1 passes but rule 3 (verbatim) fails.
    ref_claim = (
        (await db.execute(select(CandidateClaim).where(CandidateClaim.claim_type == "employer")))
        .scalars()
        .first()
    )
    assert "Senior Staff Engineer, Google" not in decrypt_str(fernet, draft.body_enc)
    db.add(DraftClaimReference(draft_id=draft.id, claim_id=ref_claim.id, span_note="test"))
    await db.commit()

    settings = Settings(env="dev", llm_mode="off")

    async def _qa_handler(session, job):
        await handle_draft_qa(session, job, settings=settings)

    did = await run_once(db_factory, "draft_qa", worker_id="t", clock=clock, handler=_qa_handler)
    assert did
    await db.refresh(draft)
    assert draft.qa_status.startswith("rejected"), draft.qa_status


async def test_metrics_endpoint_reports_qa_rates(api) -> None:
    resp = await api.get("/api/metrics")
    assert resp.status_code == 200
    body = resp.json()
    assert "qa_rejection_rate" in body
    assert body["drafts_total"] >= 0


async def test_outreach_audit_returns_provider_delivery_events(
    db, base, fernet, pepper, clock, api
) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    db.add(
        DeliveryEvent(
            outreach_id=ctx.outreach.id,
            kind="provider_accepted",
            provider="fake",
            external_key="e2e-provider-accepted",
            raw_ref="provider-event:test",
            occurred_at=clock.now(),
        )
    )
    await db.commit()

    response = await api.get(f"/api/v1/outreach/{ctx.outreach.id}")

    assert response.status_code == 200
    assert response.json()["delivery_events"] == [
        {
            "id": response.json()["delivery_events"][0]["id"],
            "outreach_id": str(ctx.outreach.id),
            "kind": "provider_accepted",
            "provider": "fake",
            "external_key": "e2e-provider-accepted",
            "raw_ref": "provider-event:test",
            "occurred_at": clock.now().isoformat(),
        }
    ]
