import json
import os
import uuid
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.models.document import Document
from app.models.invoice import Invoice, InvoiceLine
from app.models.vendor import Vendor
from app.schemas.invoice import InvoiceIntakeResponse, InvoiceOut
from app.services.audit import record_audit
from app.services.duplicate import check_content_duplicate, compute_content_hash
from app.services.e_invoice import is_irp_einvoice, parse_irp_einvoice
from app.services.storage import get_storage

router = APIRouter(prefix="/invoices", tags=["invoices"])

MAX_UPLOAD_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB
ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".json"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/pjpeg",
    "image/tiff",
    "application/json",
    "text/json",
    "text/plain",
}


async def _process_intake(
    session: AsyncSession,
    auth: AuthContext,
    content: bytes,
    filename: str,
    content_type: str,
    source: str = "upload",
) -> tuple[Invoice, Document]:
    chash = compute_content_hash(content)
    existing = await check_content_duplicate(session, chash)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Duplicate invoice document detected",
                "existing_document_id": str(existing.id),
                "invoice_id": str(existing.invoice_id) if existing.invoice_id else None,
            },
        )

    storage = get_storage()
    storage_key = storage.upload(
        content=content,
        filename=filename,
        content_type=content_type,
        prefix=str(auth.tenant_id),
    )

    is_einv = is_irp_einvoice(content)
    if is_einv:
        try:
            parsed = parse_irp_einvoice(content)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Malformed e-invoice payload: {e}",
            )
        vendor_id = None
        if parsed.seller_gstin:
            stmt = select(Vendor).where(Vendor.gstin == parsed.seller_gstin).limit(1)
            vendor = (await session.execute(stmt)).scalar_one_or_none()
            if not vendor:
                vendor = Vendor(
                    tenant_id=auth.tenant_id,
                    legal_name=parsed.seller_legal_name or "Unknown Seller",
                    gstin=parsed.seller_gstin,
                )
                session.add(vendor)
                await session.flush()
            vendor_id = vendor.id

        invoice = Invoice(
            tenant_id=auth.tenant_id,
            invoice_number=parsed.invoice_number,
            invoice_date=parsed.invoice_date,
            vendor_id=vendor_id,
            status="extracted",
            intake_source=source,
            is_e_invoice=True,
            irn=parsed.irn,
            total_amount=parsed.total_amount,
            taxable_amount=parsed.taxable_amount,
            tax_amount=parsed.tax_amount,
            raw_metadata=parsed.raw_payload,
        )
        session.add(invoice)
        await session.flush()

        for line_item in parsed.lines:
            line = InvoiceLine(
                tenant_id=auth.tenant_id,
                invoice_id=invoice.id,
                line_number=line_item.line_number,
                item_description=line_item.item_description,
                hsn_code=line_item.hsn_code,
                quantity=line_item.quantity,
                unit_price=line_item.unit_price,
                taxable_amount=line_item.taxable_amount,
                tax_rate=line_item.tax_rate,
                cgst_amount=line_item.cgst_amount,
                sgst_amount=line_item.sgst_amount,
                igst_amount=line_item.igst_amount,
                total_amount=line_item.total_amount,
            )
            session.add(line)
    else:
        invoice = Invoice(
            tenant_id=auth.tenant_id,
            status="intake",
            intake_source=source,
            is_e_invoice=False,
        )
        session.add(invoice)
        await session.flush()

    doc = Document(
        tenant_id=auth.tenant_id,
        invoice_id=invoice.id,
        file_name=filename,
        file_type=content_type,
        file_size_bytes=len(content),
        content_hash=chash,
        storage_key=storage_key,
    )
    session.add(doc)
    await session.flush()

    await record_audit(
        session,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        action="invoice.uploaded",
        entity_type="invoice",
        entity_id=invoice.id,
        payload={
            "document_id": str(doc.id),
            "file_name": doc.file_name,
            "is_e_invoice": invoice.is_e_invoice,
        },
    )

    return invoice, doc


@router.post("/upload", response_model=InvoiceIntakeResponse, status_code=201)
async def upload_invoice(
    file: UploadFile = File(...),
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> InvoiceIntakeResponse:
    filename = file.filename or "invoice"
    raw_content_type = (file.content_type or "application/octet-stream").lower().split(";")[0].strip()

    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS or raw_content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Allowed formats: PDF, PNG, JPEG, TIFF, JSON",
        )

    content = await file.read()
    if len(content) > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File size exceeds maximum allowed limit of 25MB ({len(content)} bytes)",
        )

    invoice, doc = await _process_intake(
        session=session,
        auth=auth,
        content=content,
        filename=filename,
        content_type=raw_content_type,
        source="upload",
    )
    return InvoiceIntakeResponse(
        invoice_id=invoice.id,
        document_id=doc.id,
        status=invoice.status,
        is_e_invoice=invoice.is_e_invoice,
        message="Invoice document uploaded successfully",
    )


@router.post("/json", response_model=InvoiceIntakeResponse, status_code=201)
async def intake_json_invoice(
    payload: dict[str, Any],
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> InvoiceIntakeResponse:
    content = json.dumps(payload).encode("utf-8")
    if len(content) > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Payload size exceeds maximum allowed limit of 25MB ({len(content)} bytes)",
        )
    invoice, doc = await _process_intake(
        session=session,
        auth=auth,
        content=content,
        filename="invoice.json",
        content_type="application/json",
        source="api",
    )
    return InvoiceIntakeResponse(
        invoice_id=invoice.id,
        document_id=doc.id,
        status=invoice.status,
        is_e_invoice=invoice.is_e_invoice,
        message="Invoice JSON ingested successfully",
    )


@router.get("", response_model=list[InvoiceOut])
async def list_invoices(
    status: str | None = None,
    limit: int = 50,
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
) -> list[Invoice]:
    stmt = (
        select(Invoice)
        .where(Invoice.tenant_id == auth.tenant_id)
        .options(selectinload(Invoice.documents), selectinload(Invoice.lines))
        .order_by(Invoice.created_at.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(Invoice.status == status)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.get("/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
) -> Invoice:
    stmt = (
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.tenant_id == auth.tenant_id)
        .options(selectinload(Invoice.documents), selectinload(Invoice.lines))
    )
    result = await session.execute(stmt)
    invoice = result.scalar_one_or_none()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return invoice


@router.get("/{invoice_id}/document")
async def download_invoice_document(
    invoice_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
) -> Response:
    stmt = select(Document).where(Document.invoice_id == invoice_id).limit(1)
    result = await session.execute(stmt)
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    storage = get_storage()
    data = storage.download(doc.storage_key)
    safe_preview_types = {"application/pdf", "image/png", "image/jpeg", "image/pjpeg"}
    raw_type = (doc.file_type or "application/octet-stream").lower().split(";")[0].strip()
    disposition = "inline" if raw_type in safe_preview_types else "attachment"
    sanitized_name = (doc.file_name or "document").replace("\r", "").replace("\n", "").replace('"', "")

    return Response(
        content=data,
        media_type=raw_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{sanitized_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
