"""phase6 recovery run + retention markers

Revision ID: 9b2c4d5e6f70
Revises: 7e41a9c0d201
Create Date: 2026-08-18
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "9b2c4d5e6f70"
down_revision = "7e41a9c0d201"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recovery_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_archive", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("started_by", sa.String(length=100), nullable=False),
        sa.Column("confirmed_by", sa.String(length=100), nullable=True),
        sa.Column("resumed_by", sa.String(length=100), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recovery_run")),
    )
    op.create_index(op.f("ix_recovery_run_state"), "recovery_run", ["state"], unique=False)

    # Retention markers (O3/O4) — idempotent, auditable redaction passes.
    op.add_column("contact", sa.Column("redacted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("import_row", sa.Column("redacted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "inbound_message", sa.Column("redacted_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("inbound_message", "redacted_at")
    op.drop_column("import_row", "redacted_at")
    op.drop_column("contact", "redacted_at")
    op.drop_index(op.f("ix_recovery_run_state"), table_name="recovery_run")
    op.drop_table("recovery_run")
