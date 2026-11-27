import json
import random
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_current_user, get_tenant_db, require_role
from app.services.email_ingestion import (
    EmailConnectionConfig,
    InboundEmailMessage,
    poll_imap_mailbox,
    process_inbound_email,
)

router = APIRouter(prefix="/inbound-email", tags=["inbound-email"])


class SimulateEmailRequest(BaseModel):
    sender: str = Field(default="accounts@bharattools.test", description="Sender email address")
    subject: str = Field(default="Tax Invoice INV-2026-884 for Machine Components", description="Email subject")
    invoice_type: str = Field(default="einvoice", description="'einvoice' or 'pdf'")
    invoice_number: str | None = Field(default=None)
    amount: float = Field(default=118000.0)


class EmailPollResponse(BaseModel):
    success: bool
    message: str
    emails_polled: int
    invoices_created: int
    invoices: list[dict[str, Any]]


@router.post("/poll-now", response_model=EmailPollResponse)
async def poll_email_inbox(
    config: EmailConnectionConfig,
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> EmailPollResponse:
    """
    Connects to the enterprise IMAP mailbox, retrieves unread emails with invoice attachments,
    ingests them into the tenant ledger, and runs the Indian Statutory Compliance Gate.
    """
    try:
        messages = poll_imap_mailbox(config)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to connect to IMAP server '{config.imap_host}:{config.imap_port}': {e}",
        )

    all_created = []
    for msg in messages:
        invs = await process_inbound_email(
            session=session,
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
            email_msg=msg,
        )
        for inv in invs:
            all_created.append(
                {
                    "invoice_id": str(inv.id),
                    "invoice_number": inv.invoice_number,
                    "status": inv.status,
                    "intake_source": inv.intake_source,
                    "total_amount": str(inv.total_amount) if inv.total_amount else None,
                    "is_e_invoice": inv.is_e_invoice,
                    "email_from": msg.from_address,
                    "email_subject": msg.subject,
                }
            )

    return EmailPollResponse(
        success=True,
        message=f"Successfully polled {len(messages)} unread email(s) with invoice attachments.",
        emails_polled=len(messages),
        invoices_created=len(all_created),
        invoices=all_created,
    )


@router.post("/simulate", status_code=201)
async def simulate_inbound_vendor_email(
    payload: SimulateEmailRequest,
    auth: AuthContext = Depends(require_role("admin", "ap_team", "finance_lead")),
    session: AsyncSession = Depends(get_tenant_db),
) -> dict[str, Any]:
    """
    Simulates an incoming email from a supplier with an attached invoice.
    Useful for demonstration and zero-setup testing without connecting a live mailbox.
    """
    rand_id = random.randint(1000, 9999)
    inv_num = payload.invoice_number or f"INV-EM-{rand_id}"

    if payload.invoice_type == "einvoice":
        taxable = round(payload.amount / 1.18, 2)
        gst = round(payload.amount - taxable, 2)
        half_gst = round(gst / 2, 2)

        einv_dict = {
            "Version": "1.1",
            "DocDtls": {"Typ": "INV", "No": inv_num, "Dt": "01/11/2026"},
            "SellerDtls": {"Gstin": "27AAPCS1234A1Z5", "LglNm": "Bharat Precision Tools Ltd", "Loc": "Mumbai"},
            "BuyerDtls": {"Gstin": "27AAACA9999A1Z1", "LglNm": "Acme Industries India Pvt Ltd", "Loc": "Pune"},
            "ItemList": [
                {
                    "SlNo": "1",
                    "PrdDesc": "Precision Machined End Mill Flanges",
                    "HsnCd": "8466",
                    "Qty": 10.0,
                    "UnitPrice": taxable / 10.0,
                    "AssAmt": taxable,
                    "GstRt": 18.0,
                    "IgstAmt": 0.0,
                    "CgstAmt": half_gst,
                    "SgstAmt": half_gst,
                    "TotItemVal": payload.amount,
                }
            ],
            "ValDtls": {
                "AssVal": taxable,
                "CgstVal": half_gst,
                "SgstVal": half_gst,
                "IgstVal": 0.0,
                "TotInvVal": payload.amount,
            },
            "Irn": f"a1b2c3d4e5f60123456789abcdef0123456789abcdef0123456789abcdef{rand_id}",
            "AckNo": 10987654321 + rand_id,
            "AckDt": "2026-11-01 10:30:00",
        }
        content = json.dumps(einv_dict, indent=2).encode("utf-8")
        filename = f"{inv_num}.json"
        content_type = "application/json"
    else:
        content = f"%PDF-1.4 Scanned invoice {inv_num} from {payload.sender} for amount INR {payload.amount}".encode()
        filename = f"{inv_num}.pdf"
        content_type = "application/pdf"

    email_msg = InboundEmailMessage(
        from_address=payload.sender,
        to_address="invoices@acme.test",
        subject=payload.subject,
        body_text=f"Please find attached invoice {inv_num}.",
        message_id=f"<msg-{rand_id}@supplier.com>",
        attachments=[(filename, content, content_type)],
    )

    created_invs = await process_inbound_email(
        session=session,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        email_msg=email_msg,
    )

    return {
        "success": True,
        "message": f"Simulated inbound email processed from '{payload.sender}'",
        "sender": payload.sender,
        "subject": payload.subject,
        "invoices_created": len(created_invs),
        "invoices": [
            {
                "invoice_id": str(inv.id),
                "invoice_number": inv.invoice_number,
                "status": inv.status,
                "intake_source": inv.intake_source,
                "total_amount": str(inv.total_amount) if inv.total_amount else None,
                "is_e_invoice": inv.is_e_invoice,
            }
            for inv in created_invs
        ],
    }


@router.post("/webhook", status_code=201)
async def inbound_email_webhook(
    from_email: str = Form(..., alias="from"),
    to_email: str | None = Form(None, alias="to"),
    subject: str = Form(""),
    body: str | None = Form(None, alias="text"),
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_tenant_db),
) -> dict[str, Any]:
    """
    Inbound email webhook endpoint compatible with email gateways (SendGrid Inbound Parse, Postmark, AWS SES).
    """
    file_bytes = await file.read()
    filename = file.filename or "invoice"
    content_type = file.content_type or "application/octet-stream"

    email_msg = InboundEmailMessage(
        from_address=from_email,
        to_address=to_email,
        subject=subject,
        body_text=body,
        attachments=[(filename, file_bytes, content_type)],
    )

    created_invs = await process_inbound_email(
        session=session,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        email_msg=email_msg,
    )

    return {
        "success": True,
        "invoices_created": len(created_invs),
        "invoices": [
            {
                "invoice_id": str(inv.id),
                "invoice_number": inv.invoice_number,
                "status": inv.status,
                "intake_source": inv.intake_source,
            }
            for inv in created_invs
        ],
    }
