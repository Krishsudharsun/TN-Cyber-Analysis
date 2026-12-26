"""Evidence files: written once, made read-only, hashed (FR-13, NFR-05)."""
import hashlib
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from .. import config
from ..models import Evidence


def save(
    db: Session, website_id: int, kind: str, data: bytes, source: str, suffix: str = ""
) -> Evidence:
    suffix = suffix or {"screenshot": "png", "qr": "png", "html": "html.txt", "text": "txt"}[kind]
    relative = Path(str(website_id)) / f"{uuid.uuid4().hex}.{suffix}"
    path = config.EVIDENCE_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:  # "x": fail rather than overwrite
        handle.write(data)
    path.chmod(0o444)
    record = Evidence(
        website_id=website_id,
        kind=kind,
        file_path=relative.as_posix(),
        sha256=hashlib.sha256(data).hexdigest(),
        source_reference=source,
    )
    db.add(record)
    return record


def path_of(record: Evidence) -> Path:
    return config.EVIDENCE_DIR / record.file_path


def verify(record: Evidence) -> dict:
    path = path_of(record)
    actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    return {"recorded": record.sha256, "actual": actual, "match": actual == record.sha256}
