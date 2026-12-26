"""Persist the approved recap separately from the event listing."""

import sqlalchemy as sa
from alembic import op

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("completion_description", sa.Text()))
    op.add_column(
        "events",
        sa.Column(
            "completion_image_id", sa.Uuid(), sa.ForeignKey("media_assets.id", ondelete="RESTRICT")
        ),
    )
    op.create_index("ix_events_completion_image_id", "events", ["completion_image_id"])


def downgrade() -> None:
    op.drop_index("ix_events_completion_image_id", table_name="events")
    op.drop_column("events", "completion_image_id")
    op.drop_column("events", "completion_description")
