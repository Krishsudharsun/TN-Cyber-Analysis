"""Website visits, evidence, domain lookups, blacklist import and lookup setting."""
import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AppSetting, DomainIntel, Evidence, Indicator, ListEntry, User, Website
from ..security import audit, current_user, require_admin
from ..services import blacklist, correlate, evidence, intel, monitor, normalise, scoring, visit_worker

router = APIRouter(prefix="/api", tags=["websites"])
LOOKUPS = "lookups_enabled"
RELIABILITY = {"confirmed", "reported", "suspected"}


def lookups_enabled(db: Session) -> bool:
    setting = db.get(AppSetting, LOOKUPS)
    return setting is not None and setting.value == "1"


def _site(db: Session, indicator_id: int) -> Indicator:
    indicator = db.get(Indicator, indicator_id)
    if indicator is None or indicator.type not in blacklist.VISITABLE:
        raise HTTPException(404, "No website record for this indicator")
    return indicator


def _queue(db: Session, indicator: Indicator, user: str) -> int:
    url = blacklist.visit_url(indicator)
    record = Website(indicator_id=indicator.id, url=url, requested_by=user)
    db.add(record)
    db.flush()
    return record.id


@router.post("/indicators/{indicator_id}/visit", status_code=202)
def visit(
    indicator_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    indicator = _site(db, indicator_id)
    pending = db.scalar(
        select(Website.id).where(Website.indicator_id == indicator_id, Website.state != "done")
    )
    if pending:
        raise HTTPException(409, "A visit is already queued")
    website_id = _queue(db, indicator, user.username)
    audit(db, user.username, "website_visit", indicator.value[:1000])
    db.commit()
    visit_worker.enqueue([website_id])
    return {"id": website_id}


@router.post("/visits/unvisited", status_code=202)
def visit_unvisited(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    lists = correlate.Lists(db)
    visited = set(db.scalars(select(Website.indicator_id)))
    queued = [
        _queue(db, indicator, user.username)
        for indicator in db.scalars(select(Indicator).where(Indicator.type.in_(("domain", "url"))))
        if indicator.id not in visited
        and "whitelist" not in lists.names_for(indicator.type, indicator.value)
    ]
    audit(db, user.username, "website_visit", f"Batch of {len(queued)} websites")
    db.commit()
    visit_worker.enqueue(queued)
    return {"queued": len(queued)}


@router.get("/indicators/{indicator_id}/record")
def record(
    indicator_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    indicator = _site(db, indicator_id)
    visits = db.scalars(
        select(Website)
        .where(Website.indicator_id == indicator_id)
        .order_by(Website.id.desc())
        .limit(10)
    ).all()
    files: dict[int, list[dict]] = {}
    for item in db.scalars(
        select(Evidence).where(Evidence.website_id.in_([v.id for v in visits]))
    ):
        files.setdefault(item.website_id, []).append(
            {"id": item.id, "kind": item.kind, "sha256": item.sha256,
             "suffix": item.file_path.rsplit(".", 1)[-1],
             "captured_at": item.captured_at}
        )
    latest = db.scalar(
        select(DomainIntel)
        .where(DomainIntel.indicator_id == indicator_id)
        .order_by(DomainIntel.id.desc())
    )
    return {
        "lookups_enabled": lookups_enabled(db),
        "watched": monitor.is_watched(db, indicator),
        "visits": [
            {
                "id": v.id, "state": v.state, "url": v.url, "final_url": v.final_url,
                "redirects": v.redirects or [], "http_status": v.http_status,
                "failure_reason": v.failure_reason or "", "title": v.title or "",
                "text": (v.page_text or "")[:3000], "findings": v.findings or {},
                "blocked": v.blocked or [], "accessed_at": v.accessed_at,
                "evidence": files.get(v.id, []), "keeps_review": bool(v.keeps_review),
            }
            for v in visits
        ],
        "intel": None
        if latest is None
        else {
            "registration": latest.registration, "dns": latest.dns, "hosting": latest.hosting,
            "ssl": latest.ssl, "source": latest.source, "looked_up_at": latest.looked_up_at,
        },
        "blacklist": blacklist.check(db, indicator),
        "related": blacklist.related(db, indicator),
    }


@router.post("/indicators/{indicator_id}/lookup", status_code=201)
def lookup(
    indicator_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    indicator = _site(db, indicator_id)
    if not lookups_enabled(db):
        raise HTTPException(409, "Internet lookups are turned off. An administrator can allow them.")
    host = blacklist.host_of(indicator)
    if not host:
        raise HTTPException(409, "A social profile has no domain to look up")
    audit(db, user.username, "domain_lookup", host)
    db.commit()
    data = intel.lookup(host)
    db.add(DomainIntel(indicator_id=indicator_id, **data))
    db.flush()
    # New facts such as domain age change the score.
    for site in scoring.latest_sites(db):
        if site.indicator_id == indicator_id:
            scoring.score(db, site)
    db.commit()
    return data


def _evidence(db: Session, evidence_id: int) -> Evidence:
    item = db.get(Evidence, evidence_id)
    if item is None:
        raise HTTPException(404, "Evidence not found")
    return item


@router.get("/evidence/{evidence_id}/file")
def evidence_file(
    evidence_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> FileResponse:
    item = _evidence(db, evidence_id)
    path = evidence.path_of(item)
    if not path.is_file():
        raise HTTPException(410, "The evidence file is missing")
    # Saved HTML is sent as plain text so a suspect page can never run in this app.
    if item.kind in ("screenshot", "qr"):
        media = "image/png"
    elif item.kind == "officer":
        media = "application/octet-stream"
    else:
        media = "text/plain; charset=utf-8"
    return FileResponse(
        path,
        media_type=media,
        filename=f"evidence-{item.id}-{path.name}",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/evidence/{evidence_id}/verify")
def evidence_verify(
    evidence_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    return evidence.verify(_evidence(db, evidence_id))


class Settings(BaseModel):
    lookups_enabled: bool
    monitor_hours: int | None = Field(default=None, ge=1, le=720)


@router.get("/settings")
def get_settings(_: User = Depends(current_user), db: Session = Depends(get_db)) -> Settings:
    return Settings(lookups_enabled=lookups_enabled(db), monitor_hours=monitor.interval_hours(db))


@router.put("/settings")
def put_settings(
    body: Settings, admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> Settings:
    old = str(lookups_enabled(db))
    db.merge(AppSetting(key=LOOKUPS, value="1" if body.lookups_enabled else "0"))
    audit(db, admin.username, "settings_change", "Internet lookups", old, str(body.lookups_enabled))
    if body.monitor_hours:
        previous = str(monitor.interval_hours(db))
        db.merge(AppSetting(key=monitor.HOURS, value=str(body.monitor_hours)))
        audit(db, admin.username, "settings_change", "Monitoring interval (hours)",
              previous, str(body.monitor_hours))
    db.commit()
    return get_settings(admin, db)


@router.post("/lists/import")
def import_blacklist(
    file: UploadFile = File(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """CSV columns: type, value, source, category, reliability."""
    data = file.file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "File is larger than 5 MB")
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
        if not {"type", "value", "source"} <= set(reader.fieldnames or []):
            raise HTTPException(422, "The CSV needs the columns type, value and source")
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as error:
        raise HTTPException(422, "The file is not a readable UTF-8 CSV") from error
    existing = set(
        db.execute(
            select(ListEntry.type, ListEntry.value).where(ListEntry.list_name == "blacklist")
        ).tuples()
    )
    added = skipped = failed = 0
    for row in rows:
        found = normalise.by_type((row["type"] or "").strip().lower(), row["value"] or "")
        reliability = (row.get("reliability") or "reported").strip().lower()
        if found is None or reliability not in RELIABILITY or not (row["source"] or "").strip():
            failed += 1
        elif found in existing:
            skipped += 1
        else:
            existing.add(found)
            db.add(
                ListEntry(
                    list_name="blacklist", type=found[0], value=found[1],
                    source=row["source"].strip()[:128],
                    category=(row.get("category") or "").strip()[:128], reliability=reliability,
                )
            )
            added += 1
    audit(db, admin.username, "settings_change",
          f"Blacklist import {file.filename}: added={added} skipped={skipped} failed={failed}")
    db.commit()
    return {"added": added, "skipped": skipped, "failed": failed}
