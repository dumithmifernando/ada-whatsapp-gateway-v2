from datetime import datetime, timedelta

import pytest

from app.models.entities import Project
from app.services.session_manager import activate_session, end_session, get_active_session


@pytest.mark.asyncio
async def test_session_activation_replaces_existing_session(db_session, single_project):
    first = await activate_session(
        db_session,
        "94710000001",
        "94771234567",
        "billing-test",
        context={"source": "test"},
    )
    second = await activate_session(
        db_session,
        "94710000001",
        "94771234567",
        "billing-test",
    )

    active = await get_active_session(db_session, "94710000001", "94771234567")
    assert first.status == "closed"
    assert second.status == "active"
    assert active is not None
    assert active.id == second.id


@pytest.mark.asyncio
async def test_expired_session_is_closed_and_end_session_is_idempotent(
    db_session, single_project
):
    session = await activate_session(
        db_session,
        "94710000001",
        "94771234567",
        "billing-test",
        ttl_minutes=1,
    )
    session.expires_at = datetime.utcnow() - timedelta(seconds=1)
    await db_session.commit()

    assert await get_active_session(db_session, "94710000001", "94771234567") is None
    assert await end_session(db_session, "94710000001", "94771234567") == 0


@pytest.mark.asyncio
async def test_session_activation_rejects_project_not_bound_to_number(db_session):
    db_session.add(
        Project(
            code="unbound-project",
            name="Unbound Project",
            base_url="http://unbound.test",
            enabled=True,
        )
    )
    await db_session.commit()

    with pytest.raises(ValueError, match="not enabled for this WhatsApp number"):
        await activate_session(
            db_session,
            "94710000001",
            "94771234567",
            "unbound-project",
        )