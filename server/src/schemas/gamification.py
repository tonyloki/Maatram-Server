"""Gamification, Decimal Points & Leaderboards Pydantic schemas."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.common import BaseSchema


class EventCompletionRequest(BaseSchema):
    """Public recap and the admin's registered, shareable event photograph."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    event_description: str = Field(min_length=1, max_length=900, pattern=r"^[^\x00]+$")
    event_image_id: uuid.UUID


class AttendeeCompletionPreview(BaseSchema):
    """Preview metrics for a single event attendee prior to finalization."""

    volunteer_profile_id: uuid.UUID
    volunteer_name: str
    category: str
    attendance_status: str
    duration_minutes: int | None
    hours_credited: Decimal = Decimal("0.00")
    event_points: Decimal = Decimal("0.00")
    hour_points: Decimal = Decimal("0.00")
    total_points: Decimal = Decimal("0.00")
    is_qualifying: bool = False
    warnings: list[str] = Field(default_factory=list)


class EventCompletionPreviewResponse(BaseSchema):
    """Comprehensive preview of point awards and communication jobs prior to event finalization."""

    event_id: uuid.UUID
    event_title: str
    event_status: str
    total_selected: int
    total_attended: int
    total_incomplete: int
    total_absent: int
    total_hours_credited: Decimal = Decimal("0.00")
    total_points_to_award: Decimal = Decimal("0.00")
    thank_you_recipients_count: int
    attendees: list[AttendeeCompletionPreview]
    draft_linkedin_copy: str
    attended_count: int | None = None
    total_hours_to_credit: Decimal | None = None
    warnings: list[str] = Field(default_factory=list)


class EventCompletionResponse(BaseSchema):
    """Result of atomic event completion and gamification point allocation."""

    event_id: uuid.UUID
    status: str
    completed_at: datetime
    total_volunteers_awarded: int
    total_points_awarded: Decimal = Decimal("0.00")
    total_hours_credited: Decimal = Decimal("0.00")
    outbox_jobs_created: int
    achievements_awarded_count: int
    volunteers_awarded: int | None = None


class PointTransactionResponse(BaseSchema):
    """Single item in the immutable point transactions ledger."""

    id: uuid.UUID
    volunteer_profile_id: uuid.UUID
    event_id: uuid.UUID | None = None
    related_transaction_id: uuid.UUID | None = None
    event_points: Decimal = Decimal("0.00")
    hour_points: Decimal = Decimal("0.00")
    total_points: Decimal = Decimal("0.00")
    hours_credited: Decimal = Decimal("0.00")
    transaction_type: str
    reason: str | None = None
    cycle_year: int
    created_at: datetime


