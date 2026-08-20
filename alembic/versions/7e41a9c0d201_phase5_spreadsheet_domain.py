"""phase5 spreadsheet domain

Revision ID: 7e41a9c0d201
Revises: 067516587b62
Create Date: 2026-08-18
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "7e41a9c0d201"
down_revision = "067516587b62"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "spreadsheet_connection",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=30), nullable=False, server_default="google_sheets"),
        sa.Column("provider_connection_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="valid"),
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
            ["user_id"],
            ["user_account.id"],
            name=op.f("fk_spreadsheet_connection_user_id_user_account"),
        ),
        sa.ForeignKeyConstraint(
            ["provider_connection_id"],
            ["provider_connection.id"],
            name=op.f("fk_spreadsheet_connection_provider_connection_id_provider_connection"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spreadsheet_connection")),
    )
    op.create_index(
        op.f("ix_spreadsheet_connection_user_id"),
        "spreadsheet_connection",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "spreadsheet_document",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("sheet_tab", sa.String(length=200), nullable=False, server_default="Sheet1"),
        sa.Column("header_map", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("direction_matrix", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("last_seen_revision", sa.String(length=200), nullable=True),
        sa.Column("sync_state", sa.String(length=30), nullable=False, server_default="idle"),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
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
            ["user_id"],
            ["user_account.id"],
            name=op.f("fk_spreadsheet_document_user_id_user_account"),
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["spreadsheet_connection.id"],
            name=op.f("fk_spreadsheet_document_connection_id_spreadsheet_connection"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spreadsheet_document")),
        sa.UniqueConstraint("external_id", name=op.f("uq_spreadsheet_document_external_id")),
    )
    op.create_index(
        op.f("ix_spreadsheet_document_user_id"), "spreadsheet_document", ["user_id"], unique=False
    )

    op.create_table(
        "spreadsheet_row_mapping",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("external_row_id", sa.String(length=100), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("outreach_id", sa.Uuid(), nullable=True),
        sa.Column("platform_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("state", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_platform_updated_at", sa.DateTime(timezone=True), nullable=True),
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
            ["document_id"],
            ["spreadsheet_document.id"],
            name=op.f("fk_spreadsheet_row_mapping_document_id_spreadsheet_document"),
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contact.id"],
            name=op.f("fk_spreadsheet_row_mapping_contact_id_contact"),
        ),
        sa.ForeignKeyConstraint(
            ["outreach_id"],
            ["outreach.id"],
            name=op.f("fk_spreadsheet_row_mapping_outreach_id_outreach"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spreadsheet_row_mapping")),
        sa.UniqueConstraint("document_id", "external_row_id", name="uq_mapping_document_row"),
    )
    op.create_index(
        op.f("ix_spreadsheet_row_mapping_document_id"),
        "spreadsheet_row_mapping",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_spreadsheet_row_mapping_contact_id"),
        "spreadsheet_row_mapping",
        ["contact_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_spreadsheet_row_mapping_outreach_id"),
        "spreadsheet_row_mapping",
        ["outreach_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_spreadsheet_row_mapping_state"), "spreadsheet_row_mapping", ["state"], unique=False
    )

    op.create_table(
        "sync_cursor",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("cursor", sa.String(length=200), nullable=False, server_default=""),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["spreadsheet_document.id"],
            name=op.f("fk_sync_cursor_document_id_spreadsheet_document"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_cursor")),
        sa.UniqueConstraint("document_id", name="uq_sync_cursor_document"),
    )

    op.create_table(
        "sync_attempt",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("row_mapping_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=300), nullable=False),
        sa.Column("result", sa.String(length=30), nullable=True),
        sa.Column("error_class", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["spreadsheet_document.id"],
            name=op.f("fk_sync_attempt_document_id_spreadsheet_document"),
        ),
        sa.ForeignKeyConstraint(
            ["row_mapping_id"],
            ["spreadsheet_row_mapping.id"],
            name=op.f("fk_sync_attempt_row_mapping_id_spreadsheet_row_mapping"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_attempt")),
        sa.UniqueConstraint("idempotency_key", name="uq_sync_attempt_key"),
    )
    op.create_index(
        op.f("ix_sync_attempt_document_id"), "sync_attempt", ["document_id"], unique=False
    )
    op.create_index(
        op.f("ix_sync_attempt_row_mapping_id"), "sync_attempt", ["row_mapping_id"], unique=False
    )
    op.create_index(op.f("ix_sync_attempt_result"), "sync_attempt", ["result"], unique=False)

    op.create_table(
        "sync_conflict",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("row_mapping_id", sa.Uuid(), nullable=False),
        sa.Column("field", sa.String(length=100), nullable=False),
        sa.Column("sheet_value", sa.Text(), nullable=False, server_default=""),
        sa.Column("platform_value", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("resolution", sa.String(length=30), nullable=True),
        sa.Column("resolved_by", sa.String(length=100), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
            ["document_id"],
            ["spreadsheet_document.id"],
            name=op.f("fk_sync_conflict_document_id_spreadsheet_document"),
        ),
        sa.ForeignKeyConstraint(
            ["row_mapping_id"],
            ["spreadsheet_row_mapping.id"],
            name=op.f("fk_sync_conflict_row_mapping_id_spreadsheet_row_mapping"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_conflict")),
    )
    op.create_index(
        op.f("ix_sync_conflict_document_id"), "sync_conflict", ["document_id"], unique=False
    )
    op.create_index(
        op.f("ix_sync_conflict_row_mapping_id"), "sync_conflict", ["row_mapping_id"], unique=False
    )
    op.create_index(
        op.f("ix_sync_conflict_resolution"), "sync_conflict", ["resolution"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_sync_conflict_resolution"), table_name="sync_conflict")
    op.drop_index(op.f("ix_sync_conflict_row_mapping_id"), table_name="sync_conflict")
    op.drop_index(op.f("ix_sync_conflict_document_id"), table_name="sync_conflict")
    op.drop_table("sync_conflict")
    op.drop_index(op.f("ix_sync_attempt_result"), table_name="sync_attempt")
    op.drop_index(op.f("ix_sync_attempt_row_mapping_id"), table_name="sync_attempt")
    op.drop_index(op.f("ix_sync_attempt_document_id"), table_name="sync_attempt")
    op.drop_table("sync_attempt")
    op.drop_table("sync_cursor")
    op.drop_index(op.f("ix_spreadsheet_row_mapping_state"), table_name="spreadsheet_row_mapping")
    op.drop_index(
        op.f("ix_spreadsheet_row_mapping_outreach_id"), table_name="spreadsheet_row_mapping"
    )
    op.drop_index(
        op.f("ix_spreadsheet_row_mapping_contact_id"), table_name="spreadsheet_row_mapping"
    )
    op.drop_index(
        op.f("ix_spreadsheet_row_mapping_document_id"), table_name="spreadsheet_row_mapping"
    )
    op.drop_table("spreadsheet_row_mapping")
    op.drop_index(op.f("ix_spreadsheet_document_user_id"), table_name="spreadsheet_document")
    op.drop_table("spreadsheet_document")
    op.drop_index(op.f("ix_spreadsheet_connection_user_id"), table_name="spreadsheet_connection")
    op.drop_table("spreadsheet_connection")
