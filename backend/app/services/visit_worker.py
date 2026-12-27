"""Runs queued website visits one at a time."""
from sqlalchemy import select

from ..db import SessionLocal
from ..models import Website, now
from ..security import audit
from . import assess, browser, evidence, findings, monitor
from .worker import Worker


def process(website_id: int) -> None:
    with SessionLocal() as db:
        record = db.get(Website, website_id)
        if record is None or record.state == "done":
            return
        record.state = "running"
        url, user = record.url, record.requested_by
        db.commit()
    try:
        result = browser.visit(url)
    except Exception as error:  # the attempt must still be recorded (FR-12)
        result = browser.Visit(final_url=url, failure_reason="Browser error")
        result.meta = {"error": str(error)[:500]}

    with SessionLocal() as db:
        record = db.get(Website, website_id)
        if record is None:
            return
        record.state = "done"
        record.accessed_at = now()
        record.final_url = result.final_url
        record.redirects = result.redirects
        record.http_status = result.http_status
        record.failure_reason = result.failure_reason
        record.title = result.title
        record.page_text = result.text
        record.page_meta = result.meta
        record.blocked = result.blocked
        record.findings = findings.analyse(result.forms, result.text)
        if result.screenshot:
            evidence.save(db, website_id, "screenshot", result.screenshot, result.final_url)
            evidence.save(db, website_id, "html", result.html.encode(), result.final_url)
            evidence.save(db, website_id, "text", result.text.encode(), result.final_url)
        if result.blocked:
            hosts = ", ".join(sorted({b["host"] for b in result.blocked}))
            audit(db, user, "blocked_request", f"{url} tried to reach {hosts}"[:1000])
        db.commit()

    try:
        assess.assess(website_id)
    finally:
        monitor.after_visit(website_id)


_worker = Worker("visit-worker", process)
enqueue = _worker.enqueue
wait_idle = _worker.wait_idle


def resume() -> None:
    with SessionLocal() as db:
        enqueue(list(db.scalars(select(Website.id).where(Website.state != "done"))))
