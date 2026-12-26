"""Dashboard, complaints, indicators, lists, audit log and AI status."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import config, contract
from ..db import get_db
from ..models import AuditLog, Complaint, Indicator, IndicatorLink, ListEntry, User
from ..security import audit, current_user, require_admin
from ..services import ai_client, ai_worker, correlate, normalise

router = APIRouter(prefix="/api", tags=["records"])
PAGE = 50


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _indicator_rows(db: Session) -> list[dict]:
    lists = correlate.Lists(db)
    query = (
        select(Indicator, func.count(IndicatorLink.id))
        .join(IndicatorLink)
        .group_by(Indicator.id)
        .order_by(func.count(IndicatorLink.id).desc(), Indicator.id.desc())
    )
    return [
        {
            "id": i.id,
            "type": i.type,
            "value": i.value,
            "complaints": count,
            "status": lists.status(i.type, i.value, count),
        }
        for i, count in db.execute(query)
    ]


@router.get("/dashboard")
def dashboard(_: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    rows = _indicator_rows(db)
    by_status = dict.fromkeys(correlate.STATUSES, 0)
    by_type: dict[str, int] = {}
    for row in rows:
        by_status[row["status"]] += 1
        by_type[row["type"]] = by_type.get(row["type"], 0) + 1
    ai = dict(
        db.execute(select(Complaint.ai_status, func.count()).group_by(Complaint.ai_status)).all()
    )
    return {
        "complaints": db.scalar(select(func.count()).select_from(Complaint)),
        "indicators": len(rows),
        "by_status": by_status,
        "by_type": by_type,
        "repeated": [r for r in rows if r["complaints"] > 1][:10],
        "ai": ai,
    }


@router.get("/indicators")
def indicators(
    q: str = "",
    type: str = "",
    status: str = "",
    page: int = Query(1, ge=1),
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = [
        r
        for r in _indicator_rows(db)
        if (not q or q.lower() in r["value"].lower())
        and (not type or r["type"] == type)
        and (not status or r["status"] == status)
    ]
    return {"total": len(rows), "page_size": PAGE, "items": rows[(page - 1) * PAGE : page * PAGE]}


@router.get("/indicators/{indicator_id}")
def indicator_detail(
    indicator_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    indicator = db.get(Indicator, indicator_id)
    if indicator is None:
        raise HTTPException(404, "Indicator not found")
    links = db.scalars(
        select(IndicatorLink)
        .where(IndicatorLink.indicator_id == indicator_id)
        .options(selectinload(IndicatorLink.complaint))
        .order_by(IndicatorLink.complaint_pk)
    ).all()
    similar: list[dict] = []
    if indicator.type == "domain":
        domains = db.scalars(select(Indicator.value).where(Indicator.type == "domain"))
        listed = db.scalars(select(ListEntry.value).where(ListEntry.type == "domain"))
        similar = correlate.lookalikes(indicator.value, sorted(set(domains) | set(listed)))
    lists = correlate.Lists(db)
    return {
        "id": indicator.id,
        "type": indicator.type,
        "value": indicator.value,
        "status": lists.status(indicator.type, indicator.value, len(links)),
        "lookalikes": similar,
        "complaints": [
            {
                "id": link.complaint.id,
                "complaint_id": link.complaint.complaint_id,
                "date": link.complaint.date,
                "method": link.method,
                "context": link.context,
                "found_in_text": link.found_in_text,
            }
            for link in links
        ],
    }


@router.get("/complaints")
def complaints(
    q: str = "",
    page: int = Query(1, ge=1),
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Complaint)
    if q:
        term = _like(q)
        query = query.where(
            or_(
                Complaint.complaint_id.ilike(term, escape="\\"),
                Complaint.additional_info.ilike(term, escape="\\"),
                Complaint.suspect_details.ilike(term, escape="\\"),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.scalars(
        query.options(selectinload(Complaint.links))
        .order_by(Complaint.id.desc())
        .offset((page - 1) * PAGE)
        .limit(PAGE)
    )
    return {
        "total": total,
        "page_size": PAGE,
        "items": [
            {
                "id": c.id,
                "complaint_id": c.complaint_id,
                "date": c.date,
                "additional_info": c.additional_info,
                "indicators": len(c.links),
                "ai_status": c.ai_status,
            }
            for c in items
        ],
    }


@router.get("/complaints/{pk}")
def complaint_detail(
    pk: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    complaint = db.get(Complaint, pk)
    if complaint is None:
        raise HTTPException(404, "Complaint not found")
    lists = correlate.Lists(db)
    found = []
    for link in complaint.links:
        count = db.scalar(
            select(func.count())
            .select_from(IndicatorLink)
            .where(IndicatorLink.indicator_id == link.indicator_id)
        )
        found.append(
            {
                "id": link.indicator.id,
                "type": link.indicator.type,
                "value": link.indicator.value,
                "method": link.method,
                "found_in_text": link.found_in_text,
                "complaints": count,
                "status": lists.status(link.indicator.type, link.indicator.value, count or 0),
            }
        )
    return {
        "complaint_id": complaint.complaint_id,
        "date": complaint.date,
        "additional_info": complaint.additional_info,
        "suspect_details": complaint.suspect_details,
        "ai_status": complaint.ai_status,
        "ai_model": complaint.ai_model,
        "indicators": found,
    }


@router.get("/complaints/{pk}/similar")
def similar_complaints(
    pk: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> list[dict]:
    """Ask the AI which recent complaints read like this one."""
    complaint = db.get(Complaint, pk)
    if complaint is None:
        raise HTTPException(404, "Complaint not found")
    others = db.scalars(
        select(Complaint).where(Complaint.id != pk).order_by(Complaint.id.desc()).limit(200)
    ).all()
    if not others or not config.AI_ENABLED:
        return []
    by_id = {str(c.id): c for c in others}
    candidates = [contract.Candidate(id=key, text=c.additional_info[:2000])
                  for key, c in by_id.items()]
    try:
        response = ai_client.similar(complaint.additional_info[:4000], candidates)
    except (ai_client.AIUnavailable, ai_client.AIInvalid) as error:
        raise HTTPException(503, "The AI service could not compare the complaints") from error
    best = sorted(response.matches, key=lambda m: m.similarity, reverse=True)
    return [
        {"id": by_id[m.id].id, "complaint_id": by_id[m.id].complaint_id,
         "similarity": m.similarity, "additional_info": by_id[m.id].additional_info[:200]}
        for m in best if m.id in by_id and m.similarity >= 0.2
    ][:5]


class NewEntry(BaseModel):
    list_name: Literal["blacklist", "whitelist", "monitoring", "actioned"]
    type: contract.IndicatorType
    value: str = Field(min_length=1, max_length=2048)
    source: str = Field(default="Manual", max_length=128)
    category: str = Field(default="", max_length=128)
    reliability: str = Field(default="", max_length=32)


def _entry(e: ListEntry) -> dict:
    return {
        "id": e.id,
        "list_name": e.list_name,
        "type": e.type,
        "value": e.value,
        "source": e.source,
        "category": e.category,
        "added_at": e.added_at,
    }


@router.get("/lists")
def list_entries(_: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    return [_entry(e) for e in db.scalars(select(ListEntry).order_by(ListEntry.id.desc()))]


@router.post("/lists", status_code=201)
def add_entry(
    body: NewEntry, admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    found = normalise.by_type(body.type, body.value)
    if found is None:
        raise HTTPException(422, f"That is not a valid {body.type}")
    kind, value = found
    exists = db.scalar(
        select(ListEntry).where(
            ListEntry.list_name == body.list_name, ListEntry.type == kind, ListEntry.value == value
        )
    )
    if exists:
        raise HTTPException(409, "Already on that list")
    entry = ListEntry(**body.model_dump(exclude={"type", "value"}), type=kind, value=value)
    db.add(entry)
    audit(db, admin.username, "settings_change", f"Added to {body.list_name}", new=value)
    db.commit()
    return _entry(entry)


@router.delete("/lists/{entry_id}", status_code=204)
def remove_entry(
    entry_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> None:
    entry = db.get(ListEntry, entry_id)
    if entry is None:
        raise HTTPException(404, "Entry not found")
    audit(db, admin.username, "settings_change", f"Removed from {entry.list_name}", old=entry.value)
    db.delete(entry)
    db.commit()


@router.get("/audit")
def audit_log(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict]:
    return [
        {
            "id": a.id,
            "user": a.user,
            "action": a.action,
            "detail": a.detail,
            "old_value": a.old_value,
            "new_value": a.new_value,
            "time": a.time,
        }
        for a in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(200))
    ]


@router.get("/ai/status")
def ai_status(_: User = Depends(current_user)) -> dict:
    if not config.AI_ENABLED:
        return {"online": False, "enabled": False, "models": []}
    try:
        health = ai_client.health()
    except (ai_client.AIUnavailable, ai_client.AIInvalid):
        return {"online": False, "enabled": True, "models": []}
    return {"online": True, "enabled": True, "models": [m.model_dump() for m in health.models]}


@router.post("/ai/rerun")
def ai_rerun(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if not config.AI_ENABLED:
        raise HTTPException(409, "AI is turned off")
    queued = ai_worker.enqueue_status("pending", "unavailable", "needs_review", "disabled")
    audit(db, user.username, "ai_rerun", f"{queued} complaints queued")
    db.commit()
    return {"queued": queued}
