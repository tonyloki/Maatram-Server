"""End-to-End tests for Per-User Global Year Filter, IST Boundaries, and Notification View Badge Flow."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.models.attendance import AttendanceRecord
from src.models.consent import ConsentRecord
from src.models.events import Event, EventRegistration
from src.models.notifications import Notification
from src.models.users import User
from src.models.volunteers import VolunteerProfile
from src.services.gamification_service import gamification_service
from tests.completion_helpers import seed_recap


async def _make_user_and_login(
    client: AsyncClient,
    db: AsyncSession,
    *,
    role: str = "VOLUNTEER",
    status: str = "APPROVED",
) -> tuple[User, VolunteerProfile | None, dict[str, str], dict[str, str]]:
    pw = "Password123!"
    user = User(
        email=f"{role.lower()}_{uuid.uuid4().hex[:8]}@example.com",
        password_hash=get_password_hash(pw),
        role=role,
        status=status,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    vp: VolunteerProfile | None = None
    if role == "VOLUNTEER":
        vp = VolunteerProfile(
            user_id=user.id,
            first_name="Year",
            last_name="Tester",
            mobile_number=f"+9193{uuid.uuid4().int % 100000000:08d}",
            age=22,
            gender="MALE",
            category="STUDENT",
        )
        db.add(vp)
        await db.flush()
        db.add(
            ConsentRecord(
                volunteer_profile_id=vp.id,
                leaderboard_visible=True,
                name_visible=True,
            )
        )
    await db.commit()

    login = await client.post("/api/v1/auth/login", json={"email": user.email, "password": pw})
    assert login.status_code == 200
    tok = login.json()["access_token"]
    csrf = login.cookies.get("csrf_token") or "csrf-yr-test"
    return user, vp, {"Authorization": f"Bearer {tok}", "X-CSRF-Token": csrf}, {"csrf_token": csrf}


@pytest.mark.asyncio
async def test_e2e_notification_view_badge_detail_and_lifetime_preservation(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Completing an event creates award + notification; GET /notifications/{id} & /achievements/{id} work."""
    admin, _, _, _ = await _make_user_and_login(client, async_db, role="ADMIN")
    vol, vp, vol_hdrs, _ = await _make_user_and_login(client, async_db, role="VOLUNTEER")
    assert vp is not None

    # Event in 2025 IST
    start_2025 = datetime(2025, 6, 15, 9, 0, tzinfo=UTC)
    ev = Event(
        title="2025 Onboarding Drive",
        description="Test",
        category="BGV",
        mode="ONLINE",
        location="https://meet.example.com",
        start_time=start_2025,
        end_time=start_2025 + timedelta(hours=2),
        timezone="Asia/Kolkata",
        capacity_required=10,
        registration_deadline=start_2025 - timedelta(days=1),
        status="ONGOING",
        created_by_user_id=admin.id,
    )
    async_db.add(ev)
    await async_db.flush()
    reg = EventRegistration(event_id=ev.id, volunteer_profile_id=vp.id, status="SELECTED")
    async_db.add(reg)
    await async_db.flush()
    async_db.add(
        AttendanceRecord(
            event_registration_id=reg.id,
            check_in_time=start_2025,
            check_out_time=start_2025 + timedelta(hours=2),
            duration_minutes=120,
            status="COMPLETED",
            verified_by_user_id=admin.id,
        )
    )
    await async_db.commit()

    await gamification_service.complete_and_award_event(
        async_db, ev.id, admin, await seed_recap(async_db, admin)
    )

    notif = (
        await async_db.execute(
            select(Notification).where(
                Notification.user_id == vol.id,
                Notification.type == "ACHIEVEMENT_UNLOCKED",
                Notification.action_url.is_not(None),
            )
        )
    ).scalars().first()
    assert notif is not None
    assert notif.action_url is not None
    assert notif.action_url.startswith("/achievements/")

    # Fetch notification detail (simulating deep-link /notifications/:id)
    r_notif = await client.get(f"/api/v1/notifications/{notif.id}", headers=vol_hdrs)
    assert r_notif.status_code == 200
    assert r_notif.json()["action_url"] == notif.action_url

    # Follow action_url -> /api/v1/gamification/achievements/{id}
    badge_id = notif.action_url.split("/")[-1]
    r_badge = await client.get(
        f"/api/v1/gamification/achievements/{badge_id}?cycle_year=2026",
        headers=vol_hdrs,
    )
    assert r_badge.status_code == 200
    badge_data = r_badge.json()
    assert badge_data["is_earned"] is True
    assert badge_data["awarded_at"] is not None
    assert badge_data["icon_url"].endswith(".png")

    # Lifetime badge earned in 2025 remains earned when viewing 2026
    r_list_2026 = await client.get(
        "/api/v1/gamification/achievements/me?cycle_year=2026", headers=vol_hdrs
    )
    assert r_list_2026.status_code == 200
    earned_codes = {b["code"] for b in r_list_2026.json()["items"] if b["is_earned"]}
    assert "BDG-02" in earned_codes


