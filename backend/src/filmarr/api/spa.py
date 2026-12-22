"""Serve the built web UI (single-page app) from the backend."""

import logging
from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

logger = logging.getLogger(__name__)

SPA_FALLBACK = "index.html"
_NO_FALLBACK_PREFIXES = ("api/", "healthz")


class SpaStaticFiles(StaticFiles):
    """Static files with a fallback to the app shell for client-side routes."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            # Unknown API paths must stay JSON 404s instead of returning the HTML shell.
            if exc.status_code != 404 or path.startswith(_NO_FALLBACK_PREFIXES):
                raise
            return await super().get_response(SPA_FALLBACK, scope)


def mount_spa(app: FastAPI, static_dir: Path) -> None:
    if not (static_dir / SPA_FALLBACK).is_file():
        logger.warning("No web UI found in %s, serving the API only", static_dir)
        return
    app.mount("/", SpaStaticFiles(directory=static_dir), name="ui")
