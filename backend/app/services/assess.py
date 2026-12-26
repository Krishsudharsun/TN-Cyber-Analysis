"""After a visit: find payments, ask the AI to classify, then score."""
from sqlalchemy import delete, select

from ..config import AI_ENABLED
from ..db import SessionLocal
from ..models import (
    Complaint,
    DomainIntel,
    Evidence,
    Indicator,
    IndicatorLink,
    Payment,
    Website,
)
from . import ai_client, blacklist, evidence, payments, scoring


def _classify(website_id: int) -> None:
    with SessionLocal() as db:
        site = db.get_one(Website, website_id)
        if site.failure_reason or not AI_ENABLED:
            site.ai_status = "disabled" if not AI_ENABLED else "skipped"
            db.commit()
            return
        complaints = db.scalars(
            select(Complaint).join(IndicatorLink)
            .where(IndicatorLink.indicator_id == site.indicator_id).limit(5))
        intel = db.scalar(select(DomainIntel).where(DomainIntel.indicator_id == site.indicator_id)
                          .order_by(DomainIntel.id.desc()))
        paid = db.scalars(select(Payment).where(Payment.website_id == website_id)).all()
        request = {
            "complaint_text": "\n".join(c.additional_info for c in complaints)[:4000],
            "url": site.final_url,
            "page_text": site.page_text[:20_000],
            "domain_facts": intel.registration if intel else {},
            "payment_facts": {"modes": sorted({p.mode for p in paid}),
                              "identifiers": [p.identifier for p in paid if p.identifier]},
        }
    # No database transaction stays open while the model is working.
    response = None
    try:
        response = ai_client.classify(**request)
        status = "done"
    except ai_client.AIUnavailable:
        status = "unavailable"
    except ai_client.AIInvalid:
        status = "needs_review"
    with SessionLocal() as db:
        site = db.get_one(Website, website_id)
        site.ai_status = status
        if response:
            site.website_type = response.website_type[:128]
            site.fraud_type = response.fraud_type[:128]
            site.ai_confidence = response.confidence
            site.ai_reasons = response.reasons[:20]
            site.ai_flags = [f.model_dump() for f in response.red_flags[:30]]
            info = response.model
            if info is None:
                try:
                    info = next(iter(ai_client.health().models), None)
                except (ai_client.AIUnavailable, ai_client.AIInvalid):
                    info = None
            site.ai_model = f"{info.name} {info.version}" if info else "unknown"
        db.commit()


def _read_screenshot(website_id: int) -> None:
    """Send the screenshot for OCR, so text drawn inside images is also checked."""
    if not AI_ENABLED:
        return
    with SessionLocal() as db:
        shot = db.scalar(select(Evidence).where(
            Evidence.website_id == website_id, Evidence.kind == "screenshot"))
        if shot is None or not evidence.verify(shot)["match"]:
            return
        image = evidence.path_of(shot).read_bytes()
    try:
        text = ai_client.ocr(image).text
    except (ai_client.AIUnavailable, ai_client.AIInvalid):
        return  # the page text is still used; "Run analysis again" retries
    with SessionLocal() as db:
        db.get_one(Website, website_id).ocr_text = text[:100_000]
        db.commit()


def assess(website_id: int) -> None:
    _read_screenshot(website_id)
    with SessionLocal() as db:
        site = db.get_one(Website, website_id)
        shot = db.scalar(select(Evidence).where(
            Evidence.website_id == website_id, Evidence.kind == "screenshot"))
        codes: list[tuple[str, bytes]] = []
        if shot and evidence.verify(shot)["match"]:
            codes = payments.read_qr_codes(evidence.path_of(shot).read_bytes())
        found = []
        if not site.failure_reason:
            found = payments.detect(
                f"{site.page_text}\n{site.ocr_text or ''}",
                (site.page_meta or {}).get("links", []), [c for c, _ in codes])
            indicator = db.get_one(Indicator, site.indicator_id)
            if indicator.type in blacklist.SOCIAL_TYPES:
                found = []  # payment code on the platform's own page is not the suspect's
        db.execute(delete(Payment).where(Payment.website_id == website_id))
        have_qr = db.scalar(select(Evidence.id).where(
            Evidence.website_id == website_id, Evidence.kind == "qr"))
        if not have_qr:
            for _, image in codes:
                evidence.save(db, website_id, "qr", image, site.final_url)
        for item in found:
            db.add(Payment(website_id=website_id, **item))
        db.commit()

    _classify(website_id)

    with SessionLocal() as db:
        scoring.score(db, db.get_one(Website, website_id))
        db.commit()
