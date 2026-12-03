from __future__ import annotations

from fastapi import HTTPException, Request, UploadFile

from app.config import settings
from app.store import Store


def get_store(request: Request) -> Store:
    return request.app.state.store


def read_upload(upload: UploadFile, label: str, allowed: tuple[str, ...]) -> bytes:
    name = (upload.filename or "").lower()
    if not name.endswith(allowed):
        raise HTTPException(status_code=415, detail=f"{label}: only {', '.join(allowed)} files are accepted")
    data = upload.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail=f"{label}: file is larger than {settings.max_upload_bytes} bytes")
    if not data.strip():
        raise HTTPException(status_code=422, detail=f"{label}: file is empty")
    return data
