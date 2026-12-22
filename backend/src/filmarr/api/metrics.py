"""Prometheus metrics at ``/metrics`` (docs/betrieb.md#überwachung, FP-18.3).

Outside ``/api`` on purpose, like ``/healthz``: scrapers send the API key as
``Authorization: Bearer <key>``, which every Prometheus-compatible scraper supports, or as
``X-Api-Key``. Without a valid key the answer is 401, so the counts never leak. A login cookie
opens nothing here. ``/healthz`` stays open and lean.
"""

import asyncio
import time
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi import status as http_status
from fastapi.responses import PlainTextResponse

from filmarr.api.security import API_KEY_HEADER
from filmarr.backup import list_backups
from filmarr.config import Settings
from filmarr.context import AppContext
from filmarr.core.auth import AuthService
from filmarr.core.live import get_live_feed
from filmarr.core.system.metrics import CONTENT_TYPE, Runtime, render_metrics
from filmarr.core.system.readings import get_readings

router = APIRouter(tags=["health"])


def _api_key(request: Request) -> str | None:
    key = request.headers.get(API_KEY_HEADER)
    if key:
        return key.strip()
    scheme, _, credentials = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return credentials.strip()
    return None


def _last_full_backup(settings: Settings) -> datetime | None:
    return next(
        (backup.created_at for backup in list_backups(settings) if backup.kind == "full"), None
    )


@router.get("/metrics", include_in_schema=False)
async def metrics(request: Request) -> PlainTextResponse:
    state = request.app.state
    auth: AuthService = state.auth
    key = _api_key(request)
    if key is None or auth.authenticate_api_key(key) is None:
        raise HTTPException(
            http_status.HTTP_401_UNAUTHORIZED,
            "API key required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    context: AppContext = state.context
    body = await render_metrics(
        state.session_factory,
        Runtime(
            uptime_seconds=time.monotonic() - state.started_at,
            live_connections=get_live_feed(context).subscribers,
            readings=get_readings(context).latest,
            last_backup_at=await asyncio.to_thread(_last_full_backup, state.settings),
        ),
    )
    return PlainTextResponse(body, media_type=CONTENT_TYPE)
