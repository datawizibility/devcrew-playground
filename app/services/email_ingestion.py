import email
import email.header
import imaplib
import logging
import os
import uuid

logger = logging.getLogger(__name__)

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.invoice import Invoice, InvoiceLine
from app.models.vendor import Vendor
from app.services.audit import record_audit
from app.services.compliance.runner import run_compliance_gate
from app.services.duplicate import check_content_duplicate, compute_content_hash
from app.services.e_invoice import is_irp_einvoice, parse_irp_einvoice
from app.services.storage import get_storage

ALLOWED_ATTACHMENT_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".json"}
ALLOWED_ATTACHMENT_MIMES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/pjpeg",
    "image/tiff",
    "application/json",
    "text/json",
    "text/plain",
}


class InboundEmailMessage(BaseModel):
    from_address: str
    to_address: str | None = None
    subject: str = ""
    body_text: str | None = None
    message_id: str | None = None
    # List of (filename, file_bytes, content_type)
    attachments: list[tuple[str, bytes, str]] = Field(default_factory=list)


class EmailConnectionConfig(BaseModel):
    imap_host: str = Field(description="IMAP server, e.g. imap.gmail.com or outlook.office365.com")
    imap_port: int = Field(default=993)
    username: str = Field(description="Mailbox email address, e.g. invoices@company.com")
    password: str = Field(description="Mailbox App Password / credentials")
    use_ssl: bool = Field(default=True)
    folder: str = Field(default="INBOX")
    mark_as_read: bool = Field(default=True)


