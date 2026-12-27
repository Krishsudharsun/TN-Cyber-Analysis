"""Queues a recheck for watched sites when their interval has passed."""
import logging
import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Indicator, MonitorState, Website
from . import blacklist, monitor, visit_worker

log = logging.getLogger("scheduler")
TICK_SECONDS = 60


def queue_check(db: Session, indicator: Indicator) -> int | None:
    """Add a visit unless one is already waiting. The caller commits, then enqueues."""
    waiting = db.scalar(select(Website.id).where(
        Website.indicator_id == indicator.id, Website.state != "done"))
    if waiting:
        return None
    site = Website(indicator_id=indicator.id, url=blacklist.visit_url(indicator),
                   requested_by="monitor")
    db.add(site)
    db.flush()
    return site.id


def run_due(at: datetime | None = None) -> int:
    at = at or datetime.now(UTC)
    with SessionLocal() as db:
        limit = at - timedelta(hours=monitor.interval_hours(db))
        queued = []
        for indicator in monitor.watched(db):
            state = db.get(MonitorState, indicator.id)
            checked = state.checked_at if state else ""
            if checked and datetime.fromisoformat(checked) > limit:
                continue
            if website_id := queue_check(db, indicator):
                queued.append(website_id)
        db.commit()
    visit_worker.enqueue(queued)
    return len(queued)


def start() -> threading.Event:
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(TICK_SECONDS):
            try:
                run_due()
            except Exception:  # try again at the next tick
                log.exception("Scheduled check failed")

    threading.Thread(target=loop, daemon=True, name="scheduler").start()
    return stop
