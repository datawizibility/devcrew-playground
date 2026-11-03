from fastapi import FastAPI

from app.api.routes import auth, vendors

app = FastAPI(title="SmartAP India API", version="0.1.0")
app.include_router(auth.router)
app.include_router(vendors.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
