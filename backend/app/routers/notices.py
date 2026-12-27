"""Draft notices (FR-28, FR-29) and CSV/XLSX export (FR-31, NFR-06)."""
import csv
import io
import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import (
    AppSetting,
    Complaint,
    DomainIntel,
    Evidence,
    Indicator,
    IndicatorLink,
    Notice,
    Payment,
    Review,
    User,
    Website,
    now,
)
from ..security import audit, current_user, require_admin
from ..services import blacklist, documents, scoring

router = APIRouter(prefix="/api", tags=["notices"])
TEMPLATE_KEY = "notice_template"

# Deliberately not legal wording. The Cyber Crime Wing's approved text replaces it in Settings.
DEFAULT_TEMPLATE = {
    "subject": "Draft notice under Section 79(3)(b): {website}",
    "body": """[PLACEHOLDER WORDING - NOT APPROVED. Replace with the Cyber Crime Wing template.]

Date: {date}
To: [Recipient]

Reported location: {website}
Category: {website_type}
Fraud type: {fraud_type}
NCRP complaint IDs: {complaint_ids}

[Approved legal wording goes here.]

Evidence (file type and SHA-256):
{evidence}

Prepared by: {officer}""",
}


def _template(db: Session) -> dict:
    stored = db.get(AppSetting, TEMPLATE_KEY)
    return json.loads(stored.value) if stored else DEFAULT_TEMPLATE


class Template(BaseModel):
    subject: str = Field(min_length=3, max_length=300)
    body: str = Field(min_length=10, max_length=20_000)


@router.get("/notice-template")
def get_template(_: User = Depends(current_user), db: Session = Depends(get_db)) -> Template:
    return Template(**_template(db))


