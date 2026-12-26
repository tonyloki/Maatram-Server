"""Measure event discovery with both a shared session and distinct volunteer sessions."""

import asyncio
import statistics
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from src.core.security import create_access_token, get_password_hash
from src.models.consent import ConsentRecord
from src.models.events import Event
from src.models.users import User, UserSession
from src.models.volunteers import StudentProfile, VolunteerProfile


@pytest.mark.asyncio
@pytest.mark.parametrize("distinct_users", [False, True], ids=["shared", "distinct"])
async def test_concurrent_load_and_stress(client: AsyncClient, async_db, distinct_users):
    """Run concurrent load test simulating 50 simultaneous volunteer users."""
    # 1. Setup volunteer user and session
    user = User(
        id=uuid.uuid4(),
        email=f"loadtest_{uuid.uuid4().hex}@maatram.org",
        password_hash=get_password_hash("Pass1234!"),
        role="VOLUNTEER",
        status="APPROVED",
    )
    async_db.add(user)
    await async_db.flush()

    vol_profile = VolunteerProfile(
        id=uuid.uuid4(),
        user_id=user.id,
        first_name="Load",
        last_name="Tester",
        category="STUDENT",
        mobile_number="+919876543000",
        age=22,
        gender="MALE",
    )
    async_db.add(vol_profile)
    await async_db.flush()

    vol_student = StudentProfile(
        id=uuid.uuid4(),
        volunteer_profile_id=vol_profile.id,
        college_name="Madras Institute",
        degree="B.E",
        department="CSE",
        batch_year=2024,
        current_year=3,
        maatram_reg_number="MAT-LOAD01",
    )
    vol_consent = ConsentRecord(
        id=uuid.uuid4(),
        volunteer_profile_id=vol_profile.id,
        leaderboard_visible=True,
        name_visible=True,
        thank_you_emails=True,
        linkedin_content=True,
        contact_available=True,
        media_usage=True,
    )
    async_db.add_all([vol_student, vol_consent])

    for i in range(10):
        ev = Event(
            id=uuid.uuid4(),
            title=f"Load Test Event {i}",
            description="Testing concurrent event listing throughput",
            category="ADMISSIONS",
            mode="OFFLINE",
            location="Chennai",
            status="PUBLISHED",
            capacity_required=30,
            start_time=datetime.now(UTC) + timedelta(days=i + 1),
            end_time=datetime.now(UTC) + timedelta(days=i + 1, hours=3),
            registration_deadline=datetime.now(UTC) + timedelta(days=i),
            created_by_user_id=user.id,
        )
        async_db.add(ev)

    session = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        refresh_token_hash=get_password_hash("refresh_load"),
        client_type="WEB",
        expires_at=datetime.now(UTC) + timedelta(days=7),
        is_revoked=False,
    )
    async_db.add(session)
    concurrency = 50
    sessions = [session]
    if distinct_users:
        for _ in range(concurrency - 1):
            uid = uuid.uuid4()
            async_db.add(
                User(
                    id=uid,
                    email=f"{uid}@example.org",
                    password_hash=user.password_hash,
                    role="VOLUNTEER",
                    status="APPROVED",
                )
            )
            other = UserSession(
                id=uuid.uuid4(),
                user_id=uid,
                refresh_token_hash=uuid.uuid4().hex,
                client_type="WEB",
                expires_at=session.expires_at,
                is_revoked=False,
            )
            sessions.append(other)
            async_db.add(other)
    await async_db.commit()
    tokens = [
        create_access_token(
            user_id=item.user_id, role=user.role, status=user.status, session_id=item.id
        )
        for item in sessions
    ]

    async def fetch_events(token: str) -> tuple[int, float]:
        t0 = time.perf_counter()
        resp = await client.get(
            "/api/v1/events?status=PUBLISHED", headers={"Authorization": f"Bearer {token}"}
        )
        elapsed = (time.perf_counter() - t0) * 1000
        if resp.status_code == 200:
            assert len(resp.json()["items"]) == 10
        return resp.status_code, elapsed

    total_t0 = time.perf_counter()
    results = await asyncio.gather(
        *(fetch_events(tokens[i % len(tokens)]) for i in range(concurrency))
    )
    total_time = time.perf_counter() - total_t0

    status_codes = [r[0] for r in results]
    latencies = [r[1] for r in results]
    latencies.sort()

    p50 = statistics.median(latencies)
    p95 = latencies[int(len(latencies) * 0.95)]
    p99 = latencies[int(len(latencies) * 0.99)]
    rps = concurrency / total_time
    error_rate = (sum(1 for s in status_codes if s != 200) / concurrency) * 100

    print("\n" + "=" * 60)
    print("CONCURRENT LOAD TEST RESULTS (50 Concurrent Requests)")
    print("=" * 60)
    print("Target Endpoint:  /api/v1/events?status=PUBLISHED")
    print(f"Total Requests:   {concurrency}")
    print(f"Elapsed Time:     {total_time:.3f} s")
    print(f"Throughput:       {rps:.1f} req/sec")
    print(f"p50 Latency:      {p50:.2f} ms")
    print(f"p95 Latency:      {p95:.2f} ms")
    print(f"p99 Latency:      {p99:.2f} ms")
    print(f"Error Rate:       {error_rate:.1f}%")
    print("=" * 60)

    assert error_rate == 0.0
    assert rps > 15.0  # Verify high concurrent throughput across 50 requests
    assert p95 < 250.0, f"p95 latency {p95:.2f} ms exceeded 250.0 ms SLA target"
