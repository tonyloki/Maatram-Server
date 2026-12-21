"""Controlled verification tests for Gmail SMTP, FCM, Admin Outbox DLQ, and Admin Badge Overview."""

import asyncio
import smtplib
import uuid
from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.integrations.fcm_client import FCMClient
from src.integrations.smtp_client import GmailSMTPClient, mask_email
from src.models.admin import AuditLog
from src.models.communications import CommunicationJob
from src.models.users import User
from src.models.volunteers import VolunteerProfile
from src.services.achievement_engine import achievement_engine


def test_smtp_config_validation_and_email_masking() -> None:
    """Verify SMTP credential validation, mock fallback, and PII email masking."""
    assert mask_email("volunteer.test@example.com") == "v***t@example.com"
    assert mask_email("ab@example.com") == "a*@example.com"
    assert mask_email(None) == "***"

    # Missing credentials fall back safely to mock mode unless explicitly live
    client_no_creds = GmailSMTPClient(username="", password="")
    assert client_no_creds.is_mock is True

    # Live mode with missing credentials fails safely without leaking secrets
    client_live_missing = GmailSMTPClient(username="", password="", is_mock=False)
    res = asyncio.run(
        client_live_missing.send_email(
            to="test-recipient@example.com",
            subject="Test",
            html="<p>Hi</p>",
        )
    )
    assert res.success is False
    assert "missing smtp username" in (res.error or "").lower()


@pytest.mark.asyncio
async def test_smtp_connection_timeout_and_auth_failure_without_secret_leakage() -> None:
    """Verify SMTP timeout and SMTPAuthenticationError are handled safely without leaking password."""
    secret_pw = "super-secret-smtp-app-password"
    client = GmailSMTPClient(
        host="smtp.gmail.com",
        port=587,
        username="sender@example.com",
        password=secret_pw,
        use_tls=True,
        use_ssl=False,
        timeout=1.0,
        is_mock=False,
    )

    with patch("smtplib.SMTP", side_effect=TimeoutError("timed out")):
        res_timeout = await client.send_email(
            to="designated-test@example.com",
            subject="Timeout test",
            html="<p>Test</p>",
        )
    assert res_timeout.success is False
    assert "timed out" in (res_timeout.error or "").lower()
    assert secret_pw not in (res_timeout.error or "")

    mock_server = MagicMock()
    mock_server.__enter__ = MagicMock(return_value=mock_server)
    mock_server.__exit__ = MagicMock(return_value=False)
    mock_server.login.side_effect = smtplib.SMTPAuthenticationError(
        535, b"5.7.8 Username and Password not accepted"
    )
    with patch("smtplib.SMTP", return_value=mock_server):
        res_auth = await client.send_email(
            to="designated-test@example.com",
            subject="Auth failure test",
            html="<p>Test</p>",
        )
    assert res_auth.success is False
    assert "authentication" in (res_auth.error or "").lower()
    assert secret_pw not in (res_auth.error or "")


def test_fcm_error_classification_permanent_vs_transient() -> None:
    """Verify FCMClient distinguishes permanent token errors from transient provider errors."""
    fcm = FCMClient(is_mock=True)

    # Permanent invalid/unregistered token cases
    assert fcm.classify_error("UNREGISTERED", "Requested entity was not found.") is True
    assert fcm.classify_error("REGISTRATION_TOKEN_NOT_REGISTERED", "") is True
    assert fcm.classify_error(None, "The registration token is not a valid FCM registration token") is True

    # Transient / non-token errors must NOT deactivate device token
    assert fcm.classify_error("UNAVAILABLE", "Service temporarily unavailable") is False
    assert fcm.classify_error("QUOTA_EXCEEDED", "Too many requests") is False
    assert fcm.classify_error("SENDER_ID_MISMATCH", "SenderId mismatch") is False
    assert fcm.classify_error("INVALID_ARGUMENT", "Malformed payload") is False


