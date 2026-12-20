"""
main.py
-------
FastAPI web server for the Autonomous Internship Agent (v3 Multi-User).
Provides Supabase-authenticated REST APIs, health checks, and serves the
compiled React SPA frontend.
"""

from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager

# Ensure stdout/stderr flush immediately on cloud hosts
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

from tools.log_filter import SecretRedactingFilter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger().addFilter(SecretRedactingFilter())
logger = logging.getLogger(__name__)

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config.settings import settings
from db.database import init_db
from routers import (
    account,
    admin,
    auth_invites,
    health,
    matches,
    notifications,
    preferences,
    profile,
    sources_companies,
    usage,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite dev/test schema on startup (Postgres uses Alembic)."""
    try:
        init_db()
    except Exception as exc:
        logger.error("Database startup check warning: %s", exc)
    yield


app = FastAPI(
    title="Autonomous Internship Agent API",
    description="Multi-user internship discovery, matching, and tracking API.",
    version="3.0.0",
    lifespan=lifespan,
)

# CORS middleware — explicit origin allowlist, full REST methods
_cors_origins = settings.cors_allowed_origins if settings.cors_allowed_origins else []
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=bool(_cors_origins),
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    """Attach baseline defensive HTTP security headers to all responses."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response

# API Routers
app.include_router(health.router)
app.include_router(auth_invites.router)
app.include_router(profile.router)
app.include_router(preferences.router)
app.include_router(sources_companies.router)
app.include_router(matches.router)
app.include_router(notifications.router)
app.include_router(account.router)
app.include_router(usage.router)
app.include_router(admin.router)

# Static frontend assets
dist_dir = os.path.join(BASE_DIR, "frontend", "dist")
assets_dir = os.path.join(dist_dir, "assets")
if os.path.exists(assets_dir):
    app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")


@app.api_route("/api/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def api_not_found(full_path: str):
    """Ensure unknown /api/* paths return 404 JSON instead of the SPA index."""
    return JSONResponse(status_code=404, content={"detail": f"API route '/api/{full_path}' not found"})


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    """Serve compiled React SPA for all non-API routes."""
    index_file = os.path.join(dist_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {
        "message": "Autonomous Internship Agent API v3 running. Build frontend with 'npm run build' inside frontend/."
    }
