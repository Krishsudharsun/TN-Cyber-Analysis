import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..db import get_db
from ..models import ColumnMapping, Complaint, Upload, User
from ..security import audit, current_user
from ..services import ai_worker, ingest

router = APIRouter(prefix="/api", tags=["uploads"])


def _read(file: UploadFile) -> bytes:
    data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 10 MB")
    return data


def _public(upload: Upload) -> dict:
    return {
        "id": upload.id,
        "filename": upload.filename,
        "user": upload.user,
        "time": upload.time,
        "loaded": upload.loaded,
        "skipped": upload.skipped,
        "failed": upload.failed,
        "errors": upload.errors,
    }


@router.post("/uploads/preview")
def preview(file: UploadFile = File(), _: User = Depends(current_user)) -> dict:
    try:
        header, body = ingest.read_table(file.filename or "", _read(file))
    except ingest.FileError as error:
        raise HTTPException(422, str(error)) from error
    return {"columns": [h for h in header if h], "sample": body[:3], "header": header,
            "rows": len(body)}


@router.post("/uploads", status_code=201)
def create_upload(
    file: UploadFile = File(),
    mapping: str = Form(),
    save_as: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    try:
        parsed = json.loads(mapping)
        if not isinstance(parsed, dict):
            raise ValueError
    except ValueError as error:
        raise HTTPException(422, "Column mapping is not valid") from error
    ai_status = "pending" if config.AI_ENABLED else "disabled"
    try:
        upload = ingest.load(
            db, file.filename or "upload", _read(file), parsed, user.username, ai_status
        )
    except ingest.FileError as error:
        db.rollback()
        raise HTTPException(422, str(error)) from error
    if name := save_as.strip()[:64]:
        saved = db.scalar(select(ColumnMapping).where(ColumnMapping.name == name))
        if saved:
            saved.mapping = parsed
        else:
            db.add(ColumnMapping(name=name, mapping=parsed))
    audit(
        db,
        user.username,
        "upload",
        f"{upload.filename} sha256={upload.sha256} loaded={upload.loaded} "
        f"skipped={upload.skipped} failed={upload.failed}",
    )
    db.commit()
    if config.AI_ENABLED:
        ai_worker.enqueue(
            list(db.scalars(select(Complaint.id).where(Complaint.upload_id == upload.id)))
        )
    return _public(upload)


@router.get("/uploads")
def list_uploads(_: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    return [_public(u) for u in db.scalars(select(Upload).order_by(Upload.id.desc()).limit(20))]


@router.get("/mappings")
def list_mappings(_: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    return [
        {"name": m.name, "mapping": m.mapping}
        for m in db.scalars(select(ColumnMapping).order_by(ColumnMapping.name))
    ]
