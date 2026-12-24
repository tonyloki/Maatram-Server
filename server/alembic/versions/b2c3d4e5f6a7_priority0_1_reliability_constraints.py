"""Add durable report export columns, active-job unique index, and EVENT_COMPLETION partial unique index.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-24 19:50:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Durable report export job columns + persistent private artifact storage
    op.add_column("report_exports", sa.Column("request_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "report_exports",
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "report_exports",
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column("report_exports", sa.Column("worker_id", sa.String(length=100), nullable=True))
    op.add_column(
        "report_exports",
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "report_exports",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "report_exports",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "report_exports",
        sa.Column("record_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "report_exports",
        sa.Column("artifact_filename", sa.String(length=255), nullable=True),
    )
    op.add_column("report_exports", sa.Column("artifact_bytes", sa.LargeBinary(), nullable=True))
    op.create_index("ix_report_exports_request_hash", "report_exports", ["request_hash"])

    # 2. Partial unique index preventing concurrent duplicate active report exports
    op.create_index(
        "uq_report_exports_active_request",
        "report_exports",
        ["requested_by_user_id", "report_type", "request_hash"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('PENDING', 'PROCESSING') AND request_hash IS NOT NULL"
        ),
        sqlite_where=sa.text(
            "status IN ('PENDING', 'PROCESSING') AND request_hash IS NOT NULL"
        ),
    )

    # 3. Partial unique index preventing duplicate EVENT_COMPLETION ledger entries per event+volunteer
    op.create_index(
        "uq_point_transactions_event_completion",
        "point_transactions",
        ["event_id", "volunteer_profile_id"],
        unique=True,
        postgresql_where=sa.text(
            "transaction_type = 'EVENT_COMPLETION' AND event_id IS NOT NULL"
        ),
        sqlite_where=sa.text(
            "transaction_type = 'EVENT_COMPLETION' AND event_id IS NOT NULL"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_point_transactions_event_completion", table_name="point_transactions")
    op.drop_index("uq_report_exports_active_request", table_name="report_exports")
    op.drop_index("ix_report_exports_request_hash", table_name="report_exports")
    op.drop_column("report_exports", "artifact_bytes")
    op.drop_column("report_exports", "artifact_filename")
    op.drop_column("report_exports", "record_count")
    op.drop_column("report_exports", "completed_at")
    op.drop_column("report_exports", "started_at")
    op.drop_column("report_exports", "locked_at")
    op.drop_column("report_exports", "worker_id")
    op.drop_column("report_exports", "max_attempts")
    op.drop_column("report_exports", "attempts")
    op.drop_column("report_exports", "request_hash")
