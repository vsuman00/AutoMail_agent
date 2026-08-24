"""enterprise foundation: tenancy root, operations, recurring beats, batches

Phase 2/3 foundation (DATA_MODEL §11/§14, IMPLEMENTATION_PLAN first tranche):

1. Create the tenancy tables (organization, workspace, principal, RBAC,
   membership, service_credential) plus operation/recurring_job/
   worker_heartbeat/campaign_batch(+contact).
2. Seed one default organization/workspace/local owner principal deterministically.
3. EXPAND step only: add nullable ``workspace_id`` scope columns to tenant-owned
   tables and index them. Backfill to the default workspace happens below;
   the NOT NULL enforcement + scoped-uniqueness contract is a later gate once
   every command path passes an explicit workspace context.

Revision ID: c3d4e5f6a7b8
Revises: a7f3c9e1b2d4
Create Date: 2026-08-24
"""

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

import app.db.models  # noqa: F401 — registers every model on Base.metadata
from alembic import op
from app.db.base import Base

revision = "c3d4e5f6a7b8"
down_revision = "a7f3c9e1b2d4"
branch_labels = None
depends_on = None

# Deterministic identities (mirror app.db.models.tenancy constants).
ORG_ID = "00000000-0000-0000-0000-000000000001"
WORKSPACE_ID = "00000000-0000-0000-0000-000000000002"
PRINCIPAL_ID = "00000000-0000-0000-0000-000000000003"

ROLE_SLUGS = ("owner", "admin", "reviewer", "operator", "auditor", "service")

# New standalone tables created straight from the model metadata so the DDL
# can never drift from the ORM definitions.
NEW_TABLES = (
    "organization",
    "workspace",
    "principal",
    "role",
    "permission",
    "role_permission",
    "workspace_membership",
    "service_credential",
    "operation",
    "recurring_job",
    "worker_heartbeat",
    "campaign_batch",
    "campaign_batch_contact",
)

# Expand-step scope columns: (table, column) pairs. Nullable now; enforcement
# (NOT NULL + scoped uniqueness) lands at the Phase-2 enforcement gate.
SCOPE_COLUMNS = (
    ("company", "workspace_id"),
    ("contact", "workspace_id"),
    ("candidate_profile", "workspace_id"),
    ("sending_identity", "workspace_id"),
    ("provider_connection", "workspace_id"),
    ("import_batch", "workspace_id"),
    ("spreadsheet_document", "workspace_id"),
    ("campaign", "workspace_id"),
    ("outreach", "workspace_id"),
    ("message_draft", "workspace_id"),
    ("approval", "workspace_id"),
    ("job", "workspace_id"),
    ("policy_decision", "workspace_id"),
    ("agent_run", "target_workspace_id"),
    ("audit_event", "target_workspace_id"),
    ("safety_control", "workspace_id"),
)


def _role_uuid(slug: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"automail:role:{slug}"))


def upgrade() -> None:
    bind = op.get_bind()

    # 1. New tables straight from model metadata (order-safe subset).
    tables = [Base.metadata.tables[name] for name in NEW_TABLES]
    Base.metadata.create_all(bind=bind, tables=tables)

    # 2. Deterministic default installation seed.
    now = datetime.now(UTC)
    role_ids = {slug: _role_uuid(slug) for slug in ROLE_SLUGS}
    bind.execute(
        sa.text(
            "INSERT INTO organization (id, slug, display_name, status, settings,"
            " created_at, updated_at) "
            "VALUES (:id, 'default', 'Default Organization', 'active', '{}', :ts, :ts) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": ORG_ID, "ts": now},
    )
    bind.execute(
        sa.text(
            "INSERT INTO workspace (id, organization_id, slug, display_name, status,"
            " encryption_key_version, created_at, updated_at) "
            "VALUES (:id, :org, 'default', 'Default Workspace', 'active', 1, :ts, :ts) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": WORKSPACE_ID, "org": ORG_ID, "ts": now},
    )
    bind.execute(
        sa.text(
            "INSERT INTO principal (id, kind, issuer, subject, display_name, status,"
            " created_at, updated_at) "
            "VALUES (:id, 'human', 'local', 'owner', 'Local Owner', 'active', :ts, :ts) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        {"id": PRINCIPAL_ID, "ts": now},
    )
    for slug in ROLE_SLUGS:
        bind.execute(
            sa.text(
                "INSERT INTO role (id, slug, description, created_at) "
                "VALUES (:id, :slug, :desc, :ts) ON CONFLICT (id) DO NOTHING"
            ),
            {"id": role_ids[slug], "slug": slug, "desc": f"{slug} role", "ts": now},
        )
    bind.execute(
        sa.text(
            "INSERT INTO workspace_membership (id, workspace_id, principal_id, role_id,"
            " status, created_at, updated_at) "
            "VALUES (gen_random_uuid(), :ws, :principal, :role, 'active', :ts, :ts) "
            "ON CONFLICT DO NOTHING"
        ),
        {"ws": WORKSPACE_ID, "principal": PRINCIPAL_ID, "role": role_ids["owner"], "ts": now},
    )

    # 3. Expand step: nullable workspace scope + indexes on tenant-owned tables,
    #    backfilled to the default workspace.
    ws_uuid = WORKSPACE_ID
    for table, column in SCOPE_COLUMNS:
        op.add_column(
            table,
            sa.Column(column, sa.Uuid(), sa.ForeignKey("workspace.id"), nullable=True),
        )
        op.create_index(f"ix_{table}_{column}", table, [column])
        op.execute(sa.text(f"UPDATE {table} SET {column} = '{ws_uuid}' WHERE {column} IS NULL"))


def downgrade() -> None:
    for table, column in reversed(SCOPE_COLUMNS):
        op.drop_index(f"ix_{table}_{column}", table_name=table)
        op.drop_column(table, column)

    # Seeded tenancy rows go with their tables.
    Base.metadata.drop_all(
        bind=op.get_bind(),
        tables=[Base.metadata.tables[name] for name in reversed(NEW_TABLES)],
        checkfirst=True,
    )
