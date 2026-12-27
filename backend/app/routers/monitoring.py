"""Watch list and change alerts (FR-30)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Alert, Indicator, ListEntry, MonitorState, User
from ..security import audit, current_user
from ..services import blacklist, monitor, scheduler, visit_worker

router = APIRouter(prefix="/api", tags=["monitoring"])


def _visitable(db: Session, indicator_id: int) -> Indicator:
    indicator = db.get(Indicator, indicator_id)
    if indicator is None or indicator.type not in blacklist.VISITABLE:
        raise HTTPException(404, "This indicator cannot be monitored")
    return indicator


@router.get("/monitoring")
def overview(_: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    watch = []
    for indicator in monitor.watched(db):
        state = db.get(MonitorState, indicator.id)
        watch.append({
            "indicator_id": indicator.id,
            "value": indicator.value,
            "checked_at": state.checked_at if state else "",
            "availability": state.snapshot.get("Availability", "") if state else "",
        })
    db.commit()
    open_count = db.scalar(select(func.count()).select_from(Alert).where(
        func.coalesce(Alert.acknowledged_by, "") == ""))
    alerts = db.execute(
        select(Alert, Indicator.value).join(Indicator, Indicator.id == Alert.indicator_id)
        .order_by(Alert.id.desc()).limit(200))
    return {
        "interval_hours": monitor.interval_hours(db),
        "open_alerts": open_count,
        "watch": watch,
        "alerts": [
            {"id": a.id, "indicator_id": a.indicator_id, "value": value, "change": a.change,
             "old_value": a.old_value, "new_value": a.new_value, "time": a.time,
             "acknowledged_by": a.acknowledged_by or ""}
            for a, value in alerts
        ],
    }


@router.post("/indicators/{indicator_id}/watch", status_code=201)
def watch(
    indicator_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    indicator = _visitable(db, indicator_id)
    if not monitor.is_watched(db, indicator):
        db.add(ListEntry(list_name="monitoring", type=indicator.type, value=indicator.value,
                         source=f"Added by {user.username}"[:128]))
        audit(db, user.username, "monitoring_added", indicator.value[:1000])
        db.commit()
    return {"watched": True}


@router.delete("/indicators/{indicator_id}/watch")
def unwatch(
    indicator_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    indicator = _visitable(db, indicator_id)
    if entry := monitor.entry_for(db, indicator):
        db.delete(entry)
        if state := db.get(MonitorState, indicator_id):
            db.delete(state)  # watching again later starts from a fresh baseline
        audit(db, user.username, "monitoring_removed", indicator.value[:1000])
        db.commit()
    return {"watched": False}


@router.post("/indicators/{indicator_id}/check", status_code=202)
def check_now(
    indicator_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    indicator = _visitable(db, indicator_id)
    if not monitor.is_watched(db, indicator):
        raise HTTPException(409, "Add it to monitoring first")
    website_id = scheduler.queue_check(db, indicator)
    if website_id is None:
        raise HTTPException(409, "A visit is already queued")
    audit(db, user.username, "monitoring_check", indicator.value[:1000])
    db.commit()
    visit_worker.enqueue([website_id])
    return {"queued": True}


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge(
    alert_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Alert not found")
    if not alert.acknowledged_by:
        alert.acknowledged_by = user.username
        audit(db, user.username, "alert_acknowledged", f"Alert {alert_id}: {alert.change}")
        db.commit()
    return {"acknowledged_by": alert.acknowledged_by}
