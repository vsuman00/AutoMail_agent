"""require an explicit scanner attestation before resume approval"""

import sqlalchemy as sa

from alembic import op

revision = "g7h8i9j0k1l2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("resume_asset", sa.Column("scan_sha256", sa.String(length=64), nullable=True))
    op.add_column("resume_asset", sa.Column("scanner_name", sa.String(length=100), nullable=True))
    op.add_column(
        "resume_asset", sa.Column("scanner_version", sa.String(length=100), nullable=True)
    )
    op.add_column(
        "resume_asset", sa.Column("scan_policy_version", sa.String(length=100), nullable=True)
    )
    op.add_column("resume_asset", sa.Column("scan_detail", sa.String(length=500), nullable=True))
    op.add_column(
        "resume_asset", sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        sa.text(
            "ALTER TABLE resume_asset DROP CONSTRAINT IF EXISTS ck_resume_asset_scan_status_allowed"
        )
    )
    op.execute(
        sa.text(
            "UPDATE resume_asset SET scan_status = 'scanner_error' "
            "WHERE scan_status = 'unscannable'"
        )
    )
    op.create_check_constraint(
        "scan_status_allowed",
        "resume_asset",
        "scan_status IN ('pending', 'clean', 'infected', 'scanner_error', 'scanner_unavailable')",
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE resume_asset SET scan_status = 'unscannable' "
            "WHERE scan_status IN ('scanner_error', 'scanner_unavailable')"
        )
    )
    op.execute(
        sa.text(
            "ALTER TABLE resume_asset DROP CONSTRAINT IF EXISTS ck_resume_asset_scan_status_allowed"
        )
    )
    op.create_check_constraint(
        "scan_status_allowed",
        "resume_asset",
        "scan_status IN ('pending', 'clean', 'infected', 'unscannable')",
    )
    op.drop_column("resume_asset", "scanned_at")
    op.drop_column("resume_asset", "scan_detail")
    op.drop_column("resume_asset", "scan_policy_version")
    op.drop_column("resume_asset", "scanner_version")
    op.drop_column("resume_asset", "scanner_name")
    op.drop_column("resume_asset", "scan_sha256")