@pytest.mark.asyncio
async def test_e2e_per_user_global_year_filter_and_ist_boundaries(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Each user has an independent year filter; SQL queries respect Asia/Kolkata Dec 31 / Jan 1."""
    admin, _, admin_hdrs, admin_cookies = await _make_user_and_login(
        client, async_db, role="ADMIN"
    )
    vol1, vp1, v1_hdrs, v1_cookies = await _make_user_and_login(
        client, async_db, role="VOLUNTEER"
    )
    _vol2, _vp2, v2_hdrs, v2_cookies = await _make_user_and_login(
        client, async_db, role="VOLUNTEER"
    )
    assert vp1 is not None

    # Independent per-user persistence
    assert (
        await client.patch(
            "/api/v1/users/me/year-filter",
            json={"cycle_year": 2025},
            headers=v1_hdrs,
            cookies=v1_cookies,
        )
    ).status_code == 200
    assert (
        await client.patch(
            "/api/v1/users/me/year-filter",
            json={"cycle_year": 2026},
            headers=v2_hdrs,
            cookies=v2_cookies,
        )
    ).status_code == 200
    assert (
        await client.patch(
            "/api/v1/users/me/year-filter",
            json={"cycle_year": 2024},
            headers=admin_hdrs,
            cookies=admin_cookies,
        )
    ).status_code == 200

    assert (await client.get("/api/v1/users/me", headers=v1_hdrs)).json()["preferred_cycle_year"] == 2025
    assert (await client.get("/api/v1/users/me", headers=v2_hdrs)).json()["preferred_cycle_year"] == 2026
    assert (await client.get("/api/v1/users/me", headers=admin_hdrs)).json()["preferred_cycle_year"] == 2024

    # IST boundary: 2025-12-31 23:55 IST == 2025-12-31 18:25 UTC
    # IST boundary: 2026-01-01 00:05 IST == 2025-12-31 18:35 UTC
    ev_2025_ist = Event(
        title="IST_2025_BOUNDARY",
        description="Test",
        category="BGV",
        mode="ONLINE",
        location="https://meet.example.com",
        start_time=datetime(2025, 12, 31, 18, 25, tzinfo=UTC),
        end_time=datetime(2025, 12, 31, 18, 29, tzinfo=UTC),
        timezone="Asia/Kolkata",
        capacity_required=10,
        registration_deadline=datetime(2025, 12, 30, 12, 0, tzinfo=UTC),
        status="PUBLISHED",
        created_by_user_id=admin.id,
    )
    ev_2026_ist = Event(
        title="IST_2026_BOUNDARY",
        description="Test",
        category="BGV",
        mode="ONLINE",
        location="https://meet.example.com",
        start_time=datetime(2025, 12, 31, 18, 35, tzinfo=UTC),
        end_time=datetime(2025, 12, 31, 19, 35, tzinfo=UTC),
        timezone="Asia/Kolkata",
        capacity_required=10,
        registration_deadline=datetime(2025, 12, 30, 12, 0, tzinfo=UTC),
        status="PUBLISHED",
        created_by_user_id=admin.id,
    )
    async_db.add_all([ev_2025_ist, ev_2026_ist])
    await async_db.flush()
    async_db.add(
        EventRegistration(event_id=ev_2025_ist.id, volunteer_profile_id=vp1.id, status="SUBSCRIBED")
    )
    await async_db.commit()

    # Events filtering
    r_ev_2025 = await client.get("/api/v1/events?cycle_year=2025", headers=v1_hdrs)
    titles_2025 = {e["title"] for e in r_ev_2025.json()["items"]}
    assert "IST_2025_BOUNDARY" in titles_2025
    assert "IST_2026_BOUNDARY" not in titles_2025

    r_ev_2026 = await client.get("/api/v1/events?cycle_year=2026", headers=v1_hdrs)
    titles_2026 = {e["title"] for e in r_ev_2026.json()["items"]}
    assert "IST_2026_BOUNDARY" in titles_2026
    assert "IST_2025_BOUNDARY" not in titles_2026

    # Registrations filtering
    assert (await client.get("/api/v1/registrations/me?cycle_year=2025", headers=v1_hdrs)).json()["total"] == 1
    assert (await client.get("/api/v1/registrations/me?cycle_year=2026", headers=v1_hdrs)).json()["total"] == 0

    # Admin dashboard filtering
    dash_2025 = (await client.get("/api/v1/admin/dashboard?cycle_year=2025", headers=admin_hdrs)).json()
    dash_2026 = (await client.get("/api/v1/admin/dashboard?cycle_year=2026", headers=admin_hdrs)).json()
    assert dash_2025["events"]["total_events"] == 1
    assert dash_2026["events"]["total_events"] == 1
