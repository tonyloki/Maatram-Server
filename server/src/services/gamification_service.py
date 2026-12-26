"""Gamification Engine, Decimal Points & Leaderboards domain service."""

import re
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.cache import cache
from src.core.config import settings
from src.core.exceptions import DomainException, ForbiddenException, NotFoundException
from src.integrations.cloudinary_client import cloudinary_client
from src.models.admin import AuditLog
from src.models.attendance import AttendanceRecord
from src.models.communications import CommunicationJob
from src.models.events import Event, EventRegistration
from src.models.gamification import AchievementDefinition, PointTransaction, VolunteerAchievement
from src.models.users import User
from src.models.volunteers import VolunteerProfile
from src.repositories.event_repo import event_repository
from src.repositories.gamification_repo import gamification_repository
from src.repositories.media_repo import media_repository
from src.schemas.gamification import (
    AchievementDefinitionResponse,
    AdminAchievementCatalogueItem,
    AdminAchievementCatalogueResponse,
    AdminAchievementOverviewResponse,
    AdminBadgeAwardItem,
    AdminBadgeAwardsListResponse,
    AttendeeCompletionPreview,
    EventCompletionPreviewResponse,
    EventCompletionRequest,
    EventCompletionResponse,
    GamificationSummaryResponse,
    LeaderboardItemResponse,
    LeaderboardResponse,
    PeriodEvaluationResponse,
    PointAdjustmentRequest,
    PointLedgerResponse,
    PointTransactionResponse,
    VolunteerAchievementsListResponse,
)
from src.services.achievement_engine import BADGE_CATEGORY_ORDER, achievement_engine


