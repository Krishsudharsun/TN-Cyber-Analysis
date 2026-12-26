"""One background thread, so AI requests run one at a time on a 16 GB machine."""
import re

from sqlalchemy import select

from ..db import SessionLocal
from ..models import Complaint
from . import ai_client, normalise
from .store import link_indicator
from .worker import Worker


def _appears(value: str, raw: str, text: str) -> bool:
    haystack = normalise.refang(text).lower()
    if normalise.refang(raw).lower() in haystack:
        return True
    digits = re.sub(r"\D", "", value)
    if value.startswith("+"):
        return digits[-10:] in re.sub(r"[\s-]", "", haystack)
    return value.lower() in haystack


def process(complaint_pk: int) -> None:
    with SessionLocal() as db:
        complaint = db.get(Complaint, complaint_pk)
        if complaint is None:
            return
        text = f"{complaint.additional_info}\n{complaint.suspect_details}"
        complaint_id = complaint.complaint_id
    # No database transaction stays open while the model is working.
    model_name = ""
    try:
        response = ai_client.extract(complaint_id, text)
        status = "done"
    except ai_client.AIUnavailable:
        response, status = None, "unavailable"
    except ai_client.AIInvalid:
        response, status = None, "needs_review"
    if response:
        info = response.model
        if info is None:
            try:
                info = next(iter(ai_client.health().models), None)
            except (ai_client.AIUnavailable, ai_client.AIInvalid):
                info = None
        model_name = f"{info.name} {info.version}" if info else "unknown"

    with SessionLocal() as db:
        complaint = db.get(Complaint, complaint_pk)
        if complaint is None:
            return
        for item in response.indicators if response else []:
            if found := normalise.by_type(item.type, item.value):
                link_indicator(
                    db,
                    complaint.id,
                    found[0],
                    found[1],
                    "ai",
                    item.value,
                    item.context,
                    _appears(found[1], item.value, text),
                )
        complaint.ai_status = status
        complaint.ai_model = model_name
        db.commit()


_worker = Worker("ai-worker", process)
enqueue = _worker.enqueue
wait_idle = _worker.wait_idle


def enqueue_status(*statuses: str) -> int:
    with SessionLocal() as db:
        pks = list(db.scalars(select(Complaint.id).where(Complaint.ai_status.in_(statuses))))
    enqueue(pks)
    return len(pks)