@pytest.mark.asyncio
async def test_admin_outbox_dlq_retry_blocks_permanent_fcm_and_allows_transient(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Admin outbox retry blocks permanent FCM token errors and audits transient retries."""
    admin = User(
        email=f"admin_dlq_{uuid.uuid4().hex[:8]}@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    async_db.add(admin)
    await async_db.commit()
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "AdminPass123!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    csrf_tok = login_res.cookies.get("csrf_token") or "csrf-dlq-test"
    headers = {"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf_tok}
    cookies = {"csrf_token": csrf_tok}

    perm_job = CommunicationJob(
        channel="PUSH",
        recipient="fcm-dead-tok",
        template_name="ACHIEVEMENT_UNLOCKED",
        payload={"title": "Badge", "body": "Unlocked"},
        status="DEAD_LETTER",
        attempts=1,
        last_error="[Permanent FCM token error] UNREGISTERED",
        idempotency_key=f"perm_{uuid.uuid4().hex}",
    )
    trans_job = CommunicationJob(
        channel="EMAIL",
        recipient="retry@example.com",
        template_name="APPLICATION_APPROVED",
        payload={"name": "Tester"},
        status="DEAD_LETTER",
        attempts=4,
        last_error="SMTP timeout",
        idempotency_key=f"trans_{uuid.uuid4().hex}",
    )
    async_db.add_all([perm_job, trans_job])
    await async_db.commit()

    # Permanent FCM token failure must be rejected (400)
    r_perm = await client.post(
        f"/api/v1/admin/outbox/jobs/{perm_job.id}/retry",
        headers=headers,
        cookies=cookies,
    )
    assert r_perm.status_code == 400
    assert "PERMANENT_FAILURE_NOT_RETRYABLE" in r_perm.text

    # Transient DLQ job can be requeued with audit log
    r_trans = await client.post(
        f"/api/v1/admin/outbox/jobs/{trans_job.id}/retry",
        headers=headers,
        cookies=cookies,
    )
    assert r_trans.status_code == 200
    await async_db.refresh(trans_job)
    assert trans_job.status == "PENDING"
    assert trans_job.attempts == 0

    audit = (
        await async_db.execute(
            select(AuditLog).where(
                AuditLog.resource_id == str(trans_job.id),
                AuditLog.actor_user_id == admin.id,
            )
        )
    ).scalar_one_or_none()
    assert audit is not None


@pytest.mark.asyncio
async def test_admin_achievements_overview_and_awards_endpoints(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Admin overview and filtered awards endpoints enforce RBAC and return real metrics."""
    admin = User(
        email=f"admin_ov_{uuid.uuid4().hex[:8]}@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    vol = User(
        email=f"vol_ov_{uuid.uuid4().hex[:8]}@example.com",
        password_hash=get_password_hash("Pass123!"),
        role="VOLUNTEER",
        status="APPROVED",
        is_active=True,
    )
    async_db.add_all([admin, vol])
    await async_db.flush()
    vp = VolunteerProfile(
        user_id=vol.id,
        first_name="Ov",
        last_name="Tester",
        mobile_number=f"+9194{uuid.uuid4().int % 100000000:08d}",
        age=23,
        gender="MALE",
        category="STUDENT",
    )
    async_db.add(vp)
    await async_db.commit()

    await achievement_engine.evaluate_volunteer(async_db, vp.id, trigger_source="TEST")
    await async_db.commit()

    vol_login = await client.post(
        "/api/v1/auth/login",
        json={"email": vol.email, "password": "Pass123!"},
    )
    assert vol_login.status_code == 200
    vol_tok = vol_login.json()["access_token"]
    r_forbid = await client.get(
        "/api/v1/admin/achievements/overview",
        headers={"Authorization": f"Bearer {vol_tok}"},
    )
    assert r_forbid.status_code == 403

    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": "AdminPass123!"},
    )
    assert admin_login.status_code == 200
    admin_tok = admin_login.json()["access_token"]
    r_ov = await client.get(
        "/api/v1/admin/achievements/overview",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert r_ov.status_code == 200
    ov_data = r_ov.json()
    assert ov_data["total_definitions"] >= 19
    assert ov_data["active_definitions"] == 19
    assert ov_data["total_awards"] >= 1

    r_awards = await client.get(
        "/api/v1/admin/achievements/awards?search=Ov",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert r_awards.status_code == 200
    assert r_awards.json()["total"] >= 1
