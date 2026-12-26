"""Exercise request sharing without a network or a populated database."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.users import User
from src.repositories.event_repo import event_repository
from src.services.event_service import EventService


@pytest.mark.asyncio
async def test_public_reads_share_only_identical_inflight_queries(
    async_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = EventService()
    volunteer = User(role="VOLUNTEER")
    admin = User(role="ADMIN")
    started = asyncio.Event()
    release = asyncio.Event()

    async def fetch(**kwargs: object) -> tuple[list[object], int, dict[str, int]]:
        if kwargs["published_only"] and kwargs["search"] == "camp":
            started.set()
            await release.wait()
        return [], 0, {}

    read = AsyncMock(side_effect=fetch)
    monkeypatch.setattr(event_repository, "list_events", read)
    producer = asyncio.create_task(service.list_events(async_db, volunteer, search="camp"))
    await asyncio.wait_for(started.wait(), timeout=2)
    follower = asyncio.create_task(service.list_events(async_db, volunteer, search="camp"))
    cancelled = asyncio.create_task(service.list_events(async_db, volunteer, search="camp"))
    await asyncio.sleep(0)
    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled
    await service.list_events(async_db, admin, search="camp")
    await service.list_events(async_db, volunteer, search="school")
    release.set()
    assert await follower == await producer
    assert read.await_count == 3
    await service.list_events(async_db, volunteer, search="camp")
    assert read.await_count == 4


@pytest.mark.asyncio
async def test_failed_producer_releases_catalogue_waiters(
    async_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = EventService()
    volunteer = User(role="VOLUNTEER")
    first = asyncio.Event()

    async def fetch(**kwargs: object) -> tuple[list[object], int, dict[str, int]]:
        if not first.is_set():
            first.set()
            await asyncio.sleep(0)
            raise RuntimeError("connection lost")
        return [], 0, {}

    monkeypatch.setattr(event_repository, "list_events", fetch)
    results = await asyncio.wait_for(
        asyncio.gather(
            service.list_events(async_db, volunteer, search="camp"),
            service.list_events(async_db, volunteer, search="camp"),
            return_exceptions=True,
        ),
        timeout=2,
    )
    assert isinstance(results[0], RuntimeError)
    assert not isinstance(results[1], BaseException)
    assert results[1].total == 0


@pytest.mark.asyncio
async def test_catalogue_authorization_is_per_session(async_db, client, monkeypatch):
    import uuid
    from datetime import UTC, datetime, timedelta

    from src.core.security import create_access_token
    from src.models.users import UserSession
    from src.repositories.user_repo import user_repository

    sessions = []
    for i in range(5):
        user = User(
            id=uuid.uuid4(),
            email=f"viewer{i}@example.org",
            password_hash="unused",
            role="VOLUNTEER",
            status="SUSPENDED" if i == 2 else "APPROVED",
            is_active=i != 4,
        )
        session = UserSession(
            id=uuid.uuid4(),
            user_id=user.id,
            client_type="WEB",
            refresh_token_hash=uuid.uuid4().hex,
            is_revoked=i == 1,
            expires_at=datetime.now(UTC) + timedelta(days=-1 if i == 3 else 1),
        )
        async_db.add_all([user, session])
        sessions.append(session)
    await async_db.commit()
    read = AsyncMock(wraps=user_repository.catalogue_sessions)
    monkeypatch.setattr(user_repository, "catalogue_sessions", read)

    async def request(i, subject=0):
        token = create_access_token(
            user_id=sessions[subject].user_id,
            session_id=sessions[i].id,
            role="ADMIN",
            status="APPROVED",
        )
        return (
            await client.get("/api/v1/events", headers={"Authorization": f"Bearer {token}"})
        ).status_code

    statuses = await asyncio.gather(*(request(i, i) for i in range(5)), request(0, 1))
    assert statuses == [200, 401, 403, 401, 401, 401]
    assert read.await_count == 1
    sessions[0].is_revoked = True
    await async_db.commit()
    assert await request(0) == 401
    assert read.await_count == 2
