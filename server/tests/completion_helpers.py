"""Completion request fixtures backed by real media records in the test database."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.integrations.cloudinary_client import cloudinary_client
from src.models.media import MediaAsset
from src.models.users import User
from src.schemas.gamification import EventCompletionRequest


async def seed_recap(db: AsyncSession, admin: User) -> EventCompletionRequest:
    public_id = f"maatram/event_covers/{admin.id}/{uuid.uuid4().hex}"
    asset = MediaAsset(
        public_id=public_id,
        secure_url=f"https://res.cloudinary.com/{cloudinary_client.cloud_name}/image/upload/v1/{public_id}.jpg",
        uploaded_by_user_id=admin.id,
        asset_type="EVENT_COVER",
        format="jpg",
        byte_size=2048,
    )
    db.add(asset)
    await db.flush()
    return EventCompletionRequest(
        event_description="Students practiced interviews & shared feedback in pairs.",
        event_image_id=asset.id,
    )
