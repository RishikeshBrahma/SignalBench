"""FastAPI application entry point for SignalBench."""

from fastapi import FastAPI

from .api.v1 import router as api_v1_router

app = FastAPI(title="SignalBench API", version="0.1.0")
app.include_router(api_v1_router, prefix="/api/v1")


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok"}
