"""Gate-2 criterion 10: provider auth failure auto-stops the identity
(ARCH §14 tripwire) and blocks subsequent sends."""

import pytest
from sqlalchemy import select

from app.db.models import SafetyControl
from app.providers.fake import FakeProvider
from app.services import send_orchestrator
from app.services.send_orchestrator import GateError
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration, pytest.mark.failure]


async def test_auth_failure_trips_identity_halt(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider(script={"acme.com": "auth"})

    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    await db.commit()

    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_REJECTED"
    await db.refresh(base.identity)
    assert base.identity.health == "auth_failed"

    halt = await db.scalar(
        select(SafetyControl).where(
            SafetyControl.scope == "identity", SafetyControl.halted.is_(True)
        )
    )
    assert halt is not None
    assert halt.scope_id == base.identity.id
    assert halt.set_by == "system:tripwire"
    assert "provider_auth_failure" == halt.reason


async def test_subsequent_sends_blocked_after_tripwire(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider(script={"acme.com": "auth"})
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    await db.commit()
    # reset the outreach to try again (operator retries after seeing the halt)
    ctx.outreach.state = "SCHEDULED"
    await db.commit()
    healthy_provider = FakeProvider()
    with pytest.raises(GateError, match="safety_halt:identity|identity_not_healthy"):
        await send_orchestrator.execute_send(
            db,
            outreach_id=ctx.outreach.id,
            provider=healthy_provider,
            fernet=fernet,
            clock=clock,
        )
    assert healthy_provider.calls == []  # nothing leaves until a human resumes
