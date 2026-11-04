from fastapi import FastAPI

from app.api.routes import (
    analytics,
    approvals,
    audit,
    auth,
    compliance,
    erp,
    extraction,
    invoices,
    matching,
    reconciliation,
    vendors,
)

app = FastAPI(title="SmartAP India API", version="0.1.0")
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
app.include_router(audit.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
