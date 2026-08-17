"""conversation thread, inbound classification

Revision ID: 2d00b5e165f4
Revises: 6964220bc845
Create Date: 2026-08-18
"""

import sqlalchemy as sa

from alembic import op

revision = "2d00b5e165f4"
down_revision = "6964220bc845"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_thread",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("outreach_id", sa.Uuid(), nullable=True),
        sa.Column("provider_thread_id", sa.String(length=200), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach.id"],
            name=op.f("fk_conversation_thread_outreach_id_outreach"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_thread")),
        sa.UniqueConstraint(
            "provider_thread_id", name=op.f("uq_conversation_thread_provider_thread_id")
        ),
    )
    op.create_index(
        op.f("ix_conversation_thread_outreach_id"),
        "conversation_thread",
        ["outreach_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversation_thread_state"),
        "conversation_thread",
        ["state"],
        unique=False,
    )
    op.add_column(
        "inbound_message",
        sa.Column("conversation_thread_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "inbound_message",
        sa.Column("classification_confidence", sa.Numeric(precision=4, scale=3), nullable=True),
    )
    op.add_column(
        "inbound_message",
        sa.Column("classification_rationale", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_inbound_message_conversation_thread_id_conversation_thread"),
        "inbound_message",
        "conversation_thread",
        ["conversation_thread_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_inbound_message_conversation_thread_id_conversation_thread"),
        "inbound_message",
        type_="foreignkey",
    )
    op.drop_column("inbound_message", "classification_rationale")
    op.drop_column("inbound_message", "classification_confidence")
    op.drop_column("inbound_message", "conversation_thread_id")
    op.drop_index(op.f("ix_conversation_thread_state"), table_name="conversation_thread")
    op.drop_index(op.f("ix_conversation_thread_outreach_id"), table_name="conversation_thread")
    op.drop_table("conversation_thread")
