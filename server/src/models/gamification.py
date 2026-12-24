"""Module 7: Gamification & Points models (Trigger-Protected Immutable Ledger)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, CompatibleJSONB, UUIDPrimaryKeyMixin, utc_now


class PointTransaction(Base, UUIDPrimaryKeyMixin):
    """Append-only ledger recording all awarded gamification points with decimal precision."""

    __tablename__ = "point_transactions"

    volunteer_profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("volunteer_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("events.id", ondelete="RESTRICT"),
        nullable=True,
    )
    related_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("point_transactions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_points: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), default=Decimal("0.00"), nullable=False
    )
    hour_points: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), default=Decimal("0.00"), nullable=False
    )
    total_points: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    hours_credited: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), default=Decimal("0.00"), nullable=False
    )
    transaction_type: Mapped[str] = mapped_column(String(30), nullable=False)
    awarded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cycle_year: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )

    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('EVENT_COMPLETION', 'MANUAL_ADJUSTMENT', 'ACHIEVEMENT_BONUS', 'COMPENSATION_REVERSAL')",
            name="chk_point_transactions_type",
        ),
        CheckConstraint(
            "total_points = event_points + hour_points",
            name="chk_points_sum",
        ),
        Index("ix_points_volunteer_cycle", "volunteer_profile_id", "cycle_year"),
        Index("ix_points_cycle_points", "cycle_year", "total_points"),
        Index(
            "uq_point_transactions_event_completion",
            "event_id",
            "volunteer_profile_id",
            unique=True,
            postgresql_where=text(
                "transaction_type = 'EVENT_COMPLETION' AND event_id IS NOT NULL"
            ),
            sqlite_where=text(
                "transaction_type = 'EVENT_COMPLETION' AND event_id IS NOT NULL"
            ),
        ),
    )

    volunteer_profile: Mapped["VolunteerProfile"] = relationship(
        "VolunteerProfile", back_populates="point_transactions"
    )
    event: Mapped["Event | None"] = relationship("Event")
    awarded_by: Mapped["User | None"] = relationship("User", foreign_keys=[awarded_by_user_id])
    related_transaction: Mapped["PointTransaction | None"] = relationship(
        "PointTransaction", remote_side="PointTransaction.id"
    )


class AchievementDefinition(Base, UUIDPrimaryKeyMixin):
    """System catalog of badge and recognition criteria."""

    __tablename__ = "achievement_definitions"

    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    icon_url: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    tier: Mapped[str] = mapped_column(String(20), default="BRONZE", nullable=False)
    criteria_type: Mapped[str] = mapped_column(String(50), nullable=False)
    criteria_threshold: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    target_unit: Mapped[str] = mapped_column(String(50), default="Count", nullable=False)
    evaluation_scope: Mapped[str] = mapped_column(
        String(30), default="LIFETIME", nullable=False
    )
    criteria_config: Mapped[dict[str, Any]] = mapped_column(
        CompatibleJSONB, default=dict, nullable=False
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "criteria_type IN ('ONBOARDING_APPROVED', 'FIRST_EVENT', 'TOTAL_HOURS', 'TOTAL_EVENTS', "
            "'TOTAL_POINTS', 'LEADERBOARD_RANK', 'STREAK_MONTHS', 'CATEGORY_EVENTS', "
            "'EVENT_DIVERSITY', 'EARLY_REGISTRATION', 'ORGANIZATION_VOLUNTEERING', 'STREAK')",
            name="chk_achievements_criteria_type",
        ),
        CheckConstraint(
            "tier IN ('STARTER', 'BRONZE', 'SILVER', 'GOLD', 'PLATINUM')",
            name="chk_achievements_tier",
        ),
        CheckConstraint(
            "evaluation_scope IN ('LIFETIME', 'CALENDAR_YEAR', 'MONTH', 'QUARTER', 'ROLLING_PERIOD')",
            name="chk_achievements_scope",
        ),
    )

    awarded_achievements: Mapped[list["VolunteerAchievement"]] = relationship(
        "VolunteerAchievement", back_populates="definition"
    )


class VolunteerAchievement(Base, UUIDPrimaryKeyMixin):
    """Badges earned by volunteers with persistent evidence and audit metadata."""

    __tablename__ = "volunteer_achievements"

    volunteer_profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("volunteer_profiles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    achievement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("achievement_definitions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    awarded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    achievement_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    evaluation_period: Mapped[str] = mapped_column(
        String(30), default="LIFETIME", nullable=False
    )
    evidence_metadata: Mapped[dict[str, Any]] = mapped_column(
        CompatibleJSONB, default=dict, nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="EARNED", nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    revocation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "volunteer_profile_id",
            "achievement_id",
            "evaluation_period",
            name="uq_volunteer_achievement_period",
        ),
        CheckConstraint(
            "status IN ('EARNED', 'REVOKED')",
            name="chk_volunteer_achievements_status",
        ),
    )

    volunteer_profile: Mapped["VolunteerProfile"] = relationship(
        "VolunteerProfile", back_populates="achievements"
    )
    definition: Mapped["AchievementDefinition"] = relationship(
        "AchievementDefinition", back_populates="awarded_achievements"
    )
    revoked_by: Mapped["User | None"] = relationship("User", foreign_keys=[revoked_by_user_id])


from src.models.events import Event  # noqa: E402
from src.models.users import User  # noqa: E402
from src.models.volunteers import VolunteerProfile  # noqa: E402
