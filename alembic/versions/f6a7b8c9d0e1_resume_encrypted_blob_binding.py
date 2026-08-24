"""store encrypted reviewed resume bytes and draft attachment binding"""

import sqlalchemy as sa

from alembic import op

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("resume_asset", sa.Column("blob_enc", sa.Text(), nullable=True))
    op.add_column(
        "message_draft",
        sa.Column("attachment_mode", sa.String(length=20), nullable=False, server_default="none"),
    )
    op.add_column("message_draft", sa.Column("attachment_sha256", sa.String(length=64)))
    op.alter_column("message_draft", "attachment_mode", server_default=None)


def downgrade() -> None:
    op.drop_column("message_draft", "attachment_sha256")
    op.drop_column("message_draft", "attachment_mode")
    op.drop_column("resume_asset", "blob_enc")
