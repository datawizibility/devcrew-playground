from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_current_user, get_tenant_db
from app.models import AuditEvent

router = APIRouter(tags=["audit"])


@router.get("/audit-events")
async def list_audit_events(
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
    limit: int = 100,
) -> list[dict]:
    if auth.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin role required")
    result = await session.execute(
        select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)
    )
    return [
        {
            "id": str(e.id),
            "action": e.action,
            "entity_type": e.entity_type,
            "entity_id": str(e.entity_id) if e.entity_id else None,
            "payload": e.payload,
            "created_at": e.created_at.isoformat(),
        }
        for e in result.scalars().all()
    ]
