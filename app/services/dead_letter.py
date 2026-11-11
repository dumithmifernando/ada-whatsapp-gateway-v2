import json

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import DeadLetter


async def record_dead_letter(
    db: AsyncSession,
    *,
    project_code: str | None,
    target_url: str,
    business_number: str | None,
    customer_number: str | None,
    ada_message_id: str | None,
    attempts: int,
    error: str,
    payload: dict,
) -> DeadLetter:
    row = DeadLetter(
        project_code=project_code,
        target_url=target_url,
        business_number=business_number,
        customer_number=customer_number,
        ada_message_id=ada_message_id,
        attempts=attempts,
        error=error,
        payload=json.dumps(payload, ensure_ascii=False),
        status="pending",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row