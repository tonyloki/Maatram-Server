"""Centralized Digital Badge & Achievement Evaluation Engine."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from src.core.logging import get_logger
from src.models.admin import AuditLog
from src.models.communications import CommunicationJob
from src.models.events import Event, EventRegistration
from src.models.gamification import AchievementDefinition, PointTransaction, VolunteerAchievement
from src.models.notifications import DeviceToken
from src.models.volunteers import VolunteerProfile
from src.repositories.gamification_repo import gamification_repository
from src.services.notification_service import notification_service

logger = get_logger(__name__)


@dataclass(frozen=True)
class OfficialBadgeSpec:
    """Canonical specification for a mentor-approved digital badge."""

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
    criteria_config: dict[str, Any]
    sort_order: int


OFFICIAL_BADGE_CATALOGUE: tuple[OfficialBadgeSpec, ...] = (
    OfficialBadgeSpec(
        code="BDG-01",
        title="First Spark",
        description="Complete the 6-step registration and get approved by admin.",
        icon_url="assets/badges/01_first_spark_starter.png",
        category="Getting Started & Onboarding",
        tier="STARTER",
        criteria_type="ONBOARDING_APPROVED",
        criteria_threshold=Decimal("1.00"),
        target_unit="Profile",
        evaluation_scope="LIFETIME",
        criteria_config={"requires_application_approved": True},
        sort_order=1,
    ),
    OfficialBadgeSpec(
        code="BDG-02",
        title="Icebreaker",
        description="Register & attend your very first volunteer event.",
        icon_url="assets/badges/02_icebreaker_starter.png",
        category="Getting Started & Onboarding",
        tier="STARTER",
        criteria_type="FIRST_EVENT",
        criteria_threshold=Decimal("1.00"),
        target_unit="Events",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=2,
    ),
    OfficialBadgeSpec(
        code="BDG-03",
        title="Verified Changemaker",
        description="Complete your first 5 verified volunteer hours.",
        icon_url="assets/badges/03_verified_changemaker_bronze.png",
        category="Getting Started & Onboarding",
        tier="BRONZE",
        criteria_type="TOTAL_HOURS",
        criteria_threshold=Decimal("5.00"),
        target_unit="Hours",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=3,
    ),
    OfficialBadgeSpec(
        code="BDG-04",
        title="Helping Hand",
        description="Log 10 total verified hours.",
        icon_url="assets/badges/04_helping_hand_bronze.png",
        category="Volunteer Hours Milestones",
        tier="BRONZE",
        criteria_type="TOTAL_HOURS",
        criteria_threshold=Decimal("10.00"),
        target_unit="Hours",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=4,
    ),
    OfficialBadgeSpec(
        code="BDG-05",
        title="Heart of Gold",
        description="Log 25 total verified hours.",
        icon_url="assets/badges/05_heart_of_gold_silver.png",
        category="Volunteer Hours Milestones",
        tier="SILVER",
        criteria_type="TOTAL_HOURS",
        criteria_threshold=Decimal("25.00"),
        target_unit="Hours",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=5,
    ),
    OfficialBadgeSpec(
        code="BDG-06",
        title="Dedicated Pillar",
        description="Log 50 total verified hours.",
        icon_url="assets/badges/06_dedicated_pillar_gold.png",
        category="Volunteer Hours Milestones",
        tier="GOLD",
        criteria_type="TOTAL_HOURS",
        criteria_threshold=Decimal("50.00"),
        target_unit="Hours",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=6,
    ),
    OfficialBadgeSpec(
        code="BDG-07",
        title="Century Servant",
        description="Log 100 total verified hours.",
        icon_url="assets/badges/07_century_servant_platinum.png",
        category="Volunteer Hours Milestones",
        tier="PLATINUM",
        criteria_type="TOTAL_HOURS",
        criteria_threshold=Decimal("100.00"),
        target_unit="Hours",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=7,
    ),
    OfficialBadgeSpec(
        code="BDG-08",
        title="Point Collector",
        description="Earn 200 total points in the point ledger.",
        icon_url="assets/badges/08_point_collector_bronze.png",
        category="Points & Leaderboard",
        tier="BRONZE",
        criteria_type="TOTAL_POINTS",
        criteria_threshold=Decimal("200.00"),
        target_unit="Points",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=8,
    ),
    OfficialBadgeSpec(
        code="BDG-09",
        title="Momentum Maker",
        description="Earn 500 total points in the point ledger.",
        icon_url="assets/badges/09_momentum_maker_silver.png",
        category="Points & Leaderboard",
        tier="SILVER",
        criteria_type="TOTAL_POINTS",
        criteria_threshold=Decimal("500.00"),
        target_unit="Points",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=9,
    ),
    OfficialBadgeSpec(
        code="BDG-10",
        title="Top 10 Trailblazer",
        description="Finish a quarter in the Top 10 on the Leaderboard.",
        icon_url="assets/badges/10_top_10_trailblazer_gold.png",
        category="Points & Leaderboard",
        tier="GOLD",
        criteria_type="LEADERBOARD_RANK",
        criteria_threshold=Decimal("10.00"),
        target_unit="Rank (Top 10)",
        evaluation_scope="QUARTER",
        criteria_config={"max_rank": 10, "period": "QUARTER"},
        sort_order=10,
    ),
    OfficialBadgeSpec(
        code="BDG-11",
        title="Impact Champion",
        description="Reach #1 on the leaderboard.",
        icon_url="assets/badges/11_impact_champion_platinum.png",
        category="Points & Leaderboard",
        tier="PLATINUM",
        criteria_type="LEADERBOARD_RANK",
        criteria_threshold=Decimal("1.00"),
        target_unit="Rank (Top #1)",
        evaluation_scope="MONTH",
        criteria_config={"max_rank": 1, "period": "MONTH"},
        sort_order=11,
    ),
    OfficialBadgeSpec(
        code="BDG-12",
        title="Steady Stepper",
        description="Attend 1 event per month for 3 consecutive months.",
        icon_url="assets/badges/12_steady_stepper_bronze.png",
        category="Consistency & Streaks",
        tier="BRONZE",
        criteria_type="STREAK_MONTHS",
        criteria_threshold=Decimal("3.00"),
        target_unit="Months",
        evaluation_scope="ROLLING_PERIOD",
        criteria_config={"consecutive_months": 3},
        sort_order=12,
    ),
    OfficialBadgeSpec(
        code="BDG-13",
        title="Unstoppable",
        description="Attend at least 1 event per month for 6 consecutive months.",
        icon_url="assets/badges/13_unstoppable_silver.png",
        category="Consistency & Streaks",
        tier="SILVER",
        criteria_type="STREAK_MONTHS",
        criteria_threshold=Decimal("6.00"),
        target_unit="Months",
        evaluation_scope="ROLLING_PERIOD",
        criteria_config={"consecutive_months": 6},
        sort_order=13,
    ),
    OfficialBadgeSpec(
        code="BDG-14",
        title="Evergreen Volunteer",
        description="Attend at least 1 event per month for 12 consecutive months.",
        icon_url="assets/badges/14_evergreen_volunteer_gold.png",
        category="Consistency & Streaks",
        tier="GOLD",
        criteria_type="STREAK_MONTHS",
        criteria_threshold=Decimal("12.00"),
        target_unit="Months",
        evaluation_scope="ROLLING_PERIOD",
        criteria_config={"consecutive_months": 12},
        sort_order=14,
    ),
    OfficialBadgeSpec(
        code="BDG-15",
        title="Mentor's Touch",
        description="Participate in 3 events in School Visit, Mock Interviews, or Career Guidance Session.",
        icon_url="assets/badges/15_mentors_touch_silver.png",
        category="Event & Role Specific",
        tier="SILVER",
        criteria_type="CATEGORY_EVENTS",
        criteria_threshold=Decimal("3.00"),
        target_unit="Events",
        evaluation_scope="LIFETIME",
        criteria_config={"categories": ["SCHOOL_VISIT", "MOCK_INTERVIEW", "CAREER_GUIDANCE"]},
        sort_order=15,
    ),
    OfficialBadgeSpec(
        code="BDG-16",
        title="Event Dynamo",
        description="Volunteer across 3+ different Event categories.",
        icon_url="assets/badges/16_event_dynamo_silver.png",
        category="Event & Role Specific",
        tier="SILVER",
        criteria_type="EVENT_DIVERSITY",
        criteria_threshold=Decimal("3.00"),
        target_unit="Event Categories",
        evaluation_scope="LIFETIME",
        criteria_config={},
        sort_order=16,
    ),
    OfficialBadgeSpec(
        code="BDG-17",
        title="Early Bird",
        description="Sign up for an event within 24 hours of registration opening (3 times).",
        icon_url="assets/badges/17_early_bird_bronze.png",
        category="Event & Role Specific",
        tier="BRONZE",
        criteria_type="EARLY_REGISTRATION",
        criteria_threshold=Decimal("3.00"),
        target_unit="Sign-ups",
        evaluation_scope="LIFETIME",
        criteria_config={"within_hours": 24},
        sort_order=17,
    ),
    OfficialBadgeSpec(
        code="BDG-18",
        title="Campus Connector",
        description="Complete 3+ verified volunteering events representing your college or campus.",
        icon_url="assets/badges/18_campus_connector_gold.png",
        category="Event & Role Specific",
        tier="GOLD",
        criteria_type="ORGANIZATION_VOLUNTEERING",
        criteria_threshold=Decimal("3.00"),
        target_unit="Events",
        evaluation_scope="LIFETIME",
        criteria_config={"requires_campus_profile": True},
        sort_order=18,
    ),
    OfficialBadgeSpec(
        code="BDG-19",
        title="Corporate Catalyst",
        description="Complete 3+ Career Guidance Session events.",
        icon_url="assets/badges/19_corporate_catalyst_gold.png",
        category="Event & Role Specific",
        tier="GOLD",
        criteria_type="CATEGORY_EVENTS",
        criteria_threshold=Decimal("3.00"),
        target_unit="Career Guidance Events",
        evaluation_scope="LIFETIME",
        criteria_config={"categories": ["CAREER_GUIDANCE"]},
        sort_order=19,
    ),
)

BADGE_CATEGORY_ORDER: tuple[str, ...] = (
    "Getting Started & Onboarding",
    "Volunteer Hours Milestones",
    "Points & Leaderboard",
    "Consistency & Streaks",
    "Event & Role Specific",
)


class VolunteerMetricsSnapshot:
    """Computed real metrics for a volunteer from canonical database records."""

    def __init__(
        self,
        *,
        is_approved: bool,
        verified_events_count: int,
        verified_hours: Decimal,
        total_points: Decimal,
        distinct_categories: list[str],
        category_event_counts: dict[str, int],
        max_consecutive_months: int,
        early_registrations_count: int,
        has_campus_affiliation: bool,
        best_rank: int | None,
        current_rank: int | None,
    ) -> None:
        self.is_approved = is_approved
        self.verified_events_count = verified_events_count
        self.verified_hours = verified_hours
        self.total_points = total_points
        self.distinct_categories = distinct_categories
        self.category_event_counts = category_event_counts
        self.max_consecutive_months = max_consecutive_months
        self.early_registrations_count = early_registrations_count
        self.has_campus_affiliation = has_campus_affiliation
        self.best_rank = best_rank
        self.current_rank = current_rank


def _compute_max_consecutive_months(year_months: list[tuple[int, int]]) -> int:
    """Compute the longest consecutive monthly streak from (year, month) pairs."""
    if not year_months:
        return 0
    unique_months = sorted({y * 12 + (m - 1) for y, m in year_months})
    best = 1
    cur = 1
    for i in range(1, len(unique_months)):
        if unique_months[i] == unique_months[i - 1] + 1:
            cur += 1
            if cur > best:
                best = cur
        else:
            cur = 1
    return best


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _get_tz(tz_name: str | None) -> Any:
    """Resolve IANA timezone with deterministic IST fallback when tzdata is absent on Windows."""
    name = tz_name or "Asia/Kolkata"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, Exception):
        if name == "Asia/Kolkata":
            return timezone(timedelta(hours=5, minutes=30))
        return UTC


def _period_date_range(period_type: str, period_key: str) -> tuple[datetime, datetime]:
    """Resolve UTC start (inclusive) and end (exclusive) for Asia/Kolkata YYYY-MM or YYYY-Qn."""
    ist = _get_tz("Asia/Kolkata")
    if period_type == "MONTH":
        year_s, month_s = period_key.split("-")
        year, month = int(year_s), int(month_s)
        start = datetime(year, month, 1, tzinfo=ist).astimezone(UTC)
        end = (
            datetime(year + 1, 1, 1, tzinfo=ist)
            if month == 12
            else datetime(year, month + 1, 1, tzinfo=ist)
        ).astimezone(UTC)
        return start, end
    # QUARTER: YYYY-Q1 .. YYYY-Q4
    year_s, q_s = period_key.split("-Q")
    year, quarter = int(year_s), int(q_s)
    start_month = (quarter - 1) * 3 + 1
    start = datetime(year, start_month, 1, tzinfo=ist).astimezone(UTC)
    end_month = start_month + 3
    end = (
        datetime(year + 1, 1, 1, tzinfo=ist)
        if end_month > 12
        else datetime(year, end_month, 1, tzinfo=ist)
    ).astimezone(UTC)
    return start, end


class AchievementEngine:
    """Centralized strategy-based achievement evaluation & progress engine."""

    async def ensure_official_catalogue(self, db: AsyncSession) -> list[AchievementDefinition]:
        """Ensure all 19 mentor-specified badges exist in achievement_definitions."""
        existing_res = await db.execute(select(AchievementDefinition))
        existing_by_code = {d.code: d for d in existing_res.scalars().all()}

        # Deactivate legacy placeholder codes if present so only canonical 19 active badges show
        legacy_codes = {"FIRST_STEP", "DEDICATED_VOLUNTEER", "PILLAR_OF_MAATRAM", "CENTURION"}
        for legacy_code in legacy_codes:
            if legacy_code in existing_by_code and existing_by_code[legacy_code].is_active:
                existing_by_code[legacy_code].is_active = False

        for spec in OFFICIAL_BADGE_CATALOGUE:
            existing = existing_by_code.get(spec.code)
            if existing is None:
                defn = AchievementDefinition(
                    code=spec.code,
                    title=spec.title,
                    description=spec.description,
                    icon_url=spec.icon_url,
                    category=spec.category,
                    tier=spec.tier,
                    criteria_type=spec.criteria_type,
                    criteria_threshold=spec.criteria_threshold,
                    target_unit=spec.target_unit,
                    evaluation_scope=spec.evaluation_scope,
                    criteria_config=spec.criteria_config,
                    sort_order=spec.sort_order,
                    is_active=True,
                )
                db.add(defn)
                existing_by_code[spec.code] = defn
            else:
                # Keep mentor-specified metadata aligned without overwriting admin is_active toggle
                existing.title = spec.title
                existing.description = spec.description
                existing.icon_url = spec.icon_url
                existing.category = spec.category
                existing.tier = spec.tier
                existing.criteria_type = spec.criteria_type
                existing.criteria_threshold = spec.criteria_threshold
                existing.target_unit = spec.target_unit
                existing.evaluation_scope = spec.evaluation_scope
                existing.criteria_config = spec.criteria_config
                existing.sort_order = spec.sort_order

        await db.flush()
        stmt = (
            select(AchievementDefinition)
            .where(AchievementDefinition.code.in_([s.code for s in OFFICIAL_BADGE_CATALOGUE]))
            .order_by(AchievementDefinition.sort_order.asc())
        )
        return list((await db.execute(stmt)).scalars().all())

    async def collect_volunteer_metrics(
        self,
        db: AsyncSession,
        volunteer_profile_id: uuid.UUID,
        cycle_year: int | None = None,
    ) -> VolunteerMetricsSnapshot:
        """Compute canonical metrics for a volunteer from PostgreSQL records."""
        batch = await self._collect_metrics(
            db, [volunteer_profile_id], cycle_year, include_rank=True
        )
        if volunteer_profile_id in batch:
            return batch[volunteer_profile_id][1]
        return VolunteerMetricsSnapshot(
            is_approved=False,
            verified_events_count=0,
            verified_hours=Decimal(0),
            total_points=Decimal(0),
            distinct_categories=[],
            category_event_counts={},
            max_consecutive_months=0,
            early_registrations_count=0,
            has_campus_affiliation=False,
            best_rank=None,
            current_rank=None,
        )

    async def _collect_metrics(
        self,
        db: AsyncSession,
        ids: list[uuid.UUID],
        cycle_year: int | None,
        *,
        include_rank: bool,
    ) -> dict[uuid.UUID, tuple[uuid.UUID, VolunteerMetricsSnapshot]]:
        """Read one bounded group at a time, sharing historical queries across attendees."""
        profiles = (
            await db.scalars(
                select(VolunteerProfile)
                .where(VolunteerProfile.id.in_(ids))
                .options(
                    joinedload(VolunteerProfile.user),
                    joinedload(VolunteerProfile.student_profile),
                    joinedload(VolunteerProfile.alumni_profile),
                    selectinload(VolunteerProfile.applications),
                )
            )
        ).all()
        ledger = (
            select(
                PointTransaction.volunteer_profile_id,
                func.sum(PointTransaction.total_points),
                func.sum(PointTransaction.hours_credited),
                func.count(func.distinct(PointTransaction.event_id)).filter(
                    PointTransaction.transaction_type == "EVENT_COMPLETION"
                ),
            )
            .where(PointTransaction.volunteer_profile_id.in_(ids))
            .group_by(PointTransaction.volunteer_profile_id)
        )
        events = (
            select(
                PointTransaction.volunteer_profile_id,
                Event.id,
                Event.category,
                Event.start_time,
                Event.timezone,
            )
            .join(Event, PointTransaction.event_id == Event.id)
            .where(
                PointTransaction.volunteer_profile_id.in_(ids),
                PointTransaction.transaction_type == "EVENT_COMPLETION",
            )
            .distinct()
        )
        if cycle_year is not None:
            ledger = ledger.where(PointTransaction.cycle_year == cycle_year)
            events = events.where(PointTransaction.cycle_year == cycle_year)
        totals = {
            pid: (points, hours, completed)
            for pid, points, hours, completed in (await db.execute(ledger)).all()
        }
        categories: dict[uuid.UUID, dict[str, int]] = {}
        months: dict[uuid.UUID, list[tuple[int, int]]] = {}
        for pid, _, category, start_dt, zone in (await db.execute(events)).all():
            counts = categories.setdefault(pid, {})
            counts[category] = counts.get(category, 0) + 1
            local = _as_utc(start_dt).astimezone(_get_tz(zone))
            months.setdefault(pid, []).append((local.year, local.month))

        reg_stmt = (
            select(
                EventRegistration.volunteer_profile_id,
                EventRegistration.event_id,
                EventRegistration.created_at,
                Event.created_at,
            )
            .join(Event, EventRegistration.event_id == Event.id)
            .where(
                EventRegistration.volunteer_profile_id.in_(ids),
                EventRegistration.status.notin_(("WITHDRAWN", "DECLINED")),
            )
        )
        if cycle_year is not None:
            start_y = datetime(cycle_year, 1, 1, tzinfo=UTC)
            end_y = datetime(cycle_year + 1, 1, 1, tzinfo=UTC)
            reg_stmt = reg_stmt.where(
                EventRegistration.created_at >= start_y,
                EventRegistration.created_at < end_y,
            )
        reg_rows = (await db.execute(reg_stmt)).all()

        # Look up publication timestamps from AuditLog if an event transitioned from DRAFT -> PUBLISHED
        event_ids = {str(r[1]) for r in reg_rows}
        published_at_map: dict[str, datetime] = {}
        if event_ids:
            pub_stmt = (
                select(AuditLog.resource_id, AuditLog.created_at, AuditLog.new_state)
                .where(
                    AuditLog.resource_id.in_(event_ids),
                    AuditLog.action.in_(("EVENT_PUBLISHED", "EVENT_STATUS_CHANGED")),
                )
                .order_by(AuditLog.created_at.asc())
            )
            for res_id, pub_dt, new_state in (await db.execute(pub_stmt)).all():
                if res_id not in published_at_map and isinstance(new_state, dict):
                    if new_state.get("status") == "PUBLISHED":
                        published_at_map[res_id] = pub_dt

        early: dict[uuid.UUID, set[uuid.UUID]] = {}
        for pid, event_id, registered, created in reg_rows:
            opened = published_at_map.get(str(event_id), created)
            if (
                registered
                and opened
                and timedelta(0) <= _as_utc(registered) - _as_utc(opened) <= timedelta(hours=24)
            ):
                early.setdefault(pid, set()).add(event_id)

        ranks = (
            await gamification_repository.get_public_ranks(
                db, ids, cycle_year or datetime.now(UTC).year
            )
            if include_rank
            else {}
        )
        snapshots: dict[uuid.UUID, tuple[uuid.UUID, VolunteerMetricsSnapshot]] = {}
        for vp in profiles:
            approved = bool(vp.user and vp.user.status == "APPROVED") and (
                not vp.applications
                or any(
                    app.status == "APPROVED" and (app.current_stage or 0) >= 6
                    for app in vp.applications
                )
            )
            campus = bool(
                (vp.student_profile and vp.student_profile.college_name)
                or (vp.alumni_profile and vp.alumni_profile.college_name)
            )
            points, hours, completed = totals.get(vp.id, (Decimal(0), Decimal(0), 0))
            counts = categories.get(vp.id, {})
            snapshots[vp.id] = (
                vp.user_id,
                VolunteerMetricsSnapshot(
                    is_approved=approved,
                    verified_events_count=completed,
                    verified_hours=hours,
                    total_points=points,
                    distinct_categories=sorted(counts),
                    category_event_counts=counts,
                    max_consecutive_months=_compute_max_consecutive_months(months.get(vp.id, [])),
                    early_registrations_count=len(early.get(vp.id, set())),
                    has_campus_affiliation=campus,
                    best_rank=ranks.get(vp.id),
                    current_rank=ranks.get(vp.id),
                ),
            )
        return snapshots

    def evaluate_definition(
        self,
        defn: AchievementDefinition,
        metrics: VolunteerMetricsSnapshot,
    ) -> tuple[bool, Decimal, float, dict[str, Any]]:
        """Evaluate a single badge definition against volunteer metrics."""
        threshold = Decimal(str(defn.criteria_threshold))
        ctype = defn.criteria_type
        cfg = defn.criteria_config or {}
        current_val = Decimal("0.00")
        is_eligible = False
        evidence: dict[str, Any] = {}

        if ctype == "ONBOARDING_APPROVED":
            current_val = Decimal("1.00") if metrics.is_approved else Decimal("0.00")
            is_eligible = metrics.is_approved
            evidence = {"account_approved": metrics.is_approved}

        elif ctype in ("FIRST_EVENT", "TOTAL_EVENTS"):
            current_val = Decimal(metrics.verified_events_count)
            is_eligible = current_val >= threshold
            evidence = {"verified_events_count": metrics.verified_events_count}

        elif ctype == "TOTAL_HOURS":
            current_val = metrics.verified_hours
            is_eligible = current_val >= threshold
            evidence = {"verified_hours": str(metrics.verified_hours)}

        elif ctype == "TOTAL_POINTS":
            current_val = metrics.total_points
            is_eligible = current_val >= threshold
            evidence = {"total_points": str(metrics.total_points)}

        elif ctype == "STREAK_MONTHS" or ctype == "STREAK":
            current_val = Decimal(metrics.max_consecutive_months)
            is_eligible = current_val >= threshold
            evidence = {"consecutive_months": metrics.max_consecutive_months}

        elif ctype == "CATEGORY_EVENTS":
            target_cats = cfg.get("categories") or []
            matched = sum(metrics.category_event_counts.get(c, 0) for c in target_cats)
            current_val = Decimal(matched)
            is_eligible = current_val >= threshold
            evidence = {"categories": target_cats, "matched_events": matched}

        elif ctype == "EVENT_DIVERSITY":
            current_val = Decimal(len(metrics.distinct_categories))
            is_eligible = current_val >= threshold
            evidence = {"distinct_categories": metrics.distinct_categories}

        elif ctype == "EARLY_REGISTRATION":
            current_val = Decimal(metrics.early_registrations_count)
            is_eligible = current_val >= threshold
            evidence = {"early_signups": metrics.early_registrations_count}

        elif ctype == "ORGANIZATION_VOLUNTEERING":
            if metrics.has_campus_affiliation:
                current_val = Decimal(metrics.verified_events_count)
                is_eligible = current_val >= threshold
            else:
                current_val = Decimal("0.00")
                is_eligible = False
            evidence = {
                "has_campus_affiliation": metrics.has_campus_affiliation,
                "verified_events_count": metrics.verified_events_count,
            }

        elif ctype == "LEADERBOARD_RANK":
            # Rank badges are awarded via period evaluation or live rank check
            if metrics.current_rank is not None:
                current_val = Decimal(metrics.current_rank)
                is_eligible = metrics.current_rank <= int(threshold)
            else:
                current_val = Decimal("0.00")
                is_eligible = False
            evidence = {"rank": metrics.current_rank}

        # Progress percentage calculation (0.0 to 100.0)
        if ctype == "LEADERBOARD_RANK":
            if is_eligible:
                progress = 100.0
            elif metrics.current_rank is not None and metrics.current_rank > 0:
                progress = round(min(99.0, (float(threshold) / float(metrics.current_rank)) * 100.0), 1)
            else:
                progress = 0.0
        elif threshold > Decimal("0.00"):
            raw_pct = float(current_val / threshold) * 100.0
            progress = round(min(100.0, max(0.0, raw_pct)), 1)
        else:
            progress = 100.0 if is_eligible else 0.0

        return is_eligible, current_val, progress, evidence

    async def _notify_badge_unlocked(
        self,
        db: AsyncSession,
        user_id: uuid.UUID | None,
        defn: AchievementDefinition,
        evaluation_period: str = "LIFETIME",
    ) -> None:
        """Persist in-app notification and transactional outbox PUSH jobs without failing the award."""
        if user_id is None:
            return
        title = f"Badge Unlocked: {defn.title}"
        message = f"Congratulations! You earned the {defn.tier.title()} badge '{defn.title}'."
        action_url = f"/achievements/{defn.id}"
        try:
            async with db.begin_nested():
                await notification_service.create_in_app_notification(
                    db=db,
                    user_id=user_id,
                    title=title,
                    message=message,
                    type="ACHIEVEMENT_UNLOCKED",
                    action_url=action_url,
                    dispatch_push=False,
                )

                # Enqueue transactional outbox PUSH jobs for active device tokens
                tokens = (
                    await db.execute(
                        select(DeviceToken.fcm_token).where(
                            DeviceToken.user_id == user_id,
                            DeviceToken.is_active.is_(True),
                        )
                    )
                ).scalars().all()
                for fcm_token in tokens:
                    token_hash = hashlib.sha256(fcm_token.encode("utf-8")).hexdigest()
                    idem_key = f"badge_push_{defn.id}_{user_id}_{evaluation_period}_{token_hash}"
                    exists = (
                        await db.execute(
                            select(CommunicationJob.id).where(
                                CommunicationJob.idempotency_key == idem_key
                            )
                        )
                    ).scalar_one_or_none()
                    if exists is None:
                        db.add(
                            CommunicationJob(
                                channel="PUSH",
                                recipient=fcm_token,
                                template_name="ACHIEVEMENT_UNLOCKED",
                                payload={
                                    "title": title,
                                    "body": message,
                                    "data": {
                                        "type": "ACHIEVEMENT_UNLOCKED",
                                        "action_url": action_url,
                                        "badge_id": str(defn.id),
                                        "badge_code": defn.code,
                                    },
                                },
                                idempotency_key=idem_key,
                                status="PENDING",
                            )
                        )
        except Exception as exc:
            logger.warning("Failed to dispatch achievement notification for %s: %s", defn.code, exc)

    async def evaluate_volunteer(
        self,
        db: AsyncSession,
        volunteer_profile_id: uuid.UUID,
        *,
        include_leaderboard_rank: bool = False,
        trigger_source: str = "SYSTEM",
        definitions: list[AchievementDefinition] | None = None,
    ) -> int:
        """Evaluate all active non-period (and optionally rank) badges for a volunteer."""
        if definitions is None:
            definitions = await self.ensure_official_catalogue(db)
        return await self.evaluate_volunteers(
            db,
            [volunteer_profile_id],
            definitions=definitions,
            include_leaderboard_rank=include_leaderboard_rank,
            trigger_source=trigger_source,
        )

    async def evaluate_volunteers(
        self,
        db: AsyncSession,
        profile_ids: list[uuid.UUID],
        *,
        definitions: list[AchievementDefinition],
        include_leaderboard_rank: bool = False,
        trigger_source: str,
    ) -> int:
        total = 0
        unique_ids = list(dict.fromkeys(profile_ids))
        for start in range(0, len(unique_ids), 100):
            ids = unique_ids[start : start + 100]
            snapshots = await self._collect_metrics(
                db, ids, None, include_rank=include_leaderboard_rank
            )
            existing = select(
                VolunteerAchievement.volunteer_profile_id, VolunteerAchievement.achievement_id
            ).where(
                VolunteerAchievement.volunteer_profile_id.in_(ids),
                VolunteerAchievement.evaluation_period == "LIFETIME",
            )
            earned: dict[uuid.UUID, set[tuple[uuid.UUID, str]]] = {}
            for pid, badge_id in (await db.execute(existing)).all():
                earned.setdefault(pid, set()).add((badge_id, "LIFETIME"))
            for pid, (user_id, metrics) in snapshots.items():
                total += await self._award_eligible(
                    db,
                    pid,
                    user_id,
                    metrics,
                    definitions,
                    earned.get(pid, set()),
                    include_leaderboard_rank,
                    trigger_source,
                )
        return total

    async def _award_eligible(
        self,
        db: AsyncSession,
        volunteer_profile_id: uuid.UUID,
        vp_user_id: uuid.UUID,
        metrics: VolunteerMetricsSnapshot,
        definitions: list[AchievementDefinition],
        existing_keys: set[tuple[uuid.UUID, str]],
        include_leaderboard_rank: bool,
        trigger_source: str,
    ) -> int:
        awarded_count = 0
        for defn in definitions:
            if not defn.is_active:
                continue
            if defn.criteria_type == "LEADERBOARD_RANK" and not include_leaderboard_rank:
                continue

            period_key = "LIFETIME"
            if (defn.id, period_key) in existing_keys:
                continue

            is_eligible, current_val, _pct, evidence = self.evaluate_definition(defn, metrics)
            if is_eligible:
                evidence["trigger_source"] = trigger_source
                try:
                    async with db.begin_nested():
                        badge = VolunteerAchievement(
                            volunteer_profile_id=volunteer_profile_id,
                            achievement_id=defn.id,
                            awarded_at=datetime.now(UTC),
                            achievement_value=current_val,
                            evaluation_period=period_key,
                            evidence_metadata=evidence,
                            status="EARNED",
                        )
                        db.add(badge)
                        await db.flush()
                    existing_keys.add((defn.id, period_key))
                    awarded_count += 1
                    await self._notify_badge_unlocked(db, vp_user_id, defn)
                except IntegrityError:
                    # Concurrent worker already persisted this award
                    existing_keys.add((defn.id, period_key))

        return awarded_count

    async def evaluate_period_leaderboard_badges(
        self,
        db: AsyncSession,
        period_type: str,
        period_key: str,
    ) -> int:
        """Evaluate and award Top 10 / #1 leaderboard badges for a finalized month or quarter."""
        definitions = await self.ensure_official_catalogue(db)
        start_dt, end_dt = _period_date_range(period_type, period_key)

        rank_stmt = (
            select(
                PointTransaction.volunteer_profile_id,
                func.coalesce(func.sum(PointTransaction.total_points), Decimal("0.00")).label("pts"),
                func.min(PointTransaction.created_at).label("first_at"),
            )
            .where(
                PointTransaction.created_at >= start_dt,
                PointTransaction.created_at < end_dt,
            )
            .group_by(PointTransaction.volunteer_profile_id)
            .having(func.sum(PointTransaction.total_points) > Decimal("0.00"))
            .order_by(
                func.sum(PointTransaction.total_points).desc(),
                func.min(PointTransaction.created_at).asc(),
                PointTransaction.volunteer_profile_id.asc(),
            )
        )
        ranked_rows = (await db.execute(rank_stmt)).all()
        if not ranked_rows:
            return 0

        target_defs = [
            d
            for d in definitions
            if d.is_active
            and d.criteria_type == "LEADERBOARD_RANK"
            and d.evaluation_scope == period_type
        ]
        if not target_defs:
            return 0

        vp_ids = [row[0] for row in ranked_rows]
        vp_user_rows = (
            await db.execute(
                select(VolunteerProfile.id, VolunteerProfile.user_id).where(
                    VolunteerProfile.id.in_(vp_ids)
                )
            )
        ).all()
        vp_user_map = {r[0]: r[1] for r in vp_user_rows}

        awards_granted = 0
        for defn in target_defs:
            max_rank = int(defn.criteria_threshold)
            for idx, (vp_id, pts, _first_at) in enumerate(ranked_rows):
                rank = idx + 1
                if rank > max_rank:
                    break

                chk_stmt = select(VolunteerAchievement).where(
                    VolunteerAchievement.volunteer_profile_id == vp_id,
                    VolunteerAchievement.achievement_id == defn.id,
                    VolunteerAchievement.evaluation_period == period_key,
                )
                if (await db.execute(chk_stmt)).scalar_one_or_none():
                    continue

                try:
                    async with db.begin_nested():
                        badge = VolunteerAchievement(
                            volunteer_profile_id=vp_id,
                            achievement_id=defn.id,
                            awarded_at=datetime.now(UTC),
                            achievement_value=Decimal(rank),
                            evaluation_period=period_key,
                            evidence_metadata={
                                "period_type": period_type,
                                "period_key": period_key,
                                "rank": rank,
                                "period_points": str(pts),
                            },
                            status="EARNED",
                        )
                        db.add(badge)
                        await db.flush()
                    awards_granted += 1
                    await self._notify_badge_unlocked(
                        db, vp_user_map.get(vp_id), defn, evaluation_period=period_key
                    )
                except IntegrityError:
                    continue

        return awards_granted


achievement_engine = AchievementEngine()
