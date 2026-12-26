"""Event persistence repository abstraction."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.models.events import Event, EventRegistration


class EventRepository:
    """Database persistence abstraction for events and volunteering opportunities."""

    async def create(
        self, db: AsyncSession, data: dict[str, Any], created_by_user_id: uuid.UUID
    ) -> Event:
        """Create and persist a new event record."""
        event = Event(
            title=data["title"],
            description=data["description"],
            category=data["category"],
            mode=data["mode"],
            location=data["location"],
            start_time=data["start_time"],
            end_time=data["end_time"],
            timezone=data.get("timezone", "Asia/Kolkata"),
            capacity_required=data["capacity_required"],
            registration_deadline=data["registration_deadline"],
            status=data.get("status", "DRAFT"),
            cover_media_id=data.get("cover_media_id"),
            created_by_user_id=created_by_user_id,
        )
        db.add(event)
        await db.flush()
        await db.refresh(event)
        return event

    async def get_by_id(self, db: AsyncSession, event_id: uuid.UUID) -> Event | None:
        """Fetch event by ID."""
        stmt = (
            select(Event)
            .where(Event.id == event_id)
            .options(
                selectinload(Event.created_by),
            )
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id_for_update(self, db: AsyncSession, event_id: uuid.UUID) -> Event | None:
        """Fetch event by ID with pessimistic row-level exclusive lock (FOR UPDATE)."""
        stmt = (
            select(Event)
            .where(Event.id == event_id)
            .with_for_update()
            .options(
                selectinload(Event.created_by),
            )
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_events(
        self,
        db: AsyncSession,
        status: str | None = None,
        category: str | None = None,
        mode: str | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 20,
        include_drafts: bool = False,
        published_only: bool = False,
        latest_first: bool = False,
    ) -> tuple[list[Event], int, dict[uuid.UUID, dict[str, int]]]:
        """List events with multi-field filtering and pagination."""
        stmt = select(Event)

        # Status visibility rules
        if published_only:
            stmt = stmt.where(Event.status == "PUBLISHED")
        elif not include_drafts:
            stmt = stmt.where(Event.status != "DRAFT")
            if status:
                stmt = stmt.where(Event.status == status)
        elif status:
            stmt = stmt.where(Event.status == status)

        if category:
            stmt = stmt.where(Event.category == category)
        if mode:
            stmt = stmt.where(Event.mode == mode)
        if from_date:
            stmt = stmt.where(Event.start_time >= from_date)
        if to_date:
            stmt = stmt.where(Event.start_time <= to_date)
        if search:
            pattern = f"%{search}%"
            stmt = stmt.where(
                or_(
                    Event.title.ilike(pattern),
                    Event.description.ilike(pattern),
                    Event.location.ilike(pattern),
                )
            )

        # Page before joining registrations so capacity and totals share one snapshot.
        order = Event.start_time.desc() if latest_first else Event.start_time.asc()
        page = (
            stmt.with_only_columns(Event.id, func.count().over().label("total"))
            .order_by(order, Event.id)
            .offset(skip)
            .limit(limit)
            .cte("event_page")
        )
        reg = EventRegistration
        counts = (
            select(
                reg.event_id,
                func.count().filter(reg.status.in_(("SELECTED", "SUBSCRIBED"))).label("registered"),
                func.count().filter(reg.status == "SELECTED").label("selected"),
            )
            .join(page, page.c.id == reg.event_id)
            .group_by(reg.event_id)
            .subquery()
        )
        query = (
            select(Event, page.c.total, counts.c.registered, counts.c.selected)
            .join(page, page.c.id == Event.id)
            .outerjoin(counts, counts.c.event_id == Event.id)
            .order_by(order, Event.id)
        )
        rows = (await db.execute(query)).all()
        total = int(rows[0].total) if rows else 0
        if not rows and skip:
            total = int(await db.scalar(stmt.with_only_columns(func.count(Event.id))) or 0)
        return (
            [row[0] for row in rows],
            total,
            {
                row[0].id: {"registered": row.registered or 0, "selected": row.selected or 0}
                for row in rows
            },
        )

    async def update(self, db: AsyncSession, event: Event, data: dict[str, Any]) -> Event:
        """Update mutable fields on an event record."""
        for key, val in data.items():
            if hasattr(event, key) and val is not None:
                setattr(event, key, val)
        await db.flush()
        await db.refresh(event)
        return event

    async def update_status(
        self,
        db: AsyncSession,
        event: Event,
        new_status: str,
        actor_id: uuid.UUID,
        reason: str | None = None,
    ) -> Event:
        """Mutate event status state machine."""
        event.status = new_status
        await db.flush()
        await db.refresh(event)
        return event

    async def count_registered(self, db: AsyncSession, event_id: uuid.UUID) -> int:
        """Count registrations with SUBSCRIBED or SELECTED status."""
        stmt = (
            select(func.count(EventRegistration.id))
            .where(EventRegistration.event_id == event_id)
            .where(EventRegistration.status.in_(["SUBSCRIBED", "SELECTED"]))
        )
        res = await db.execute(stmt)
        return res.scalar() or 0

    async def count_selected(self, db: AsyncSession, event_id: uuid.UUID) -> int:
        """Count registrations with SELECTED status."""
        stmt = (
            select(func.count(EventRegistration.id))
            .where(EventRegistration.event_id == event_id)
            .where(EventRegistration.status == "SELECTED")
        )
        res = await db.execute(stmt)
        return res.scalar() or 0

    async def count_waitlisted(self, db: AsyncSession, event_id: uuid.UUID) -> int:
        """Count registrations with WAITLISTED status."""
        stmt = (
            select(func.count(EventRegistration.id))
            .where(EventRegistration.event_id == event_id)
            .where(EventRegistration.status == "WAITLISTED")
        )
        res = await db.execute(stmt)
        return res.scalar() or 0

    async def get_registration_counts(
        self, db: AsyncSession, event_id: uuid.UUID
    ) -> dict[str, int]:
        """Compute aggregated registration status tallies in a single query."""
        stmt = (
            select(EventRegistration.status, func.count(EventRegistration.id))
            .where(EventRegistration.event_id == event_id)
            .group_by(EventRegistration.status)
        )
        res = await db.execute(stmt)
        counts: dict[str, int] = {str(row[0]): int(row[1]) for row in res.all()}

        selected = counts.get("SELECTED", 0)
        subscribed = counts.get("SUBSCRIBED", 0)
        waitlisted = counts.get("WAITLISTED", 0)
        registered = selected + subscribed

        return {
            "registered": registered,
            "selected": selected,
            "waitlisted": waitlisted,
        }

    async def get_batch_registration_counts(
        self, db: AsyncSession, event_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, dict[str, int]]:
        """Compute aggregated registration status tallies for multiple events in a single batch query."""
        if not event_ids:
            return {}

        stmt = (
            select(
                EventRegistration.event_id,
                EventRegistration.status,
                func.count(EventRegistration.id),
            )
            .where(EventRegistration.event_id.in_(event_ids))
            .group_by(EventRegistration.event_id, EventRegistration.status)
        )
        res = await db.execute(stmt)
        raw_counts: dict[uuid.UUID, dict[str, int]] = {}
        for event_id, status, count in res.all():
            if event_id not in raw_counts:
                raw_counts[event_id] = {}
            raw_counts[event_id][str(status)] = int(count)

        result: dict[uuid.UUID, dict[str, int]] = {}
        for eid in event_ids:
            ev_counts = raw_counts.get(eid, {})
            selected = ev_counts.get("SELECTED", 0)
            subscribed = ev_counts.get("SUBSCRIBED", 0)
            waitlisted = ev_counts.get("WAITLISTED", 0)
            registered = selected + subscribed
            result[eid] = {
                "registered": registered,
                "selected": selected,
                "waitlisted": waitlisted,
            }

        return result


event_repository = EventRepository()
