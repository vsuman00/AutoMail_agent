"""settings integrations: provider_connection account_email + last_verified_at

Revision ID: a7f3c9e1b2d4
Revises: 9b2c4d5e6f70
Create Date: 2026-08-19 00:00:00.000000
"""

import sqlalchemy as sa

from alembic import op

revision = "a7f3c9e1b2d4"
down_revision = "9b2c4d5e6f70"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "provider_connection",
        sa.Column("account_email", sa.String(length=254), nullable=True),
    )
    op.add_column(
        "provider_connection",
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("provider_connection", "last_verified_at")
    op.drop_column("provider_connection", "account_email")
