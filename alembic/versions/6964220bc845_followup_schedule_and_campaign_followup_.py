"""followup schedule and campaign followup config

Revision ID: 6964220bc845
Revises: 6a05cca6134c
Create Date: 2026-08-15 00:34:20.250062
"""

import sqlalchemy as sa

from alembic import op

revision = "6964220bc845"
down_revision = "6a05cca6134c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "followup_schedule",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("outreach_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=20), nullable=False),
        sa.Column("state", sa.String(length=30), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_by", sa.String(length=100), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach.id"],
            name=op.f("fk_followup_schedule_outreach_id_outreach"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_followup_schedule")),
        sa.UniqueConstraint("outreach_id", "stage", name=op.f("uq_followup_schedule_outreach_id")),
    )
    op.create_index(
        op.f("ix_followup_schedule_outreach_id"),
        "followup_schedule",
        ["outreach_id"],
        unique=False,
    )
    op.add_column(
        "campaign",
        sa.Column("followup_template_version_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "campaign",
        sa.Column("followup_delay_days", sa.Integer(), nullable=False, server_default="3"),
    )
    op.create_foreign_key(
        op.f("fk_campaign_followup_template_version_id_template_version"),
        "campaign",
        "template_version",
        ["followup_template_version_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_campaign_followup_template_version_id_template_version"),
        "campaign",
        type_="foreignkey",
    )
    op.drop_column("campaign", "followup_delay_days")
    op.drop_column("campaign", "followup_template_version_id")
    op.drop_index(op.f("ix_followup_schedule_outreach_id"), table_name="followup_schedule")
    op.drop_table("followup_schedule")
