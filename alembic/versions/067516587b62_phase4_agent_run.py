"""phase4 agent_run

Revision ID: 067516587b62
Revises: 2d00b5e165f4
Create Date: 2026-08-18
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "067516587b62"
down_revision = "2d00b5e165f4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.String(length=200), nullable=False),
        sa.Column("agent", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("input_snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_schema_version", sa.String(length=20), nullable=False),
        sa.Column("model_id", sa.String(length=100), nullable=False),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_refs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cost_usd", sa.Numeric(precision=12, scale=6), nullable=False, server_default="0"
        ),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now() + interval '7 days'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_run")),
        sa.UniqueConstraint("request_id", name=op.f("uq_agent_run_request_id")),
    )
    op.create_index(op.f("ix_agent_run_agent"), "agent_run", ["agent"], unique=False)
    op.create_index(op.f("ix_agent_run_entity_id"), "agent_run", ["entity_id"], unique=False)
    op.create_index(op.f("ix_agent_run_created_at"), "agent_run", ["created_at"], unique=False)
    op.add_column(
        "message_draft",
        sa.Column("agent_run_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_message_draft_agent_run_id_agent_run"),
        "message_draft",
        "agent_run",
        ["agent_run_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_message_draft_agent_run_id_agent_run"), "message_draft", type_="foreignkey"
    )
    op.drop_column("message_draft", "agent_run_id")
    op.drop_index(op.f("ix_agent_run_created_at"), table_name="agent_run")
    op.drop_index(op.f("ix_agent_run_entity_id"), table_name="agent_run")
    op.drop_index(op.f("ix_agent_run_agent"), table_name="agent_run")
    op.drop_table("agent_run")
