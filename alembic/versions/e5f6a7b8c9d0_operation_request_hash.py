"""add operation request hash for idempotency conflicts

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""

import sqlalchemy as sa

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The enterprise foundation creates ``operation`` from current ORM metadata,
    # which already contains request_hash. Older installations may reach this
    # revision with the column absent, so keep the migration compatible with both
    # expand paths.
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("operation")}
    if "request_hash" not in columns:
        op.add_column(
            "operation",
            sa.Column("request_hash", sa.String(length=64), nullable=False, server_default=""),
        )
        op.alter_column("operation", "request_hash", server_default=None)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("operation")}
    if "request_hash" in columns:
        op.drop_column("operation", "request_hash")
