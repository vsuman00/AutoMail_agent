"""enforce one immutable approval decision per draft

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""

from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Earlier application versions used a check-then-insert path. Preserve the
    # oldest decision for any already-duplicated draft before adding the hard
    # database invariant. The service now rejects a later conflicting decision.
    op.execute(
        """
        DELETE FROM approval
        WHERE id IN (
            SELECT id
            FROM (
                SELECT id,
                       row_number() OVER (
                           PARTITION BY draft_id
                           ORDER BY created_at ASC NULLS LAST, id ASC
                       ) AS row_no
                FROM approval
            ) ranked
            WHERE row_no > 1
        )
        """
    )
    op.create_unique_constraint("uq_approval_draft", "approval", ["draft_id"])


def downgrade() -> None:
    op.drop_constraint("uq_approval_draft", "approval", type_="unique")