async def process_inbound_email(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    email_msg: InboundEmailMessage,
) -> list[Invoice]:
    """
    Parses and ingests invoice attachments from an inbound email message.
    Automatically handles duplicate detection, storage persistence, e-invoice parsing,
    audit tracking, and triggers the India Statutory Compliance Gate.
    """
    created_invoices: list[Invoice] = []
    storage = get_storage()

    for filename, content, content_type in email_msg.attachments:
        ext = os.path.splitext(filename)[1].lower()
        clean_mime = (content_type or "application/octet-stream").lower().split(";")[0].strip()

        # Filter out email signature icons, unsupported file types
        if ext not in ALLOWED_ATTACHMENT_EXTENSIONS and clean_mime not in ALLOWED_ATTACHMENT_MIMES:
            continue

        # 1. Content Hash Deduplication
        chash = compute_content_hash(content)
        existing_doc = await check_content_duplicate(session, chash)
        if existing_doc:
            continue

        # 2. Upload to Storage
        storage_key = storage.upload(
            content=content,
            filename=filename,
            content_type=clean_mime,
            prefix=str(tenant_id),
        )

        email_metadata = {
            "email_from": email_msg.from_address,
            "email_to": email_msg.to_address,
            "email_subject": email_msg.subject,
            "message_id": email_msg.message_id,
        }

        # 3. Check for Deterministic IRP E-Invoice JSON
        is_einv = is_irp_einvoice(content)
        if is_einv:
            parsed = parse_irp_einvoice(content)
            vendor_id = None
            if parsed.seller_gstin:
                stmt = select(Vendor).where(Vendor.gstin == parsed.seller_gstin).limit(1)
                vendor = (await session.execute(stmt)).scalar_one_or_none()
                if not vendor:
                    vendor = Vendor(
                        tenant_id=tenant_id,
                        legal_name=parsed.seller_legal_name or "Unknown Seller",
                        gstin=parsed.seller_gstin,
                        email=email_msg.from_address,
                    )
                    session.add(vendor)
                    await session.flush()
                vendor_id = vendor.id

            merged_meta = {**email_metadata, **parsed.raw_payload}
            invoice = Invoice(
                tenant_id=tenant_id,
                invoice_number=parsed.invoice_number,
                invoice_date=parsed.invoice_date,
                vendor_id=vendor_id,
                status="extracted",
                intake_source="email",
                is_e_invoice=True,
                irn=parsed.irn,
                total_amount=parsed.total_amount,
                taxable_amount=parsed.taxable_amount,
                tax_amount=parsed.tax_amount,
                raw_metadata=merged_meta,
            )
            session.add(invoice)
            await session.flush()

            for line_item in parsed.lines:
                line = InvoiceLine(
                    tenant_id=tenant_id,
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
            await session.flush()
        else:
            # Non-e-invoice PDF / image attachment
            # Try to associate vendor if from_address matches existing vendor email
            stmt = select(Vendor).where(Vendor.email == email_msg.from_address).limit(1)
            v = (await session.execute(stmt)).scalar_one_or_none()

            invoice = Invoice(
                tenant_id=tenant_id,
                vendor_id=v.id if v else None,
                status="intake",
                intake_source="email",
                is_e_invoice=False,
                raw_metadata=email_metadata,
            )
            session.add(invoice)
            await session.flush()

        # 4. Attach Document Record
        doc = Document(
            tenant_id=tenant_id,
            invoice_id=invoice.id,
            file_name=filename,
            file_type=clean_mime,
            file_size_bytes=len(content),
            content_hash=chash,
            storage_key=storage_key,
        )
        session.add(doc)
        await session.flush()

        # 5. Immutable Audit Event
        await record_audit(
            session=session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="invoice.ingested_from_email",
            entity_type="invoice",
            entity_id=invoice.id,
            payload={
                "email_from": email_msg.from_address,
                "email_subject": email_msg.subject,
                "file_name": filename,
                "is_e_invoice": invoice.is_e_invoice,
            },
        )

        # 6. Automatically Run India Statutory Compliance Gate
        try:
            await run_compliance_gate(
                session=session,
                invoice_id=invoice.id,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
            )
            await session.refresh(invoice)
        except Exception as e:
            logger.warning("Statutory compliance gate deferred for email invoice %s: %s", invoice.id, e)

        created_invoices.append(invoice)

    return created_invoices


def poll_imap_mailbox(config: EmailConnectionConfig) -> list[InboundEmailMessage]:
    """
    Connects to the configured IMAP mailbox over SSL, searches for unread messages,
    extracts metadata and attachments, and optionally marks messages as read.
    """
    messages: list[InboundEmailMessage] = []

    if config.use_ssl:
        client = imaplib.IMAP4_SSL(config.imap_host, config.imap_port)
    else:
        client = imaplib.IMAP4(config.imap_host, config.imap_port)

    try:
        client.login(config.username, config.password)
        client.select(config.folder)

        # Search for unread messages
        status, search_data = client.search(None, "(UNSEEN)")
        if status != "OK" or not search_data or not search_data[0]:
            return messages

        msg_ids = search_data[0].split()

        for msg_id in msg_ids:
            res, data = client.fetch(msg_id, "(RFC822)")
            if res != "OK" or not data or not data[0]:
                continue

            raw_email = data[0][1]
            parsed_msg = email.message_from_bytes(raw_email)

            # Extract Subject
            subject, encoding = email.header.decode_header(parsed_msg.get("Subject", ""))[0]
            if isinstance(subject, bytes):
                subject = subject.decode(encoding or "utf-8", errors="replace")

            from_addr = parsed_msg.get("From", "")
            to_addr = parsed_msg.get("To", "")
            msg_identifier = parsed_msg.get("Message-ID", "")

            # Extract Attachments
            attachments: list[tuple[str, bytes, str]] = []
            body_text = ""

            for part in parsed_msg.walk():
                content_type = part.get_content_type()
                content_disposition = str(part.get("Content-Disposition", ""))

                if "attachment" in content_disposition.lower() or part.get_filename():
                    filename = part.get_filename()
                    if filename:
                        h_filename, h_enc = email.header.decode_header(filename)[0]
                        if isinstance(h_filename, bytes):
                            filename = h_filename.decode(h_enc or "utf-8", errors="replace")
                        payload_bytes = part.get_payload(decode=True)
                        if payload_bytes:
                            attachments.append((filename, payload_bytes, content_type))
                elif content_type == "text/plain" and not body_text:
                    payload = part.get_payload(decode=True)
                    if payload:
                        body_text = payload.decode("utf-8", errors="replace")

            if attachments:
                messages.append(
                    InboundEmailMessage(
                        from_address=from_addr,
                        to_address=to_addr,
                        subject=subject,
                        body_text=body_text,
                        message_id=msg_identifier,
                        attachments=attachments,
                    )
                )

            if config.mark_as_read:
                client.store(msg_id, "+FLAGS", "\\Seen")

    finally:
        try:
            client.close()
            client.logout()
        except Exception:
            pass

    return messages
