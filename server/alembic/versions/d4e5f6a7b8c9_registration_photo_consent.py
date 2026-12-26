"""Store availability, student skills and gallery consent links."""

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("media_assets", sa.Column("delete_requested_at", sa.DateTime(timezone=True)))
    op.create_index("ix_media_assets_delete_requested_at", "media_assets", ["delete_requested_at"])
    op.add_column("volunteer_profiles", sa.Column("availability", sa.String(80)))
    skills = sa.ARRAY(sa.String()).with_variant(sa.JSON(), "sqlite")
    empty = "[]" if op.get_bind().dialect.name == "sqlite" else "{}"
    op.add_column(
        "student_profiles", sa.Column("skills", skills, nullable=False, server_default=empty)
    )
    op.create_table(
        "event_photo_tags",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "photo_id",
            sa.Uuid(),
            sa.ForeignKey("event_photos.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "volunteer_profile_id",
            sa.Uuid(),
            sa.ForeignKey("volunteer_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.UniqueConstraint("photo_id", "volunteer_profile_id", name="uq_event_photo_tag"),
    )
    op.create_index(
        "ix_event_photo_tags_volunteer_profile_id", "event_photo_tags", ["volunteer_profile_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_media_assets_delete_requested_at", table_name="media_assets")
    op.drop_column("media_assets", "delete_requested_at")
    op.drop_table("event_photo_tags")
    op.drop_column("student_profiles", "skills")
    op.drop_column("volunteer_profiles", "availability")
