"""Add P1.1 composite and partial indexes for notifications, points, registrations, and audit logs.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-24 21:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: str | None = "b2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Partial index for fast unread notification counts & unread inbox queries
    op.create_index(
        "ix_notifications_user_unread_only",
        "notifications",
        ["user_id"],
        unique=False,
        postgresql_where=sa.text("is_read = false"),
        sqlite_where=sa.text("is_read = 0"),
    )

    # 2. Composite index for year-filtered volunteer ledger pagination & balance queries
    op.create_index(
        "ix_points_volunteer_cycle_created",
        "point_transactions",
        ["volunteer_profile_id", "cycle_year", "created_at"],
        unique=False,
    )

    # 3. Composite index for volunteer registration history pagination
    op.create_index(
        "ix_registrations_volunteer_created",
        "event_registrations",
        ["volunteer_profile_id", "created_at"],
        unique=False,
    )

    # 4. Composite index for audit log event-publication lookups & admin audit filtering
    op.create_index(
        "ix_audit_logs_resource_action_created",
        "audit_logs",
        ["resource_type", "resource_id", "action", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_resource_action_created", table_name="audit_logs")
    op.drop_index("ix_registrations_volunteer_created", table_name="event_registrations")
    op.drop_index("ix_points_volunteer_cycle_created", table_name="point_transactions")
    op.drop_index("ix_notifications_user_unread_only", table_name="notifications")
