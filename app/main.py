import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from sqlalchemy import text

from app.api.routes import (
    analytics,
    approvals,
    audit,
    auth,
    compliance,
    erp,
    extraction,
    inbound_email,
    invoices,
    matching,
    reconciliation,
    vendors,
)
from app.config import settings
from app.db import engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Production environment security assertions
    if settings.environment == "production":
        if settings.jwt_secret == "dev-secret-change-me-32-character-key!":
            raise RuntimeError("CRITICAL: Default JWT secret cannot be used in production!")

        async with engine.connect() as conn:
            is_super = await conn.scalar(text("SELECT usesuper FROM pg_user WHERE usename = CURRENT_USER"))
            if is_super:
                raise RuntimeError(
                    "CRITICAL: Application connected to PostgreSQL as superuser. "
                    "Superusers bypass Row-Level Security (RLS). Connect using non-superuser role 'smartap_app'."
                )
    yield


app = FastAPI(title="SmartAP India API", version="0.1.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(vendors.router)
app.include_router(invoices.router)
app.include_router(extraction.router)
app.include_router(compliance.router)
app.include_router(matching.router)
app.include_router(approvals.router)
app.include_router(erp.router)
app.include_router(analytics.router)
app.include_router(reconciliation.router)
app.include_router(inbound_email.router)
app.include_router(audit.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
@app.get("/app", response_class=HTMLResponse)
def serve_portal() -> HTMLResponse:
    portal_path = os.path.join(os.path.dirname(__file__), "static", "portal.html")
    if os.path.exists(portal_path):
        with open(portal_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse("<h1>SmartAP India Backend Active</h1><p>Visit <a href='/docs'>/docs</a></p>")
