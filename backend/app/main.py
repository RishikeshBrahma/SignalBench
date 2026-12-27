"""FastAPI application entry point for SignalBench."""

from fastapi import FastAPI

app = FastAPI(title="SignalBench API", version="0.1.0")


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok"}
