"""Gamification persistence repository abstraction."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.selectable import Subquery

from src.models.consent import ConsentRecord
from src.models.gamification import AchievementDefinition, PointTransaction, VolunteerAchievement
from src.models.volunteers import VolunteerProfile


class GamificationRepository:
    """Database persistence abstraction for point transactions, achievements, and leaderboard rankings."""

    async def create_transaction(
        self,
        db: AsyncSession,
        volunteer_profile_id: uuid.UUID,
        event_points: Decimal,
        hour_points: Decimal,
        hours_credited: Decimal,
        transaction_type: str,
        cycle_year: int,
        event_id: uuid.UUID | None = None,
        related_transaction_id: uuid.UUID | None = None,
        awarded_by_user_id: uuid.UUID | None = None,
        reason: str | None = None,
    ) -> PointTransaction:
        """Create and persist a new immutable point transaction."""
        total_points = event_points + hour_points
        tx = PointTransaction(
            volunteer_profile_id=volunteer_profile_id,
            event_id=event_id,
            related_transaction_id=related_transaction_id,
            event_points=event_points,
            hour_points=hour_points,
            total_points=total_points,
            hours_credited=hours_credited,
            transaction_type=transaction_type,
            awarded_by_user_id=awarded_by_user_id,
            reason=reason,
            cycle_year=cycle_year,
        )
        db.add(tx)
        await db.flush()
        await db.refresh(tx)
        return tx

    async def get_transaction_by_id(
        self, db: AsyncSession, tx_id: uuid.UUID
    ) -> PointTransaction | None:
        """Fetch transaction by primary key."""
        stmt = select(PointTransaction).where(PointTransaction.id == tx_id)
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    async def has_awarded_event_points(self, db: AsyncSession, event_id: uuid.UUID) -> bool:
        """Check whether completion points have already been awarded for this event."""
        stmt = (
            select(func.count())
            .select_from(PointTransaction)
            .where(
                PointTransaction.event_id == event_id,
                PointTransaction.transaction_type == "EVENT_COMPLETION",
            )
        )
        res = await db.execute(stmt)
        return res.scalar_one() > 0

    async def get_volunteer_ledger(
        self,
        db: AsyncSession,
        volunteer_profile_id: uuid.UUID,
        cycle_year: int | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[PointTransaction], int, Decimal]:
        """Fetch paginated ledger entries for a volunteer with net balance."""
        base_query = select(PointTransaction).where(
            PointTransaction.volunteer_profile_id == volunteer_profile_id
        )
        if cycle_year is not None:
            base_query = base_query.where(PointTransaction.cycle_year == cycle_year)

        count_stmt = select(func.count()).select_from(base_query.subquery())
        total_res = await db.execute(count_stmt)
        total = total_res.scalar_one()

        sum_stmt = select(
            func.coalesce(func.sum(PointTransaction.total_points), Decimal("0.00"))
        ).where(PointTransaction.volunteer_profile_id == volunteer_profile_id)
        if cycle_year is not None:
            sum_stmt = sum_stmt.where(PointTransaction.cycle_year == cycle_year)
        sum_res = await db.execute(sum_stmt)
        net_points = Decimal(str(sum_res.scalar_one() or "0.00"))

        stmt = base_query.order_by(PointTransaction.created_at.desc()).offset(skip).limit(limit)
        items_res = await db.execute(stmt)
        items = list(items_res.scalars().all())

        return items, total, net_points

    async def get_volunteer_summary(
        self,
        db: AsyncSession,
        volunteer_profile_id: uuid.UUID,
        cycle_year: int,
    ) -> tuple[Decimal, Decimal, int, int, int, int]:
        """One round trip for yearly ledger totals and lifetime recognition."""
        earned = (
            select(VolunteerAchievement.achievement_id)
            .where(
                VolunteerAchievement.volunteer_profile_id == volunteer_profile_id,
                VolunteerAchievement.status == "EARNED",
            )
            .subquery()
        )
        badges = select(func.count()).select_from(earned).scalar_subquery()
        catalogue = (
            select(func.count())
            .select_from(AchievementDefinition)
            .where(AchievementDefinition.is_active.is_(True))
        )
        unlocked = catalogue.where(AchievementDefinition.id.in_(select(earned.c.achievement_id)))
        stmt = select(
            func.coalesce(func.sum(PointTransaction.total_points), Decimal("0.00")),
            func.coalesce(func.sum(PointTransaction.hours_credited), Decimal("0.00")),
            func.count(func.distinct(PointTransaction.event_id)).filter(
                PointTransaction.transaction_type == "EVENT_COMPLETION"
            ),
            badges,
            unlocked.scalar_subquery(),
            catalogue.scalar_subquery(),
        ).where(
            PointTransaction.volunteer_profile_id == volunteer_profile_id,
            PointTransaction.cycle_year == cycle_year,
        )
        row = (await db.execute(stmt)).one()
        return row[0], row[1], row[2], row[3], row[4], row[5]

    def _ranked_volunteers(self, cycle_year: int, category: str | None, is_admin: bool) -> Subquery:
        # Join PointTransaction with VolunteerProfile and ConsentRecord
        query = (
            select(
                VolunteerProfile.id.label("profile_id"),
                VolunteerProfile.first_name,
                VolunteerProfile.last_name,
                VolunteerProfile.category,
                func.coalesce(ConsentRecord.leaderboard_visible, False).label(
                    "leaderboard_visible"
                ),
                func.coalesce(ConsentRecord.name_visible, False).label("name_visible"),
                func.coalesce(func.sum(PointTransaction.total_points), Decimal("0.00")).label(
                    "total_points"
                ),
                func.coalesce(func.sum(PointTransaction.hours_credited), Decimal("0.00")).label(
                    "total_hours"
                ),
                func.count(func.distinct(PointTransaction.event_id)).label("events_attended"),
                func.min(PointTransaction.created_at).label("first_awarded_at"),
            )
            .join(VolunteerProfile, PointTransaction.volunteer_profile_id == VolunteerProfile.id)
            .outerjoin(ConsentRecord, VolunteerProfile.id == ConsentRecord.volunteer_profile_id)
            .where(
                PointTransaction.cycle_year == cycle_year,
            )
            .group_by(
                VolunteerProfile.id,
                VolunteerProfile.first_name,
                VolunteerProfile.last_name,
                VolunteerProfile.category,
                ConsentRecord.leaderboard_visible,
                ConsentRecord.name_visible,
            )
            .having(func.sum(PointTransaction.total_points) > Decimal("0.00"))
        )

        if not is_admin:
            query = query.where(func.coalesce(ConsentRecord.leaderboard_visible, False).is_(True))

        if category and category.upper() not in ("ALL", "OVERALL"):
            query = query.where(VolunteerProfile.category == category.upper())

        totals = query.subquery()
        position = (
            func.row_number()
            .over(
                order_by=(
                    totals.c.total_points.desc(),
                    totals.c.first_awarded_at,
                    totals.c.profile_id,
                )
            )
            .label("position")
        )
        return select(totals, position).subquery()

    async def get_public_ranks(
        self, db: AsyncSession, profile_ids: list[uuid.UUID], cycle_year: int
    ) -> dict[uuid.UUID, int]:
        ranked = self._ranked_volunteers(cycle_year, None, False)
        stmt = select(ranked.c.profile_id, ranked.c.position).where(
            ranked.c.profile_id.in_(profile_ids)
        )
        return {row[0]: int(row[1]) for row in (await db.execute(stmt)).all()}

    async def get_public_rank(
        self, db: AsyncSession, profile_id: uuid.UUID, cycle_year: int
    ) -> int | None:
        return (await self.get_public_ranks(db, [profile_id], cycle_year)).get(profile_id)

    async def get_leaderboard_rankings(
        self,
        db: AsyncSession,
        category: str | None,
        cycle_year: int,
        skip: int = 0,
        limit: int = 50,
        is_admin: bool = False,
    ) -> tuple[list[dict[str, object]], int]:
        """Fetch multi-tier leaderboard rankings respecting affirmative privacy consent for volunteers, but revealing all real names to administrators."""
        ranked = self._ranked_volunteers(cycle_year, category, is_admin)
        page = (
            select(ranked, func.count().over().label("total"))
            .order_by(ranked.c.position)
            .offset(skip)
            .limit(limit)
        )
        rows = (await db.execute(page)).all()
        total = int(rows[0].total) if rows else 0
        if not rows and skip:
            total = int(await db.scalar(select(func.count()).select_from(ranked)) or 0)

        results: list[dict[str, object]] = []
        for r in rows:
            rank = int(r.position)
            if is_admin:
                is_anon = False
                name = f"{r.first_name} {r.last_name}"
                prof_id = r.profile_id
            else:
                is_anon = not bool(r.name_visible)
                name = "Anonymous Volunteer" if is_anon else f"{r.first_name} {r.last_name}"
                prof_id = None if is_anon else r.profile_id

            results.append(
                {
                    "rank": rank,
                    "volunteer_profile_id": prof_id,
                    "volunteer_name": name,
                    "category": r.category,
                    "total_points": Decimal(str(r.total_points)),
                    "total_hours": Decimal(str(r.total_hours)),
                    "events_attended": r.events_attended,
                    "is_anonymous": is_anon,
                }
            )

        return results, total

    async def list_active_achievement_definitions(
        self, db: AsyncSession
    ) -> list[AchievementDefinition]:
        """Fetch all active achievement criteria ordered by sort_order."""
        stmt = (
            select(AchievementDefinition)
            .where(AchievementDefinition.is_active.is_(True))
            .order_by(
                AchievementDefinition.sort_order.asc(), AchievementDefinition.created_at.asc()
            )
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def get_volunteer_achievements(
        self, db: AsyncSession, volunteer_profile_id: uuid.UUID
    ) -> list[VolunteerAchievement]:
        """Fetch all active earned badges for a volunteer."""
        stmt = (
            select(VolunteerAchievement)
            .where(
                VolunteerAchievement.volunteer_profile_id == volunteer_profile_id,
                VolunteerAchievement.status == "EARNED",
            )
            .options(selectinload(VolunteerAchievement.definition))
            .order_by(VolunteerAchievement.awarded_at.desc())
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def award_achievement(
        self, db: AsyncSession, volunteer_profile_id: uuid.UUID, achievement_id: uuid.UUID
    ) -> VolunteerAchievement:
        """Persist newly earned volunteer badge."""
        badge = VolunteerAchievement(
            volunteer_profile_id=volunteer_profile_id,
            achievement_id=achievement_id,
            awarded_at=datetime.now(UTC),
        )
        db.add(badge)
        await db.flush()
        await db.refresh(badge)
        return badge

    async def seed_default_achievements_if_empty(self, db: AsyncSession) -> None:
        """Ensure the official 19-badge mentor catalog exists in achievement_definitions."""
        from src.services.achievement_engine import achievement_engine

        await achievement_engine.ensure_official_catalogue(db)


gamification_repository = GamificationRepository()
