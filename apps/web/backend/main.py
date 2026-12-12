"""
Windows Drive Space Manager - Backend Server
FastAPI application running on 127.0.0.1 with CORS, REST API routes, and automation services.
"""

from __future__ import annotations

import sys
import os
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from core.config import settings
from core.database import init_db
from services.automation_service import AutomationService
from apps.web.backend.api.router import router as api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize DB schema
    init_db()
    # Start automation scheduler
    AutomationService.start_scheduler()
    yield
    # Stop scheduler on shutdown
    AutomationService.stop_scheduler()


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description="Local Windows storage management and disk intelligence platform.",
    lifespan=lifespan,
)

# Allow local frontend origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8765",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/healthz")
def healthcheck():
    return {"status": "ok", "app": settings.app_name, "version": settings.version}


# Register REST endpoints
app.include_router(api_router)

# Serve web frontend build if compiled (must be mounted after API routes)
dist_dir = Path(__file__).parent.parent / "frontend" / "dist"
if dist_dir.exists():
    app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")


def run_server():
    """Runs uvicorn bound strictly to 127.0.0.1."""
    import uvicorn
    uvicorn.run(
        app,
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


if __name__ == "__main__":
    run_server()
