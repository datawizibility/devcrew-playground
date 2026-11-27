import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.models import Vendor
from app.services.audit import record_audit

router = APIRouter(prefix="/vendors", tags=["vendors"])


class VendorCreate(BaseModel):
    legal_name: str = Field(min_length=1, max_length=255)
    gstin: str | None = Field(default=None, max_length=15)
    pan: str | None = Field(default=None, max_length=10)
    udyam_number: str | None = Field(default=None, max_length=30)
    email: str | None = None
    phone: str | None = None
    is_msme: bool = False


class VendorUpdate(BaseModel):
    legal_name: str | None = None
    gstin: str | None = None
    pan: str | None = None
    udyam_number: str | None = None
    email: str | None = None
    phone: str | None = None
    is_msme: bool | None = None
    is_active: bool | None = None


class VendorOut(VendorCreate):
    id: uuid.UUID
    tenant_id: uuid.UUID
    is_active: bool

    model_config = {"from_attributes": True}


@router.post("", response_model=VendorOut, status_code=201)
async def create_vendor(
    payload: VendorCreate,
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> Vendor:
    vendor = Vendor(tenant_id=auth.tenant_id, **payload.model_dump())
    session.add(vendor)
    await session.flush()
    await record_audit(
        session,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        action="vendor.created",
        entity_type="vendor",
        entity_id=vendor.id,
        payload={"legal_name": vendor.legal_name},
    )
    return vendor


@router.get("", response_model=list[VendorOut])
async def list_vendors(
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
) -> list[Vendor]:
    result = await session.execute(select(Vendor).where(Vendor.is_active.is_(True)).order_by(Vendor.legal_name))
    return list(result.scalars().all())


@router.get("/{vendor_id}", response_model=VendorOut)
async def get_vendor(
    vendor_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
) -> Vendor:
    vendor = await session.get(Vendor, vendor_id)
    if vendor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vendor not found")
    return vendor


@router.patch("/{vendor_id}", response_model=VendorOut)
async def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorUpdate,
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> Vendor:
    vendor = await session.get(Vendor, vendor_id)
    if vendor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vendor not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(vendor, field, value)
    await session.flush()
    await record_audit(
        session,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        action="vendor.updated",
        entity_type="vendor",
        entity_id=vendor.id,
        payload=payload.model_dump(exclude_unset=True),
    )
    return vendor
