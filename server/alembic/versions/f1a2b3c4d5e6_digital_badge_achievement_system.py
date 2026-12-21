"""Expand achievement_definitions, volunteer_achievements, and events.category for Digital Badge System.

Revision ID: f1a2b3c4d5e6
Revises: e4f5a6b7c8d9
Create Date: 2026-12-21 20:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f1a2b3c4d5e6"
down_revision = "e4f5a6b7c8d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Expand events.category check constraint to include CAREER_GUIDANCE
    op.drop_constraint("chk_events_category", "events", type_="check")
    op.create_check_constraint(
        "chk_events_category",
        "events",
        "category IN ('SCHOOL_VISIT', 'BGV', 'ADMISSIONS', 'MOCK_INTERVIEW', 'PANEL_INTERVIEW', 'CAREER_GUIDANCE', 'OTHER')",
    )

    # 2. Expand achievement_definitions table
    op.alter_column(
        "achievement_definitions",
        "category",
        existing_type=sa.String(length=50),
        type_=sa.String(length=80),
        existing_nullable=False,
    )
    op.add_column(
        "achievement_definitions",
        sa.Column("tier", sa.String(length=20), server_default="BRONZE", nullable=False),
    )
    op.add_column(
        "achievement_definitions",
        sa.Column("target_unit", sa.String(length=50), server_default="Count", nullable=False),
    )
    op.add_column(
        "achievement_definitions",
        sa.Column("evaluation_scope", sa.String(length=30), server_default="LIFETIME", nullable=False),
    )
    op.add_column(
        "achievement_definitions",
        sa.Column(
            "criteria_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "achievement_definitions",
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "achievement_definitions",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.drop_constraint("chk_achievements_criteria_type", "achievement_definitions", type_="check")
    op.create_check_constraint(
        "chk_achievements_criteria_type",
        "achievement_definitions",
        "criteria_type IN ('ONBOARDING_APPROVED', 'FIRST_EVENT', 'TOTAL_HOURS', 'TOTAL_EVENTS', "
        "'TOTAL_POINTS', 'LEADERBOARD_RANK', 'STREAK_MONTHS', 'CATEGORY_EVENTS', "
        "'EVENT_DIVERSITY', 'EARLY_REGISTRATION', 'ORGANIZATION_VOLUNTEERING', 'STREAK')",
    )
    op.create_check_constraint(
        "chk_achievements_tier",
        "achievement_definitions",
        "tier IN ('STARTER', 'BRONZE', 'SILVER', 'GOLD', 'PLATINUM')",
    )
    op.create_check_constraint(
        "chk_achievements_scope",
        "achievement_definitions",
        "evaluation_scope IN ('LIFETIME', 'CALENDAR_YEAR', 'MONTH', 'QUARTER', 'ROLLING_PERIOD')",
    )

    # 3. Expand volunteer_achievements table
    op.add_column(
        "volunteer_achievements",
        sa.Column("achievement_value", sa.Numeric(precision=10, scale=2), nullable=True),
    )
    op.add_column(
        "volunteer_achievements",
        sa.Column("evaluation_period", sa.String(length=30), server_default="LIFETIME", nullable=False),
    )
    op.add_column(
        "volunteer_achievements",
        sa.Column(
            "evidence_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "volunteer_achievements",
        sa.Column("status", sa.String(length=20), server_default="EARNED", nullable=False),
    )
    op.add_column(
        "volunteer_achievements",
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "volunteer_achievements",
        sa.Column(
            "revoked_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column(
        "volunteer_achievements",
        sa.Column("revocation_reason", sa.Text(), nullable=True),
    )

    op.drop_constraint("uq_volunteer_achievement", "volunteer_achievements", type_="unique")
    op.create_unique_constraint(
        "uq_volunteer_achievement_period",
        "volunteer_achievements",
        ["volunteer_profile_id", "achievement_id", "evaluation_period"],
    )
    op.create_check_constraint(
        "chk_volunteer_achievements_status",
        "volunteer_achievements",
        "status IN ('EARNED', 'REVOKED')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_volunteer_achievements_status", "volunteer_achievements", type_="check")
    op.drop_constraint("uq_volunteer_achievement_period", "volunteer_achievements", type_="unique")
    op.create_unique_constraint(
        "uq_volunteer_achievement",
        "volunteer_achievements",
        ["volunteer_profile_id", "achievement_id"],
    )
    op.drop_column("volunteer_achievements", "revocation_reason")
    op.drop_column("volunteer_achievements", "revoked_by_user_id")
    op.drop_column("volunteer_achievements", "revoked_at")
    op.drop_column("volunteer_achievements", "status")
    op.drop_column("volunteer_achievements", "evidence_metadata")
    op.drop_column("volunteer_achievements", "evaluation_period")
    op.drop_column("volunteer_achievements", "achievement_value")

    op.drop_constraint("chk_achievements_scope", "achievement_definitions", type_="check")
    op.drop_constraint("chk_achievements_tier", "achievement_definitions", type_="check")
    op.drop_constraint("chk_achievements_criteria_type", "achievement_definitions", type_="check")
    op.create_check_constraint(
        "chk_achievements_criteria_type",
        "achievement_definitions",
        "criteria_type IN ('TOTAL_HOURS', 'TOTAL_EVENTS', 'CATEGORY_EVENTS', 'STREAK')",
    )
    op.drop_column("achievement_definitions", "updated_at")
    op.drop_column("achievement_definitions", "sort_order")
    op.drop_column("achievement_definitions", "criteria_config")
    op.drop_column("achievement_definitions", "evaluation_scope")
    op.drop_column("achievement_definitions", "target_unit")
    op.drop_column("achievement_definitions", "tier")
    op.alter_column(
        "achievement_definitions",
        "category",
        existing_type=sa.String(length=80),
        type_=sa.String(length=50),
        existing_nullable=False,
    )

    op.drop_constraint("chk_events_category", "events", type_="check")
    op.create_check_constraint(
        "chk_events_category",
        "events",
        "category IN ('SCHOOL_VISIT', 'BGV', 'ADMISSIONS', 'MOCK_INTERVIEW', 'PANEL_INTERVIEW', 'OTHER')",
    )
