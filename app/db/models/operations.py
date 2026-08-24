"""Operations & runtime health domain (DATA_MODEL §14; IMPLEMENTATION_PLAN Phase 3).

- ``Operation``: durable, user-visible asynchronous operation resource with
  stable state/error codes so long-running work (imports, preparation,
  exports) survives reloads and exposes progress/cancel/retry.
- ``RecurringJob``: durable schedule identity for scheduler/inbound/sync/
  retention beats, with a leader lease and catch-up policy that never bursts
  after laptop sleep or downtime.
- ``WorkerHeartbeat``: process liveness/readiness so deployment health can
  prove reply and follow-up automation is actually running.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

OPERATION_STATES = ("queued", "running", "succeeded", "failed", "cancelled")
RECURRING_STATUSES = ("paused", "active", "retired")


class Operation(Base):
    """Workspace-scoped asynchronous operation (DATA_MODEL §14).

    ``error_code`` carries one of the stable codes from
    ``app.domain.error_codes`` — never free-form exception text (PII safety).
    """

    __tablename__ = "operation"
    __table_args__ = (
        CheckConstraint(f"state IN {OPERATION_STATES}", name="operation_state_allowed"),
        UniqueConstraint("workspace_id", "idempotency_key", name="uq_operation_ws_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspace.id"), index=True)
    op_type: Mapped[str] = mapped_column(String(60), index=True)
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200))
    request_hash: Mapped[str] = mapped_column(String(64), default="", server_default="")
    state: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    current_step: Mapped[str | None] = mapped_column(String(100), nullable=True)
    progress_done: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    progress_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    requester_principal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    requester_actor: Mapped[str] = mapped_column(String(100), default="")
    payload_version: Mapped[str] = mapped_column(String(20), default="1")
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecurringJob(Base):
    """Durable schedule identity with leader lease and no-burst catch-up.

    Materialization policy (ARCH §19 / Phase 3): when a beat is behind, at most
    ONE job instance is enqueued per pass and ``next_run_at`` fast-forwards by
    whole intervals — restarts and laptop sleep never create burst storms.

    Rows are seeded ``paused``; an operator activates them deliberately so
    enabling recurring beats is always an explicit decision.
    """

    __tablename__ = "recurring_job"
    __table_args__ = (
        CheckConstraint(f"status IN {RECURRING_STATUSES}", name="recurring_status_allowed"),
        UniqueConstraint("job_name", name="uq_recurring_job_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    job_name: Mapped[str] = mapped_column(String(60))
    # Global beats (retention) have no workspace; per-workspace beats set one.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    queue: Mapped[str] = mapped_column(String(40))
    interval_seconds: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="paused")
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_materialized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    leader_owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    leader_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WorkerHeartbeat(Base):
    """Process liveness/readiness record (DATA_MODEL §14). Redacted detail only."""

    __tablename__ = "worker_heartbeat"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    worker_id: Mapped[str] = mapped_column(String(100), unique=True)
    process_role: Mapped[str] = mapped_column(String(40), default="worker")
    version: Mapped[str] = mapped_column(String(40), default="")
    queues: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    ready: Mapped[bool] = mapped_column(Boolean, default=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
