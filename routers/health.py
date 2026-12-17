"""
routers/health.py
-----------------
Public health-check endpoints for Render and uptime monitors.
"""

from __future__ import annotations

from fastapi import APIRouter

from db.database import check_db_connection

router = APIRouter(tags=["health"])


@router.get("/api/health")
@router.get("/health")
async def health_check():
    """Return service and database connectivity status (no auth required)."""
    db_ok = check_db_connection()
    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
        "version": "3.0.0",
    }
