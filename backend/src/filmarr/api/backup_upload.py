"""Receive an uploaded backup (FP-18.2).

The file comes as the raw request body (``application/octet-stream``), not as a form: it is
written to disk while it arrives, needs no form parser and can be refused before a single byte
is read. The file name travels percent-encoded in a header, only for the messages.
"""

import asyncio
import logging
import os
import tempfile
from pathlib import Path
from urllib.parse import unquote

from fastapi import HTTPException, Request
from fastapi import status as http_status

from filmarr import backup as backups
from filmarr.backup import BackupError, BackupInfo, UnknownRevisionError, store_upload
from filmarr.config import Settings

logger = logging.getLogger(__name__)

FILENAME_HEADER = "X-Backup-Filename"


def _too_large() -> HTTPException:
    return HTTPException(
        http_status.HTTP_413_CONTENT_TOO_LARGE,
        f"Die Datei ist größer als {backups.MAX_UPLOAD_BYTES // 1024**3} GB",
    )


def _new_file(directory: Path) -> tuple[int, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=directory, prefix=".upload-")
    return descriptor, Path(name)


async def receive(request: Request, directory: Path) -> Path:
    """Write the request body into a new file in ``directory`` (readable by the owner only)."""
    limit = backups.MAX_UPLOAD_BYTES
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise _too_large()
    descriptor, path = await asyncio.to_thread(_new_file, directory)
    size = 0
    try:
        with os.fdopen(descriptor, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise _too_large()
                await asyncio.to_thread(out.write, chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    if size == 0:
        path.unlink(missing_ok=True)
        raise HTTPException(http_status.HTTP_422_UNPROCESSABLE_CONTENT, "Es kam keine Datei an")
    return path


async def store(request: Request, settings: Settings) -> BackupInfo:
    """Receive the upload, check it and keep it as backup ``uploaded``.

    422 for a file that is no backup of Filmarr or is damaged, 409 for a backup of a newer
    version, 413 for a file that is too large.
    """
    raw_name = request.headers.get(FILENAME_HEADER)
    filename = unquote(raw_name) if raw_name else ""
    upload = await receive(request, settings.backup_dir)
    try:
        return await asyncio.to_thread(store_upload, settings, upload, filename=filename)
    except UnknownRevisionError as exc:
        raise HTTPException(http_status.HTTP_409_CONFLICT, str(exc)) from exc
    except BackupError as exc:
        raise HTTPException(http_status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    finally:
        upload.unlink(missing_ok=True)