class PointLedgerResponse(BaseSchema):
    """Paginated collection of ledger point transactions."""

    items: list[PointTransactionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    net_points: Decimal = Decimal("0.00")


class PointAdjustmentRequest(BaseModel):
    """Payload for administrative compensating point ledger adjustments."""

    model_config = ConfigDict(str_strip_whitespace=True)

    volunteer_profile_id: uuid.UUID
    event_id: uuid.UUID | None = None
    related_transaction_id: uuid.UUID | None = None
    event_points: Decimal = Field(default=Decimal("0.00"), description="Event points delta")
    hour_points: Decimal = Field(default=Decimal("0.00"), description="Hour points delta")
    hours_credited: Decimal = Field(default=Decimal("0.00"), description="Credited hours delta")
    reason: str = Field(
        ...,
        min_length=10,
        max_length=1000,
        description="Mandatory justification for compensating adjustment",
    )
    cycle_year: int | None = None


class GamificationSummaryResponse(BaseSchema):
    """Volunteer gamification overview (points, hours, events, badges)."""

    volunteer_profile_id: uuid.UUID
    total_points: Decimal = Decimal("0.00")
    total_hours: Decimal = Decimal("0.00")
    completed_events_count: int = 0
    badges_earned_count: int = 0
    active_badges_unlocked: int = 0
    active_badges_total: int = 0
    rank: int | None = None
    cycle_year: int


class LeaderboardItemResponse(BaseSchema):
    """Single entry in multi-tier leaderboard rankings."""

    rank: int
    volunteer_profile_id: uuid.UUID | None = None
    volunteer_name: str
    category: str
    total_points: Decimal = Decimal("0.00")
    events_attended: int = 0
    total_hours: Decimal = Decimal("0.00")
    is_anonymous: bool = False
    avatar_url: str | None = None


class LeaderboardResponse(BaseSchema):
    """Paginated leaderboard ranking response."""

    cycle_year: int
    category: str
    items: list[LeaderboardItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class AchievementDefinitionResponse(BaseSchema):
    """Achievement badge definition, earned status, and dynamic progress."""

    id: uuid.UUID
    code: str
    title: str
    description: str
    icon_url: str
    category: str
    tier: str = "BRONZE"
    criteria_type: str
    criteria_threshold: Decimal
    target_unit: str = "Count"
    evaluation_scope: str = "LIFETIME"
    criteria_config: dict[str, Any] = Field(default_factory=dict)
    sort_order: int = 0
    is_active: bool
    is_earned: bool = False
    awarded_at: datetime | None = None
    award_id: uuid.UUID | None = None
    award_status: str | None = None
    evaluation_period: str | None = None
    achievement_value: Decimal | None = None
    current_value: Decimal = Decimal("0.00")
    progress_percent: float = 0.0
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)


class VolunteerAchievementsListResponse(BaseSchema):
    """List of all available and earned achievements for a volunteer."""

    items: list[AchievementDefinitionResponse]
    total_earned: int
    total_available: int
    cycle_year: int | None = None
    categories: list[str] = Field(default_factory=list)


class AdminAchievementUpdateRequest(BaseModel):
    """Admin payload to activate or deactivate a badge definition."""

    is_active: bool


class AdminBadgeAwardItem(BaseSchema):
    """Individual volunteer award record for admin inspection."""

    award_id: uuid.UUID
    volunteer_profile_id: uuid.UUID
    volunteer_name: str
    volunteer_email: str
    badge_id: uuid.UUID
    badge_code: str
    badge_title: str
    awarded_at: datetime
    achievement_value: Decimal | None = None
    evaluation_period: str
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)
    status: str
    revoked_at: datetime | None = None
    revocation_reason: str | None = None


class AdminBadgeAwardsListResponse(BaseSchema):
    """Paginated award history for a badge definition."""

    items: list[AdminBadgeAwardItem]
    total: int
    page: int
    page_size: int


class AdminRevokeAwardRequest(BaseModel):
    """Audited correction payload to revoke an erroneous badge award."""

    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(..., min_length=5, max_length=500)


class AdminAchievementCatalogueItem(BaseSchema):
    """Admin view of a badge definition with aggregate award count."""

    id: uuid.UUID
    code: str
    title: str
    description: str
    icon_url: str
    category: str
    tier: str
    criteria_type: str
    criteria_threshold: Decimal
    target_unit: str
    evaluation_scope: str
    criteria_config: dict[str, Any] = Field(default_factory=dict)
    sort_order: int
    is_active: bool
    total_awarded_count: int = 0
    created_at: datetime
    updated_at: datetime


class AdminAchievementCatalogueResponse(BaseSchema):
    """Full badge catalogue for administrators."""

    items: list[AdminAchievementCatalogueItem]
    total: int


class PeriodEvaluationRequest(BaseModel):
    """Trigger periodic ranking/streak evaluation for a specific month or quarter."""

    period_type: str = Field(default="QUARTER", pattern="^(MONTH|QUARTER)$")
    period_key: str | None = Field(default=None, description="e.g. 2026-Q4 or 2026-12")


class PeriodEvaluationResponse(BaseSchema):
    """Summary of periodic achievement evaluation run."""

    period_type: str
    period_key: str
    awards_granted: int


class AdminAchievementOverviewResponse(BaseSchema):
    """Aggregate overview metrics for the Admin Digital Badge dashboard."""

    total_definitions: int
    active_definitions: int
    inactive_definitions: int
    total_awards: int
    revoked_awards: int
    monthly_awards: int
    quarterly_awards: int
    awards_by_tier: dict[str, int]
    recent_unlocks: list[AdminBadgeAwardItem]