@router.put("/notice-template")
def put_template(
    body: Template, admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> Template:
    db.merge(AppSetting(key=TEMPLATE_KEY, value=body.model_dump_json()))
    audit(db, admin.username, "settings_change", "Notice template", new=body.subject)
    db.commit()
    return body


def _verified_review(db: Session, site: Website) -> Review:
    """FR-28: only the current visit, and only while an officer has verified it."""
    newer = db.scalar(select(Website.id).where(
        Website.indicator_id == site.indicator_id, Website.id > site.id,
        Website.keeps_review.isnot(True)))
    if newer:
        raise HTTPException(409, "The website was visited again. Review the new visit first.")
    review = scoring.latest_review(db, site.id)
    if review is None or review.verification_status != "Verified":
        raise HTTPException(409, "An officer must verify this website before a notice")
    return review


def _public(db: Session, notice: Notice) -> dict:
    site = db.get_one(Website, notice.website_id)
    indicator = db.get_one(Indicator, site.indicator_id)
    try:
        _verified_review(db, site)
        blocked = ""
    except HTTPException as error:
        blocked = str(error.detail)
    return {
        "id": notice.id, "website_id": site.id, "indicator_id": indicator.id,
        "website": indicator.value, "subject": notice.subject, "body": notice.body,
        "created_by": notice.created_by, "updated_at": notice.updated_at, "blocked": blocked,
    }


def _notice(db: Session, notice_id: int) -> Notice:
    notice = db.get(Notice, notice_id)
    if notice is None:
        raise HTTPException(404, "Notice not found")
    return notice


@router.post("/websites/{website_id}/notices", status_code=201)
def create_notice(
    website_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    site = db.get(Website, website_id)
    if site is None:
        raise HTTPException(404, "Visit not found")
    review = _verified_review(db, site)
    indicator = db.get_one(Indicator, site.indicator_id)
    complaints = db.scalars(
        select(Complaint.complaint_id).join(IndicatorLink)
        .where(IndicatorLink.indicator_id == indicator.id).order_by(Complaint.id)).all()
    files = db.scalars(
        select(Evidence).where(Evidence.website_id == website_id).order_by(Evidence.id)).all()
    values = {
        "website": indicator.value if indicator.type == "url" else site.url,
        "website_type": review.officer_values.get("website_type") or "Not stated",
        "fraud_type": review.officer_values.get("fraud_type") or "Not stated",
        "complaint_ids": ", ".join(complaints) or "None",
        "evidence": "\n".join(f"- {e.kind}: {e.sha256}" for e in files) or "- None",
        "date": datetime.now(UTC).astimezone().date().isoformat(),
        "officer": user.username,
    }
    filled = dict(_template(db))
    for key in filled:
        for name, value in values.items():
            filled[key] = filled[key].replace("{" + name + "}", value)
    notice = Notice(
        website_id=website_id, review_id=review.id, subject=filled["subject"],
        body=filled["body"], created_by=user.username)
    db.add(notice)
    db.flush()
    audit(db, user.username, "notice_created", f"Notice {notice.id}: {indicator.value[:900]}")
    db.commit()
    return _public(db, notice)


@router.get("/notices")
def list_notices(_: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    return [_public(db, n) for n in db.scalars(select(Notice).order_by(Notice.id.desc()))]


@router.get("/notices/{notice_id}")
def get_notice(
    notice_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    return _public(db, _notice(db, notice_id))


@router.put("/notices/{notice_id}")
def edit_notice(
    notice_id: int,
    body: Template,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    notice = _notice(db, notice_id)
    _verified_review(db, db.get_one(Website, notice.website_id))
    old = notice.body
    notice.subject, notice.body, notice.updated_at = body.subject, body.body, now()
    audit(db, user.username, "notice_edited", f"Notice {notice_id}", old, body.body)
    db.commit()
    return _public(db, notice)


@router.get("/notices/{notice_id}/file")
def notice_file(
    notice_id: int,
    format: Literal["docx", "pdf"] = "docx",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    notice = _notice(db, notice_id)
    _verified_review(db, db.get_one(Website, notice.website_id))
    data = getattr(documents, format)(notice.subject, notice.body)
    audit(db, user.username, "export", f"Notice {notice_id} as {format}")
    db.commit()
    media = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }[format]
    return Response(data, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="DRAFT-notice-{notice_id}.{format}"'})


COLUMNS = [
    "Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type",
    "Blacklisted", "Blacklist Status", "Blacklist Source", "Domain Age (days)", "Hosting/IP",
    "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator",
    "Unauthorised Gateway", "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage",
    "Risk Level", "AI Confidence", "Evidence Available", "Human Verification",
    "Reviewer Remarks", "Action Recommended", "Date/Time",
]


def safe_cell(value: object) -> str:
    """Stop spreadsheet programs from running a cell as a formula (NFR-06)."""
    text = ILLEGAL_CHARACTERS_RE.sub("", "" if value is None else str(value))
    if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        text = "'" + text
    return text[:32_000]


def _record(db: Session, indicator: Indicator) -> dict:
    """Everything known about one website or profile, without the complaint ID."""
    site = db.scalar(select(Website).where(
        Website.indicator_id == indicator.id, Website.state == "done",
        Website.keeps_review.isnot(True))
        .order_by(Website.id.desc()))
    listed = blacklist.check(db, indicator)
    intel = db.scalar(select(DomainIntel).where(DomainIntel.indicator_id == indicator.id)
                      .order_by(DomainIntel.id.desc()))
    row: dict = {
        "URL": indicator.value if indicator.type != "domain" else blacklist.visit_url(indicator),
        "Domain": blacklist.host_of(indicator),
        "Blacklisted": {"Confirmed Blacklisted": "Yes", "Not Found": "No"}.get(
            listed["result"], "Unknown"),
        "Blacklist Status": listed["result"],
        "Blacklist Source": ", ".join(sorted({m["source"] for m in listed["matches"]})),
        "Human Verification": "Pending",
        "Evidence Available": "No",
    }
    if intel:
        row["Domain Age (days)"] = intel.registration.get("age_days")
        row["Hosting/IP"] = "; ".join(
            " / ".join(str(v) for v in a.values()) for a in intel.hosting.get("addresses", []))
    if not site:
        return row
    risk = scoring.latest(db, site.id)
    review = scoring.latest_review(db, site.id)
    paid = db.scalars(select(Payment).where(Payment.website_id == site.id)).all()
    values = review.officer_values if review else {}
    row.update({
        "Final URL": site.final_url,
        # AI suggestions are labelled until an officer has verified them.
        "Website Type": values.get("website_type")
        or (f"{site.website_type} (AI)" if site.website_type else ""),
        "Fraud Type": values.get("fraud_type")
        or (f"{site.fraud_type} (AI)" if site.fraud_type else ""),
        "Payment Mode": ", ".join(sorted({p.mode for p in paid})),
        "Payment Gateway": ", ".join(sorted({p.gateway for p in paid if p.gateway})),
        "AI Confidence": site.ai_confidence,
        "Evidence Available": "Yes" if db.scalar(
            select(Evidence.id).where(Evidence.website_id == site.id)) else "No",
        "Date/Time": review.time if review else site.accessed_at,
    })
    if risk:
        summary = risk.summary or {}
        for name, flags in (("Payment Red Flags", risk.payment_flags),
                            ("Website Red Flags", risk.website_flags)):
            row[name] = ", ".join(f["title"] for f in flags if f["state"] == "found")
        row.update({
            "Red-Flag Percentage": "Unknown" if risk.percentage is None else risk.percentage,
            "Risk Level": risk.level,
            "Anonymous Transfer": summary.get("anonymous"),
            "Suspicious Payment Indicator": summary.get("suspicious"),
            "Unauthorised Gateway": summary.get("unauthorised_gateway"),
        })
    if review:
        row.update({
            "Human Verification": review.verification_status,
            "Reviewer Remarks": review.remarks,
            "Action Recommended": review.recommended_action,
        })
    return row


def rows(db: Session) -> list[list[str]]:
    """One row per complaint and website; complaints without a website still appear."""
    cache: dict[int, dict] = {}
    visited = set(db.scalars(select(Website.indicator_id).where(Website.state == "done")))
    table = []
    complaints = db.scalars(select(Complaint).order_by(Complaint.id).options(
        selectinload(Complaint.links).selectinload(IndicatorLink.indicator)))
    for complaint in complaints:
        found = [link.indicator for link in complaint.links
                 if link.indicator.type in blacklist.VISITABLE]
        # A URL and its domain are one website: keep the one that was visited.
        chosen: dict[str, Indicator] = {}
        for item in sorted(found, key=lambda i: (i.id not in visited, i.type != "url", i.id)):
            key = blacklist.host_of(item) or f"{item.type}:{item.value}"
            chosen.setdefault(key, item)
        records = []
        for item in chosen.values():
            if item.id not in cache:
                cache[item.id] = _record(db, item)
            records.append(cache[item.id])
        for record in records or [{}]:
            values = {**record, "Complaint ID": complaint.complaint_id}
            table.append([safe_cell(values.get(column)) for column in COLUMNS])
    return table


@router.get("/export")
def export(
    format: Literal["csv", "xlsx"] = "csv",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    table = rows(db)
    if format == "csv":
        text = io.StringIO()
        writer = csv.writer(text)
        writer.writerow(COLUMNS)
        writer.writerows(table)
        data = text.getvalue().encode("utf-8-sig")  # the marker lets Excel read UTF-8
        media = "text/csv; charset=utf-8"
    else:
        book = Workbook()
        sheet = book.active
        sheet.title = "Records"
        sheet.append(COLUMNS)
        for row in table:
            sheet.append(row)
        sheet.freeze_panes = "B2"
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 22
        buffer = io.BytesIO()
        book.save(buffer)
        data = buffer.getvalue()
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    audit(db, user.username, "export", f"{len(table)} rows as {format}")
    db.commit()
    return Response(data, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="cyber-patrol-records.{format}"'})