class GamificationService:
    """Core domain logic for exact decimal point scoring, append-only ledgers, event finalization, and leaderboards."""

    def _record_audit_log(
        self,
        db: AsyncSession,
        actor_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str,
        old_state: dict[str, Any] | None = None,
        new_state: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> None:
        """Record an immutable audit log entry."""
        log = AuditLog(
            actor_user_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            old_state=old_state,
            new_state=new_state,
            reason=reason,
        )
        db.add(log)

    def calculate_hours_credited(self, duration_minutes: int | None) -> Decimal:
        """Calculate credited hours from raw minutes using 2-decimal ROUND_HALF_UP."""
        if duration_minutes is None or duration_minutes <= 0:
            return Decimal("0.00")
        raw_hours = Decimal(duration_minutes) / Decimal(60)
        return raw_hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def calculate_scoring(
        self, duration_minutes: int | None, is_qualifying: bool = True
    ) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        """Calculate authoritative points P = (E * 10) + (H * 2).

        Returns:
            (event_points, hour_points, total_points, hours_credited)
        """
        if duration_minutes is None or duration_minutes <= 0:
            return Decimal("0.00"), Decimal("0.00"), Decimal("0.00"), Decimal("0.00")

        hours_credited = self.calculate_hours_credited(duration_minutes)
        event_points = Decimal("10.00") if is_qualifying else Decimal("0.00")
        hour_points = (hours_credited * Decimal("2.00")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total_points = event_points + hour_points
        return event_points, hour_points, total_points, hours_credited

    async def get_completion_preview(
        self, db: AsyncSession, event_id: uuid.UUID, current_user: User
    ) -> EventCompletionPreviewResponse:
        """Generate dry-run completion preview with calculated decimal points and warnings."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Only administrators can view event completion preview.")

        event = await event_repository.get_by_id(db, event_id)
        if not event:
            raise NotFoundException("Event not found.")

        # Query all SELECTED registrations with eager relations
        stmt = (
            select(EventRegistration)
            .where(
                EventRegistration.event_id == event_id,
                EventRegistration.status == "SELECTED",
            )
            .options(
                selectinload(EventRegistration.volunteer_profile).selectinload(
                    VolunteerProfile.user
                ),
                selectinload(EventRegistration.volunteer_profile).selectinload(
                    VolunteerProfile.consent_record
                ),
                selectinload(EventRegistration.attendance),
            )
        )
        reg_res = await db.execute(stmt)
        registrations = list(reg_res.scalars().all())

        total_selected = len(registrations)
        total_attended = 0
        total_incomplete = 0
        total_absent = 0
        total_hours = Decimal("0.00")
        total_points = Decimal("0.00")
        thank_you_count = 0
        attendee_previews: list[AttendeeCompletionPreview] = []

        for reg in registrations:
            vp = reg.volunteer_profile
            vol_name = f"{vp.first_name} {vp.last_name}" if vp else "Unknown Volunteer"
            category = vp.category if vp else "STUDENT"
            att = reg.attendance
            warnings: list[str] = []

            if not att:
                total_absent += 1
                warnings.append("Volunteer did not check in; will be marked ABSENT with 0 points.")
                attendee_previews.append(
                    AttendeeCompletionPreview(
                        volunteer_profile_id=reg.volunteer_profile_id,
                        volunteer_name=vol_name,
                        category=category,
                        attendance_status="ABSENT",
                        duration_minutes=None,
                        hours_credited=Decimal("0.00"),
                        event_points=Decimal("0.00"),
                        hour_points=Decimal("0.00"),
                        total_points=Decimal("0.00"),
                        is_qualifying=False,
                        warnings=warnings,
                    )
                )
                continue

            if att.status == "IN_PROGRESS":
                total_incomplete += 1
                warnings.append(
                    "Missing check-out; will be marked INCOMPLETE with 0 hours unless checked out or corrected."
                )
                attendee_previews.append(
                    AttendeeCompletionPreview(
                        volunteer_profile_id=reg.volunteer_profile_id,
                        volunteer_name=vol_name,
                        category=category,
                        attendance_status="INCOMPLETE",
                        duration_minutes=None,
                        hours_credited=Decimal("0.00"),
                        event_points=Decimal("0.00"),
                        hour_points=Decimal("0.00"),
                        total_points=Decimal("0.00"),
                        is_qualifying=False,
                        warnings=warnings,
                    )
                )
                continue

            if att.status == "COMPLETED":
                dur = att.duration_minutes or 0
                is_qual = dur >= settings.EVENT_QUALIFICATION_MIN_MINUTES
                if not is_qual:
                    warnings.append(
                        f"Duration {dur} mins is below qualifying threshold ({settings.EVENT_QUALIFICATION_MIN_MINUTES} mins); 0 event attendance points awarded."
                    )
                ev_pts, hr_pts, tot_pts, hrs = self.calculate_scoring(dur, is_qualifying=is_qual)
                total_attended += 1
                total_hours += hrs
                total_points += tot_pts

                # Check thank-you email consent
                if dur > 0 and vp and vp.user and vp.consent_record and vp.consent_record.thank_you_emails:
                    thank_you_count += 1

                attendee_previews.append(
                    AttendeeCompletionPreview(
                        volunteer_profile_id=reg.volunteer_profile_id,
                        volunteer_name=vol_name,
                        category=category,
                        attendance_status="COMPLETED",
                        duration_minutes=dur,
                        hours_credited=hrs,
                        event_points=ev_pts,
                        hour_points=hr_pts,
                        total_points=tot_pts,
                        is_qualifying=is_qual,
                        warnings=warnings,
                    )
                )

        draft_linkedin = (
            f"Proud of our passionate volunteers who contributed {total_hours} service hours "
            f"at '{event.title}'! Together, we empower underprivileged students through education "
            f"and mentorship. Thank you for championing social change with Maatram Foundation. "
            f"#MaatramVolunteering #SocialImpact #EducationForAll"
        )

        all_warnings: list[str] = []
        for att_prev in attendee_previews:
            all_warnings.extend(att_prev.warnings)

        return EventCompletionPreviewResponse(
            event_id=event.id,
            event_title=event.title,
            event_status=event.status,
            total_selected=total_selected,
            total_attended=total_attended,
            total_incomplete=total_incomplete,
            total_absent=total_absent,
            total_hours_credited=total_hours,
            total_points_to_award=total_points,
            thank_you_recipients_count=thank_you_count,
            attendees=attendee_previews,
            draft_linkedin_copy=draft_linkedin,
            attended_count=total_attended,
            total_hours_to_credit=total_hours,
            warnings=all_warnings,
        )

    async def _completion_image(self, db: AsyncSession, asset_id: uuid.UUID, actor: User) -> str:
        asset = await media_repository.lock_asset(db, asset_id)
        if not asset or asset.uploaded_by_user_id != actor.id:
            raise NotFoundException("Upload an event image with your administrator account.")
        if asset.delete_requested_at is not None or asset.asset_type != "EVENT_COVER":
            raise DomainException(
                "Choose a new event image.", status_code=400, code="INVALID_EVENT_IMAGE"
            )
        cloudinary_client.validate_byte_size(asset.byte_size)
        prefix = f"https://res.cloudinary.com/{cloudinary_client.cloud_name}/image/upload/"
        folder = f"maatram/event_covers/{actor.id}/"
        if (
            asset.format not in {"jpg", "jpeg", "png", "webp"}
            or not re.fullmatch(re.escape(folder) + r"[A-Za-z0-9_-]+", asset.public_id)
            or not re.fullmatch(
                re.escape(prefix)
                + r"(?:v[0-9]+/)?"
                + re.escape(f"{asset.public_id}.{asset.format}"),
                asset.secure_url,
            )
            or await media_repository.has_gallery_links(db, asset.id)
        ):
            raise DomainException(
                "Upload a shareable JPG, PNG or WebP event image.",
                status_code=400,
                code="INVALID_EVENT_IMAGE",
            )
        return asset.secure_url

    async def complete_and_award_event(
        self,
        db: AsyncSession,
        event_id: uuid.UUID,
        current_user: User,
        payload: EventCompletionRequest,
    ) -> EventCompletionResponse:
        """Atomic event completion finalization with row lock, exactly-once ledger insertion, and outbox jobs."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Only administrators can finalize event completion.")

        # Pessimistic row-level lock on event record
        stmt = select(Event).where(Event.id == event_id).with_for_update()
        res = await db.execute(stmt)
        event = res.scalar_one_or_none()

        if not event:
            raise NotFoundException("Event not found.")

        # Idempotency / Exactly-Once check: verify no point_transactions already exist
        already_awarded = await gamification_repository.has_awarded_event_points(db, event_id)
        if already_awarded or event.completion_image_id is not None:
            raise DomainException(
                "Gamification points have already been awarded for this event.",
                status_code=400,
                code="POINTS_ALREADY_AWARDED",
            )

        # Legacy completed records may have no awards or recap.
        previous_status = event.status
        if event.status not in ("COMPLETED", "ONGOING", "REGISTRATION_CLOSED", "PUBLISHED"):
            raise DomainException(
                f"Cannot complete event in '{event.status}' status.",
                status_code=400,
                code="INVALID_STATE_TRANSITION",
            )

        image_url = await self._completion_image(db, payload.event_image_id, current_user)
        event.completion_description = payload.event_description
        event.completion_image_id = payload.event_image_id
        event.status = "COMPLETED"

        # Ensure default achievement definitions exist
        await gamification_repository.seed_default_achievements_if_empty(db)

        from src.services.achievement_engine import _get_tz

        event_tz = _get_tz(event.timezone or "Asia/Kolkata")
        ref_dt = event.start_time
        if ref_dt.tzinfo is None:
            ref_dt = ref_dt.replace(tzinfo=UTC)
        cycle_year = ref_dt.astimezone(event_tz).year
        event_date_str = ref_dt.astimezone(event_tz).strftime("%d %B %Y")

        # Fetch selected registrations
        reg_stmt = (
            select(EventRegistration)
            .where(
                EventRegistration.event_id == event_id,
                EventRegistration.status == "SELECTED",
            )
            .options(
                selectinload(EventRegistration.volunteer_profile).selectinload(
                    VolunteerProfile.user
                ),
                selectinload(EventRegistration.volunteer_profile).selectinload(
                    VolunteerProfile.consent_record
                ),
                selectinload(EventRegistration.attendance),
            )
        )
        reg_res = await db.execute(reg_stmt)
        registrations = list(reg_res.scalars().all())

        total_awarded = 0
        total_points = Decimal("0.00")
        total_hours = Decimal("0.00")
        outbox_count = 0
        achievements_count = 0

        for reg in registrations:
            vp = reg.volunteer_profile
            att = reg.attendance

            if not att:
                # Mark absent
                absent_rec = AttendanceRecord(
                    event_registration_id=reg.id,
                    check_in_time=event.start_time,
                    check_out_time=event.start_time,
                    duration_minutes=0,
                    status="ABSENT",
                    verified_by_user_id=current_user.id,
                )
                db.add(absent_rec)
                continue

            if att.status == "IN_PROGRESS":
                # Incomplete check-out
                att.status = "INCOMPLETE"
                att.duration_minutes = 0
                continue

        # 1. Process point allocations and achievements for all attendees
        awarded_volunteers: list[tuple[EventRegistration, Decimal, Decimal]] = []
        for reg in registrations:
            att = reg.attendance
            if not att:
                continue

            if att.status == "COMPLETED":
                dur = att.duration_minutes or 0
                if dur <= 0:
                    continue

                is_qual = dur >= settings.EVENT_QUALIFICATION_MIN_MINUTES
                ev_pts, hr_pts, tot_pts, hrs = self.calculate_scoring(dur, is_qualifying=is_qual)

                # Exactly-once point ledger entry (protected by partial unique index)
                tx = PointTransaction(
                    volunteer_profile_id=reg.volunteer_profile_id,
                    event_id=event.id,
                    event_points=ev_pts,
                    hour_points=hr_pts,
                    total_points=tot_pts,
                    hours_credited=hrs,
                    transaction_type="EVENT_COMPLETION",
                    awarded_by_user_id=current_user.id,
                    cycle_year=cycle_year,
                    reason=f"Event completion award: {event.title}",
                )
                try:
                    async with db.begin_nested():
                        db.add(tx)
                        await db.flush()
                except IntegrityError:
                    continue
                total_awarded += 1
                total_points += tot_pts
                total_hours += hrs
                awarded_volunteers.append((reg, tot_pts, hrs))

        # Flush point transactions so totals and leaderboard ranks are immediately queryable
        await db.flush()

        # Evaluate and award achievements AFTER point transactions are flushed
        badge_defs = (
            await achievement_engine.ensure_official_catalogue(db) if awarded_volunteers else []
        )
        achievements_count = await achievement_engine.evaluate_volunteers(
            db, [reg.volunteer_profile_id for reg, _, _ in awarded_volunteers],
            trigger_source="EVENT_COMPLETION", definitions=badge_defs,
        )

        # Batch-compute updated ranks in 1 SQL window query for thank-you emails
        rank_map: dict[uuid.UUID, int] = {}
        needs_rank = any(
            reg.volunteer_profile
            and reg.volunteer_profile.consent_record
            and reg.volunteer_profile.consent_record.thank_you_emails
            and reg.volunteer_profile.user
            for reg, _tot_pts, _hrs in awarded_volunteers
        )
        if needs_rank:
            rank_map = await gamification_repository.get_public_ranks(
                db, [reg.volunteer_profile_id for reg, _, _ in awarded_volunteers], cycle_year
            )

        # 2. Enqueue thank-you email outbox jobs with updated hours, points, and accurate ranks
        for reg, tot_pts, hrs in awarded_volunteers:
            vp = reg.volunteer_profile
            if vp and vp.consent_record and vp.consent_record.thank_you_emails and vp.user:
                idempotency_key = f"thank_you_{event.id}_{vp.id}"
                vol_name = f"{vp.first_name} {vp.last_name}".strip() if vp.last_name else vp.first_name

                rank_val = rank_map.get(vp.id)
                rank_str = f"#{rank_val}" if rank_val else "—"

                # Private, first-person copy for the recipient. Never name other attendees,
                # include a rank, or send the draft to a social network from the server.
                duration = format(hrs.normalize(), "f")
                unit = "hour" if hrs == 1 else "hours"
                draft = (
                    f"On {event_date_str}, I volunteered for {duration} {unit} at "
                    f"{event.title} with Maatram Foundation.\n\n"
                    f"{payload.event_description}\n\n"
                    "Thank you to everyone who made this possible!\n\n"
                    f"#MaatramFoundation #Volunteering\n{image_url}"
                )

                job = CommunicationJob(
                    channel="EMAIL",
                    recipient=vp.user.email,
                    template_name="EVENT_THANK_YOU",
                    payload={
                        "event_id": str(event.id),
                        "event_title": event.title,
                        "event_name": event.title,
                        "event_date": event_date_str,
                        "volunteer_name": vol_name,
                        "name": vol_name,
                        "first_name": vp.first_name,
                        "hours_credited": str(hrs),
                        "hours": str(hrs),
                        "points_awarded": str(tot_pts),
                        "points": str(tot_pts),
                        "rank": rank_str,
                        "current_rank": rank_str,
                        "linkedin_draft": draft,
                        "event_image_url": image_url,
                    },
                    idempotency_key=idempotency_key,
                    status="PENDING",
                )
                db.add(job)
                outbox_count += 1

        self._record_audit_log(
            db=db,
            actor_id=current_user.id,
            action="EVENT_COMPLETED_AND_AWARDED",
            resource_type="EVENT",
            resource_id=str(event.id),
            old_state={"status": previous_status},
            reason="Administrator finalized attendance and confirmed the public event recap.",
            new_state={
                "status": "COMPLETED",
                "event_description": payload.event_description,
                "event_image_id": str(payload.event_image_id),
                "volunteers_awarded": total_awarded,
                "total_points": str(total_points),
                "total_hours": str(total_hours),
                "outbox_jobs_created": outbox_count,
            },
        )

        # Single atomic database commit
        await db.commit()

        await cache.invalidate_prefix("events:")
        # Invalidate cached leaderboard rankings upon point awards
        await cache.invalidate_prefix("leaderboard:")

        return EventCompletionResponse(
            event_id=event.id,
            status="COMPLETED",
            completed_at=datetime.now(UTC),
            total_volunteers_awarded=total_awarded,
            total_points_awarded=total_points,
            total_hours_credited=total_hours,
            outbox_jobs_created=outbox_count,
            achievements_awarded_count=achievements_count,
            volunteers_awarded=total_awarded,
        )

    async def _evaluate_volunteer_achievements(
        self, db: AsyncSession, volunteer_profile_id: uuid.UUID
    ) -> int:
        """Evaluate criteria and award eligible achievements to a volunteer."""
        return await achievement_engine.evaluate_volunteer(
            db, volunteer_profile_id, trigger_source="EVENT_COMPLETION"
        )

    async def adjust_points(
        self, db: AsyncSession, data: PointAdjustmentRequest, current_user: User
    ) -> PointTransactionResponse:
        """Execute audited Super Admin point adjustments via compensating rows."""
        if current_user.role != "SUPER_ADMIN":
            raise ForbiddenException("Only SUPER_ADMIN users can apply manual point adjustments.")

        vp_stmt = select(VolunteerProfile).where(VolunteerProfile.id == data.volunteer_profile_id)
        vp_res = await db.execute(vp_stmt)
        if not vp_res.scalar_one_or_none():
            raise NotFoundException("Volunteer profile not found.")

        cycle_year = data.cycle_year or datetime.now(UTC).year
        total_points = (data.event_points + data.hour_points).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        tx = PointTransaction(
            volunteer_profile_id=data.volunteer_profile_id,
            event_id=data.event_id,
            related_transaction_id=data.related_transaction_id,
            event_points=data.event_points,
            hour_points=data.hour_points,
            total_points=total_points,
            hours_credited=data.hours_credited,
            transaction_type="COMPENSATION_REVERSAL" if total_points < 0 else "MANUAL_ADJUSTMENT",
            awarded_by_user_id=current_user.id,
            reason=data.reason,
            cycle_year=cycle_year,
        )
        db.add(tx)

        self._record_audit_log(
            db=db,
            actor_id=current_user.id,
            action="POINT_LEDGER_MANUAL_ADJUSTMENT",
            resource_type="POINT_TRANSACTION",
            resource_id=str(tx.id),
            new_state={
                "volunteer_profile_id": str(data.volunteer_profile_id),
                "total_points": str(total_points),
                "reason": data.reason,
            },
            reason=data.reason,
        )
        await db.flush()
        await self._evaluate_volunteer_achievements(db, data.volunteer_profile_id)
        await db.commit()
        await db.refresh(tx)

        # Invalidate cached leaderboard rankings upon point adjustment
        await cache.invalidate_prefix("leaderboard:")

        return PointTransactionResponse(
            id=tx.id,
            volunteer_profile_id=tx.volunteer_profile_id,
            event_id=tx.event_id,
            related_transaction_id=tx.related_transaction_id,
            event_points=tx.event_points,
            hour_points=tx.hour_points,
            total_points=tx.total_points,
            hours_credited=tx.hours_credited,
            transaction_type=tx.transaction_type,
            reason=tx.reason,
            cycle_year=tx.cycle_year,
            created_at=tx.created_at,
        )

    async def get_leaderboard(
        self,
        db: AsyncSession,
        category: str | None,
        cycle_year: int | None,
        page: int = 1,
        page_size: int = 50,
        current_user: User | None = None,
    ) -> LeaderboardResponse:
        """Fetch multi-tier leaderboard rankings with affirmative privacy consent masking for volunteers, and full unmasked identity for administrators."""
        year = cycle_year or datetime.now(UTC).year
        is_admin = current_user is not None and current_user.role in ("ADMIN", "SUPER_ADMIN")
        # Read visibility on every request, including after consent changes in another process.
        skip = (page - 1) * page_size

        rankings, total = await gamification_repository.get_leaderboard_rankings(
            db=db,
            category=category,
            cycle_year=year,
            skip=skip,
            limit=page_size,
            is_admin=is_admin,
        )

        items: list[LeaderboardItemResponse] = []
        for r in rankings:
            raw_id = r.get("volunteer_profile_id")
            prof_id = uuid.UUID(str(raw_id)) if raw_id is not None else None
            items.append(
                LeaderboardItemResponse(
                    rank=int(str(r["rank"])),
                    volunteer_profile_id=prof_id,
                    volunteer_name=str(r["volunteer_name"]),
                    category=str(r["category"]),
                    total_points=Decimal(str(r["total_points"])),
                    events_attended=int(str(r["events_attended"])),
                    total_hours=Decimal(str(r["total_hours"])),
                    is_anonymous=bool(r["is_anonymous"]),
                )
            )
        total_pages = (total + page_size - 1) // page_size if total > 0 else 1

        response = LeaderboardResponse(
            cycle_year=year,
            category=category.upper() if category else "ALL",
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
        return response

    async def get_summary_by_profile_id(
        self, db: AsyncSession, volunteer_profile_id: uuid.UUID, cycle_year: int | None = None
    ) -> GamificationSummaryResponse:
        """Retrieve gamification overview directly by volunteer profile ID."""
        year = cycle_year or datetime.now(UTC).year
        pts, hrs, evs, badges, unlocked, available = await gamification_repository.get_volunteer_summary(
            db=db, volunteer_profile_id=volunteer_profile_id, cycle_year=year
        )

        current_rank = (
            await gamification_repository.get_public_rank(db, volunteer_profile_id, year)
            if pts > 0 else None
        )

        return GamificationSummaryResponse(
            volunteer_profile_id=volunteer_profile_id,
            total_points=pts,
            total_hours=hrs,
            completed_events_count=evs,
            badges_earned_count=badges,
            active_badges_unlocked=unlocked,
            active_badges_total=available,
            rank=current_rank,
            cycle_year=year,
        )

    async def get_my_summary(
        self, db: AsyncSession, current_user: User, cycle_year: int | None = None
    ) -> GamificationSummaryResponse:
        """Retrieve authenticated volunteer's gamification overview."""
        profile_id = await db.scalar(
            select(VolunteerProfile.id).where(VolunteerProfile.user_id == current_user.id)
        )
        if not profile_id:
            raise NotFoundException("Volunteer profile not found.")

        return await self.get_summary_by_profile_id(db, profile_id, cycle_year=cycle_year)

    async def get_my_ledger(
        self,
        db: AsyncSession,
        current_user: User,
        cycle_year: int | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> PointLedgerResponse:
        """Fetch itemized append-only point transactions for the authenticated volunteer."""
        vp_stmt = select(VolunteerProfile).where(VolunteerProfile.user_id == current_user.id)
        vp_res = await db.execute(vp_stmt)
        profile = vp_res.scalar_one_or_none()

        if not profile:
            raise NotFoundException("Volunteer profile not found.")

        skip = (page - 1) * page_size
        items, total, net_points = await gamification_repository.get_volunteer_ledger(
            db=db,
            volunteer_profile_id=profile.id,
            cycle_year=cycle_year,
            skip=skip,
            limit=page_size,
        )

        tx_items = [
            PointTransactionResponse(
                id=tx.id,
                volunteer_profile_id=tx.volunteer_profile_id,
                event_id=tx.event_id,
                related_transaction_id=tx.related_transaction_id,
                event_points=tx.event_points,
                hour_points=tx.hour_points,
                total_points=tx.total_points,
                hours_credited=tx.hours_credited,
                transaction_type=tx.transaction_type,
                reason=tx.reason,
                cycle_year=tx.cycle_year,
                created_at=tx.created_at,
            )
            for tx in items
        ]
        total_pages = (total + page_size - 1) // page_size if total > 0 else 1

        return PointLedgerResponse(
            items=tx_items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            net_points=net_points,
        )

    def _build_achievement_response(
        self,
        defn: AchievementDefinition,
        earned_by_def: dict[uuid.UUID, VolunteerAchievement],
        lifetime_metrics: Any,
        year_metrics: Any | None,
        cycle_year: int | None,
    ) -> AchievementDefinitionResponse:
        """Build a single badge response respecting lifetime vs period scope and year filtering."""
        # Lifetime and rolling badges always use lifetime metrics for progress and never disappear across years
        is_period_scoped = defn.evaluation_scope in ("CALENDAR_YEAR", "MONTH", "QUARTER")
        metrics_to_use = (
            year_metrics if (is_period_scoped and year_metrics is not None) else lifetime_metrics
        )
        _, current_val, progress_pct, live_evidence = achievement_engine.evaluate_definition(
            defn, metrics_to_use
        )

        award = earned_by_def.get(defn.id)
        is_earned = award is not None
        # For period-scoped badges with a selected cycle_year, filter display if earned in another year
        if (
            is_earned
            and award is not None
            and is_period_scoped
            and cycle_year is not None
            and award.evaluation_period != "LIFETIME"
            and not award.evaluation_period.startswith(str(cycle_year))
        ):
            is_earned = False
            award = None

        return AchievementDefinitionResponse(
            id=defn.id,
            code=defn.code,
            title=defn.title,
            description=defn.description,
            icon_url=defn.icon_url,
            category=defn.category,
            tier=defn.tier,
            criteria_type=defn.criteria_type,
            criteria_threshold=defn.criteria_threshold,
            target_unit=defn.target_unit,
            evaluation_scope=defn.evaluation_scope,
            criteria_config=defn.criteria_config or {},
            sort_order=defn.sort_order,
            is_active=defn.is_active,
            is_earned=is_earned,
            awarded_at=award.awarded_at if award else None,
            award_id=award.id if award else None,
            award_status=award.status if award else None,
            evaluation_period=award.evaluation_period if award else None,
            achievement_value=award.achievement_value if award else None,
            current_value=current_val,
            progress_percent=100.0 if is_earned else progress_pct,
            evidence_metadata=(
                (award.evidence_metadata or live_evidence) if award else live_evidence
            ),
        )

    async def get_my_achievements(
        self,
        db: AsyncSession,
        current_user: User,
        cycle_year: int | None = None,
        category: str | None = None,
    ) -> VolunteerAchievementsListResponse:
        """List all available and earned achievements for the authenticated volunteer."""
        vp_stmt = select(VolunteerProfile).where(VolunteerProfile.user_id == current_user.id)
        vp_res = await db.execute(vp_stmt)
        profile = vp_res.scalar_one_or_none()

        if not profile:
            raise NotFoundException("Volunteer profile not found.")

        all_defs = await gamification_repository.list_active_achievement_definitions(db)
        if not all_defs:
            await achievement_engine.ensure_official_catalogue(db)
            all_defs = await gamification_repository.list_active_achievement_definitions(db)
        if category:
            all_defs = [d for d in all_defs if d.category.lower() == category.strip().lower()]

        earned_rows = await gamification_repository.get_volunteer_achievements(db, profile.id)
        earned_by_def: dict[uuid.UUID, VolunteerAchievement] = {}
        for row in earned_rows:
            if row.achievement_id not in earned_by_def:
                earned_by_def[row.achievement_id] = row

        lifetime_metrics = await achievement_engine.collect_volunteer_metrics(
            db, profile.id, cycle_year=None
        )
        year_metrics = (
            await achievement_engine.collect_volunteer_metrics(db, profile.id, cycle_year=cycle_year)
            if cycle_year is not None
            else None
        )

        items = [
            self._build_achievement_response(
                d, earned_by_def, lifetime_metrics, year_metrics, cycle_year
            )
            for d in all_defs
        ]
        earned_count = sum(1 for item in items if item.is_earned)

        return VolunteerAchievementsListResponse(
            items=items,
            total_earned=earned_count,
            total_available=len(items),
            cycle_year=cycle_year,
            categories=list(BADGE_CATEGORY_ORDER),
        )

    async def get_achievement_detail(
        self,
        db: AsyncSession,
        current_user: User,
        badge_id: uuid.UUID,
        cycle_year: int | None = None,
    ) -> AchievementDefinitionResponse:
        """Retrieve detailed badge definition, progress, and evidence for the authenticated volunteer."""
        vp_stmt = select(VolunteerProfile).where(VolunteerProfile.user_id == current_user.id)
        profile = (await db.execute(vp_stmt)).scalar_one_or_none()
        if not profile:
            raise NotFoundException("Volunteer profile not found.")

        defn = (
            await db.execute(
                select(AchievementDefinition).where(AchievementDefinition.id == badge_id)
            )
        ).scalar_one_or_none()
        if not defn:
            await achievement_engine.ensure_official_catalogue(db)
            defn = (
                await db.execute(
                    select(AchievementDefinition).where(AchievementDefinition.id == badge_id)
                )
            ).scalar_one_or_none()
        if not defn:
            raise NotFoundException("Badge definition not found.")

        earned_rows = await gamification_repository.get_volunteer_achievements(db, profile.id)
        earned_by_def = {r.achievement_id: r for r in earned_rows}

        lifetime_metrics = await achievement_engine.collect_volunteer_metrics(
            db, profile.id, cycle_year=None
        )
        year_metrics = (
            await achievement_engine.collect_volunteer_metrics(db, profile.id, cycle_year=cycle_year)
            if cycle_year is not None
            else None
        )
        return self._build_achievement_response(
            defn, earned_by_def, lifetime_metrics, year_metrics, cycle_year
        )

    # -----------------------------------------------------------------------
    # Admin Badge Management & Award Audit Operations
    # -----------------------------------------------------------------------

    async def admin_list_achievements(
        self, db: AsyncSession, current_user: User
    ) -> AdminAchievementCatalogueResponse:
        """List all badge definitions with award counts for administrators."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Admin access required.")

        await achievement_engine.ensure_official_catalogue(db)
        defs = list(
            (
                await db.execute(
                    select(AchievementDefinition).order_by(AchievementDefinition.sort_order.asc())
                )
            )
            .scalars()
            .all()
        )
        counts_stmt = (
            select(VolunteerAchievement.achievement_id, func.count())
            .where(VolunteerAchievement.status == "EARNED")
            .group_by(VolunteerAchievement.achievement_id)
        )
        counts_map = {row[0]: row[1] for row in (await db.execute(counts_stmt)).all()}

        items = [
            AdminAchievementCatalogueItem(
                id=d.id,
                code=d.code,
                title=d.title,
                description=d.description,
                icon_url=d.icon_url,
                category=d.category,
                tier=d.tier,
                criteria_type=d.criteria_type,
                criteria_threshold=d.criteria_threshold,
                target_unit=d.target_unit,
                evaluation_scope=d.evaluation_scope,
                criteria_config=d.criteria_config or {},
                sort_order=d.sort_order,
                is_active=d.is_active,
                total_awarded_count=counts_map.get(d.id, 0),
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
            for d in defs
        ]
        return AdminAchievementCatalogueResponse(items=items, total=len(items))

    async def admin_achievements_overview(
        self, db: AsyncSession, current_user: User
    ) -> AdminAchievementOverviewResponse:
        """Return aggregate achievement overview metrics from canonical PostgreSQL records."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Admin access required.")

        await achievement_engine.ensure_official_catalogue(db)
        defs = list((await db.execute(select(AchievementDefinition))).scalars().all())
        active_defs = [d for d in defs if d.is_active]
        inactive_defs = [d for d in defs if not d.is_active]

        def_by_id = {d.id: d for d in defs}
        all_awards = list(
            (
                await db.execute(
                    select(VolunteerAchievement)
                    .options(
                        selectinload(VolunteerAchievement.volunteer_profile).selectinload(
                            VolunteerProfile.user
                        )
                    )
                    .order_by(VolunteerAchievement.awarded_at.desc())
                )
            )
            .scalars()
            .all()
        )

        earned_awards = [a for a in all_awards if a.status == "EARNED"]
        revoked_awards = [a for a in all_awards if a.status == "REVOKED"]

        awards_by_tier: dict[str, int] = {}
        monthly_awards = 0
        quarterly_awards = 0
        for a in earned_awards:
            defn = def_by_id.get(a.achievement_id)
            if defn:
                awards_by_tier[defn.tier] = awards_by_tier.get(defn.tier, 0) + 1
            ep = a.evaluation_period or ""
            if len(ep) == 7 and "-" in ep and "Q" not in ep:
                monthly_awards += 1
            elif "-Q" in ep:
                quarterly_awards += 1

        recent_unlocks: list[AdminBadgeAwardItem] = []
        for a in earned_awards[:10]:
            defn = def_by_id.get(a.achievement_id)
            vp = a.volunteer_profile
            v_name = f"{vp.first_name} {vp.last_name}".strip() if vp else "Volunteer"
            v_email = vp.user.email if (vp and vp.user) else ""
            recent_unlocks.append(
                AdminBadgeAwardItem(
                    award_id=a.id,
                    volunteer_profile_id=a.volunteer_profile_id,
                    volunteer_name=v_name,
                    volunteer_email=v_email,
                    badge_id=a.achievement_id,
                    badge_code=defn.code if defn else "",
                    badge_title=defn.title if defn else "",
                    awarded_at=a.awarded_at,
                    achievement_value=a.achievement_value,
                    evaluation_period=a.evaluation_period,
                    evidence_metadata=a.evidence_metadata or {},
                    status=a.status,
                    revoked_at=a.revoked_at,
                    revocation_reason=a.revocation_reason,
                )
            )

        return AdminAchievementOverviewResponse(
            total_definitions=len(defs),
            active_definitions=len(active_defs),
            inactive_definitions=len(inactive_defs),
            total_awards=len(earned_awards),
            revoked_awards=len(revoked_awards),
            monthly_awards=monthly_awards,
            quarterly_awards=quarterly_awards,
            awards_by_tier=awards_by_tier,
            recent_unlocks=recent_unlocks,
        )

    async def admin_list_all_badge_awards(
        self,
        db: AsyncSession,
        current_user: User,
        *,
        badge_id: uuid.UUID | None = None,
        status: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> AdminBadgeAwardsListResponse:
        """List paginated volunteer badge awards across all badges with optional filters."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Admin access required.")

        defs = {
            d.id: d for d in (await db.execute(select(AchievementDefinition))).scalars().all()
        }
        stmt = (
            select(VolunteerAchievement)
            .options(
                selectinload(VolunteerAchievement.volunteer_profile).selectinload(
                    VolunteerProfile.user
                )
            )
            .order_by(VolunteerAchievement.awarded_at.desc())
        )
        if badge_id is not None:
            stmt = stmt.where(VolunteerAchievement.achievement_id == badge_id)
        if status and status.upper() in ("EARNED", "REVOKED"):
            stmt = stmt.where(VolunteerAchievement.status == status.upper())

        rows = list((await db.execute(stmt)).scalars().all())
        q = (search or "").strip().lower()
        filtered: list[AdminBadgeAwardItem] = []
        for a in rows:
            defn = defs.get(a.achievement_id)
            vp = a.volunteer_profile
            v_name = f"{vp.first_name} {vp.last_name}".strip() if vp else "Volunteer"
            v_email = vp.user.email if (vp and vp.user) else ""
            b_code = defn.code if defn else ""
            b_title = defn.title if defn else ""
            if q and not (
                q in v_name.lower()
                or q in v_email.lower()
                or q in b_code.lower()
                or q in b_title.lower()
                or q in (a.evaluation_period or "").lower()
            ):
                continue
            filtered.append(
                AdminBadgeAwardItem(
                    award_id=a.id,
                    volunteer_profile_id=a.volunteer_profile_id,
                    volunteer_name=v_name,
                    volunteer_email=v_email,
                    badge_id=a.achievement_id,
                    badge_code=b_code,
                    badge_title=b_title,
                    awarded_at=a.awarded_at,
                    achievement_value=a.achievement_value,
                    evaluation_period=a.evaluation_period,
                    evidence_metadata=a.evidence_metadata or {},
                    status=a.status,
                    revoked_at=a.revoked_at,
                    revocation_reason=a.revocation_reason,
                )
            )

        total = len(filtered)
        start = (page - 1) * page_size
        return AdminBadgeAwardsListResponse(
            items=filtered[start : start + page_size],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def admin_update_achievement(
        self,
        db: AsyncSession,
        badge_id: uuid.UUID,
        is_active: bool,
        current_user: User,
    ) -> AdminAchievementCatalogueItem:
        """Activate or deactivate a badge definition with audit logging."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Admin access required.")

        defn = (
            await db.execute(
                select(AchievementDefinition).where(AchievementDefinition.id == badge_id)
            )
        ).scalar_one_or_none()
        if not defn:
            raise NotFoundException("Badge definition not found.")

        old_active = defn.is_active
        defn.is_active = is_active
        self._record_audit_log(
            db=db,
            actor_id=current_user.id,
            action="ACHIEVEMENT_DEFINITION_UPDATED",
            resource_type="ACHIEVEMENT_DEFINITION",
            resource_id=str(defn.id),
            old_state={"is_active": old_active},
            new_state={"is_active": is_active},
        )
        await db.commit()
        await db.refresh(defn)

        cnt = (
            await db.execute(
                select(func.count())
                .select_from(VolunteerAchievement)
                .where(
                    VolunteerAchievement.achievement_id == defn.id,
                    VolunteerAchievement.status == "EARNED",
                )
            )
        ).scalar_one()

        return AdminAchievementCatalogueItem(
            id=defn.id,
            code=defn.code,
            title=defn.title,
            description=defn.description,
            icon_url=defn.icon_url,
            category=defn.category,
            tier=defn.tier,
            criteria_type=defn.criteria_type,
            criteria_threshold=defn.criteria_threshold,
            target_unit=defn.target_unit,
            evaluation_scope=defn.evaluation_scope,
            criteria_config=defn.criteria_config or {},
            sort_order=defn.sort_order,
            is_active=defn.is_active,
            total_awarded_count=cnt,
            created_at=defn.created_at,
            updated_at=defn.updated_at,
        )

    async def admin_list_badge_awards(
        self,
        db: AsyncSession,
        badge_id: uuid.UUID,
        current_user: User,
        page: int = 1,
        page_size: int = 50,
    ) -> AdminBadgeAwardsListResponse:
        """Inspect volunteer award history and evidence for a specific badge."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Admin access required.")

        base_stmt = (
            select(VolunteerAchievement)
            .where(VolunteerAchievement.achievement_id == badge_id)
            .options(
                selectinload(VolunteerAchievement.volunteer_profile).selectinload(
                    VolunteerProfile.user
                ),
                selectinload(VolunteerAchievement.definition),
            )
            .order_by(VolunteerAchievement.awarded_at.desc())
        )
        total = (
            await db.execute(
                select(func.count())
                .select_from(VolunteerAchievement)
                .where(VolunteerAchievement.achievement_id == badge_id)
            )
        ).scalar_one()
        rows = (
            await db.execute(base_stmt.offset((page - 1) * page_size).limit(page_size))
        ).scalars().all()

        items = []
        for row in rows:
            vp = row.volunteer_profile
            defn = row.definition
            items.append(
                AdminBadgeAwardItem(
                    award_id=row.id,
                    volunteer_profile_id=row.volunteer_profile_id,
                    volunteer_name=f"{vp.first_name} {vp.last_name}".strip() if vp else "Unknown",
                    volunteer_email=vp.user.email if vp and vp.user else "",
                    badge_id=row.achievement_id,
                    badge_code=defn.code if defn else "",
                    badge_title=defn.title if defn else "",
                    awarded_at=row.awarded_at,
                    achievement_value=row.achievement_value,
                    evaluation_period=row.evaluation_period,
                    evidence_metadata=row.evidence_metadata or {},
                    status=row.status,
                    revoked_at=row.revoked_at,
                    revocation_reason=row.revocation_reason,
                )
            )
        return AdminBadgeAwardsListResponse(
            items=items, total=total, page=page, page_size=page_size
        )

    async def admin_revoke_badge_award(
        self,
        db: AsyncSession,
        award_id: uuid.UUID,
        reason: str,
        current_user: User,
    ) -> AdminBadgeAwardItem:
        """Auditably revoke an erroneous badge award without deleting history."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Admin access required.")

        row = (
            await db.execute(
                select(VolunteerAchievement)
                .where(VolunteerAchievement.id == award_id)
                .options(
                    selectinload(VolunteerAchievement.volunteer_profile).selectinload(
                        VolunteerProfile.user
                    ),
                    selectinload(VolunteerAchievement.definition),
                )
            )
        ).scalar_one_or_none()
        if not row:
            raise NotFoundException("Badge award record not found.")
        if row.status == "REVOKED":
            raise DomainException("Badge award has already been revoked.", status_code=400)

        row.status = "REVOKED"
        row.revoked_at = datetime.now(UTC)
        row.revoked_by_user_id = current_user.id
        row.revocation_reason = reason

        self._record_audit_log(
            db=db,
            actor_id=current_user.id,
            action="VOLUNTEER_ACHIEVEMENT_REVOKED",
            resource_type="VOLUNTEER_ACHIEVEMENT",
            resource_id=str(row.id),
            old_state={"status": "EARNED"},
            new_state={"status": "REVOKED", "reason": reason},
            reason=reason,
        )
        await db.commit()
        await db.refresh(row)

        vp = row.volunteer_profile
        defn = row.definition
        return AdminBadgeAwardItem(
            award_id=row.id,
            volunteer_profile_id=row.volunteer_profile_id,
            volunteer_name=f"{vp.first_name} {vp.last_name}".strip() if vp else "Unknown",
            volunteer_email=vp.user.email if vp and vp.user else "",
            badge_id=row.achievement_id,
            badge_code=defn.code if defn else "",
            badge_title=defn.title if defn else "",
            awarded_at=row.awarded_at,
            achievement_value=row.achievement_value,
            evaluation_period=row.evaluation_period,
            evidence_metadata=row.evidence_metadata or {},
            status=row.status,
            revoked_at=row.revoked_at,
            revocation_reason=row.revocation_reason,
        )

    async def admin_evaluate_period_badges(
        self,
        db: AsyncSession,
        period_type: str,
        period_key: str | None,
        current_user: User,
    ) -> PeriodEvaluationResponse:
        """Evaluate finalized period leaderboard badges (Top 10 / #1)."""
        if current_user.role not in ("ADMIN", "SUPER_ADMIN"):
            raise ForbiddenException("Admin access required.")

        now = datetime.now(UTC)
        if not period_key:
            if period_type == "MONTH":
                period_key = f"{now.year}-{now.month:02d}"
            else:
                q = (now.month - 1) // 3 + 1
                period_key = f"{now.year}-Q{q}"

        from src.services.achievement_engine import _period_date_range

        _start_dt, end_dt = _period_date_range(period_type, period_key)
        if now < end_dt:
            raise DomainException(
                f"Period '{period_key}' has not finalized yet; rankings can only be awarded after {end_dt.isoformat()}.",
                status_code=400,
                code="PERIOD_NOT_FINALIZED",
            )

        granted = await achievement_engine.evaluate_period_leaderboard_badges(
            db, period_type=period_type, period_key=period_key
        )
        self._record_audit_log(
            db=db,
            actor_id=current_user.id,
            action="ACHIEVEMENT_PERIOD_EVALUATED",
            resource_type="ACHIEVEMENT_DEFINITION",
            resource_id=period_key,
            new_state={"period_type": period_type, "period_key": period_key, "awards_granted": granted},
        )
        await db.commit()
        return PeriodEvaluationResponse(
            period_type=period_type,
            period_key=period_key,
            awards_granted=granted,
        )


gamification_service = GamificationService()
