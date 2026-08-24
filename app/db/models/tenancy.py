"""Tenancy domain (DATA_MODEL §11; ADR-020).

Organization/workspace/principal/membership/RBAC tables. This is the ownership
root for all tenant-owned data. The default self-hosted installation seeds one
organization, one workspace, one local owner principal and one membership
(see ``app.services.tenancy``).

Deterministic well-known UUIDs are used for the seeded rows so migrations can
backfill ``workspace_id`` on existing tables without a two-pass lookup.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

ORG_STATUSES = ("active", "suspended", "deleting")
WORKSPACE_STATUSES = ("active", "halted", "deleting")
PRINCIPAL_KINDS = ("human", "service")
PRINCIPAL_STATUSES = ("active", "disabled")
MEMBERSHIP_STATUSES = ("active", "suspended")
CREDENTIAL_STATUSES = ("active", "revoked", "expired")

# Deterministic identities for the single default self-hosted installation.
DEFAULT_ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
DEFAULT_WORKSPACE_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")
DEFAULT_PRINCIPAL_ID = uuid.UUID("00000000-0000-0000-0000-000000000003")
DEFAULT_ROLE_SLUGS = ("owner", "admin", "reviewer", "operator", "auditor", "service")


class Organization(Base):
    __tablename__ = "organization"
    __table_args__ = (CheckConstraint(f"status IN {ORG_STATUSES}", name="org_status_allowed"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    display_name: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="active")
    # Non-secret defaults only — never credentials.
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Workspace(Base):
    """The isolation boundary for all tenant-owned records (DATA_MODEL §12)."""

    __tablename__ = "workspace"
    __table_args__ = (
        CheckConstraint(f"status IN {WORKSPACE_STATUSES}", name="workspace_status_allowed"),
        UniqueConstraint("organization_id", "slug", name="uq_workspace_org_slug"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organization.id"), index=True)
    slug: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="active")
    # Descriptive/config policy input only — no residency claim by itself.
    data_region: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # Key reference/version, never key material (ADR-023 envelope target).
    encryption_key_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Principal(Base):
    """Human or service identity, independent of workspace membership."""

    __tablename__ = "principal"
    __table_args__ = (
        CheckConstraint(f"kind IN {PRINCIPAL_KINDS}", name="principal_kind_allowed"),
        CheckConstraint(f"status IN {PRINCIPAL_STATUSES}", name="principal_status_allowed"),
        UniqueConstraint("issuer", "subject", name="uq_principal_issuer_subject"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(10))
    # OIDC issuer URL, or `local` for the community bootstrap identity.
    issuer: Mapped[str] = mapped_column(String(500), default="local")
    subject: Mapped[str] = mapped_column(String(200))
    display_name: Mapped[str] = mapped_column(String(300), default="")
    email_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Role(Base):
    """Role catalog. Slugs are stable capability-group identifiers."""

    __tablename__ = "role"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Permission(Base):
    """Stable capability string, e.g. `contact.write`, `draft.approve` (§11)."""

    __tablename__ = "permission"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RolePermission(Base):
    __tablename__ = "role_permission"
    __table_args__ = (UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("role.id"), index=True)
    permission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("permission.id"), index=True)


class WorkspaceMembership(Base):
    __tablename__ = "workspace_membership"
    __table_args__ = (
        CheckConstraint(f"status IN {MEMBERSHIP_STATUSES}", name="membership_status_allowed"),
        UniqueConstraint("workspace_id", "principal_id", name="uq_membership_ws_principal"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspace.id"), index=True)
    principal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("principal.id"), index=True)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("role.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")
    granted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ServiceCredential(Base):
    """Hash-only service credential metadata — never the secret itself (§11).

    ``credential_hash`` is a keyed hash of the presented token; rotation creates
    a new row and revokes this one. Revocation is audited via audit_event.
    """

    __tablename__ = "service_credential"
    __table_args__ = (
        CheckConstraint(f"status IN {CREDENTIAL_STATUSES}", name="credential_status_allowed"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspace.id"), index=True)
    principal_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("principal.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(200))
    credential_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(12), default="")
    scopes: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="active")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
