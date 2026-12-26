"""Risk results, officer review and scoring configuration (FR-23 to FR-28)."""
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Indicator, Payment, Review, User, Website
from ..security import audit, current_user, require_admin
from ..services import assess, evidence, rules, scoring

router = APIRouter(prefix="/api", tags=["review"])
STATUS = {
    "accept": "Verified",
    "modify": "Verified",
    "reject": "Rejected",
    "further": "Requires Further Examination",
    "benign": "Benign/False Positive",
}
UPLOAD_TYPES = {"png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "pdf": b"%PDF", "txt": b""}


def _site(db: Session, website_id: int) -> Website:
    site = db.get(Website, website_id)
    if site is None:
        raise HTTPException(404, "Visit not found")
    if site.state != "done":
        raise HTTPException(409, "The visit has not finished")
    return site


def _assessment(db: Session, site: Website) -> dict:
    risk = scoring.latest(db, site.id)
    reviews = db.scalars(
        select(Review).where(Review.website_id == site.id).order_by(Review.id.desc())
    ).all()
    return {
        "verification": reviews[0].verification_status if reviews else "Pending",
        "risk": None if risk is None else {
            "percentage": risk.percentage,
            "level": risk.level,
            "rule_version": risk.rule_version,
            "calculated_at": risk.calculated_at,
            "flags": risk.website_flags + risk.payment_flags,
            **(risk.summary or {}),
        },
        "payments": [
            {"id": p.id, "mode": p.mode, "identifier": p.identifier, "gateway": p.gateway,
             "gateway_domain": p.gateway_domain, "detail": p.detail, "source": p.source}
            for p in db.scalars(select(Payment).where(Payment.website_id == site.id))
        ],
        "ai": {
            "status": site.ai_status or "",
            "website_type": site.website_type,
            "fraud_type": site.fraud_type,
            "confidence": site.ai_confidence,
            "reasons": site.ai_reasons or [],
            "red_flags": site.ai_flags or [],
            "model": site.ai_model,
        },
        "reviews": [
            {"id": r.id, "decision": r.decision, "status": r.verification_status,
             "officer": r.officer, "time": r.time, "remarks": r.remarks,
             "action": r.recommended_action, "website_type": r.officer_values.get("website_type"),
             "fraud_type": r.officer_values.get("fraud_type")}
            for r in reviews
        ],
    }


@router.get("/websites/{website_id}/assessment")
def assessment(
    website_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    return _assessment(db, _site(db, website_id))


@router.post("/websites/{website_id}/assess")
def run_assessment(
    website_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    """Run payment detection, AI and scoring again, for example after the AI was off."""
    _site(db, website_id)
    audit(db, user.username, "assessment_rerun", f"Visit {website_id}")
    db.commit()
    assess.assess(website_id)
    db.expire_all()
    return _assessment(db, _site(db, website_id))


class NewReview(BaseModel):
    decision: Literal["accept", "reject", "modify", "further", "benign"]
    website_type: str = Field(default="", max_length=128)
    fraud_type: str = Field(default="", max_length=128)
    remarks: str = Field(default="", max_length=4000)
    recommended_action: Literal["Monitor", "Verify", "Block", "Notice", "Other"] = "Verify"
    flags: dict[str, bool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check(self) -> "NewReview":
        if self.decision == "modify" and not (self.website_type and self.fraud_type):
            raise ValueError("Choose a website type and a fraud type")
        no_action = self.decision in ("reject", "benign", "further")
        if no_action and self.recommended_action in ("Block", "Notice"):
            raise ValueError("Block or Notice needs a verified finding")
        return self


@router.post("/websites/{website_id}/reviews", status_code=201)
def add_review(
    website_id: int,
    body: NewReview,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    site = _site(db, website_id)
    if body.decision == "accept" and not site.website_type:
        raise HTTPException(422, "There is no AI result to accept. Use Modify.")
    config = rules.load(db)
    codes = {r["code"] for r in config["rules"]}
    if unknown := set(body.flags) - codes:
        raise HTTPException(422, f"Unknown flag: {', '.join(sorted(unknown))}")
    ai = {"website_type": site.website_type, "fraud_type": site.fraud_type,
          "confidence": site.ai_confidence, "reasons": site.ai_reasons or [],
          "red_flags": site.ai_flags or [], "model": site.ai_model}
    previous = scoring.latest_review(db, website_id)
    accept = body.decision == "accept"
    values = {
        "website_type": site.website_type if accept else body.website_type,
        "fraud_type": site.fraud_type if accept else body.fraud_type,
        # The form sends the full set of officer answers each time.
        "flags": body.flags,
    }
    db.add(Review(
        website_id=website_id, decision=body.decision,
        verification_status=STATUS[body.decision], ai_original=ai, officer_values=values,
        remarks=body.remarks, recommended_action=body.recommended_action, officer=user.username,
    ))
    db.flush()
    scoring.score(db, site)
    indicator = db.get_one(Indicator, site.indicator_id)
    audit(db, user.username, "review", indicator.value[:1000],
          old=previous.verification_status if previous else "Pending", new=STATUS[body.decision])
    db.commit()
    return _assessment(db, site)


@router.post("/websites/{website_id}/evidence", status_code=201)
def add_evidence(
    website_id: int,
    file: UploadFile = File(),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _site(db, website_id)
    name = file.filename or ""
    suffix = name.rsplit(".", 1)[-1].lower().replace("jpeg", "jpg")
    data = file.file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "File is larger than 5 MB")
    if suffix not in UPLOAD_TYPES or not data or not data.startswith(UPLOAD_TYPES[suffix]):
        raise HTTPException(422, "Upload a PNG, JPG, PDF or TXT file")
    record = evidence.save(
        db, website_id, "officer", data, f"Added by {user.username}: {name[:200]}", suffix
    )
    audit(db, user.username, "evidence_added", f"Visit {website_id} sha256={record.sha256}")
    db.commit()
    return {"id": record.id, "sha256": record.sha256}


@router.get("/reviews/queue")
def queue(_: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = []
    for site in scoring.latest_sites(db):
        risk = scoring.latest(db, site.id)
        review = scoring.latest_review(db, site.id)
        indicator = db.get_one(Indicator, site.indicator_id)
        rows.append({
            "indicator_id": indicator.id,
            "value": indicator.value,
            "percentage": risk.percentage if risk else None,
            "level": risk.level if risk else "Not scored",
            "verification": review.verification_status if review else "Pending",
            "failure_reason": site.failure_reason,
        })
    return sorted(rows, key=lambda r: (r["verification"] != "Pending", -(r["percentage"] or -1)))


class Rule(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9_]{2,40}$")
    title: str = Field(min_length=3, max_length=128)
    weight: int = Field(ge=0, le=100)
    kind: Literal["website", "payment"]
    origin: str = "Custom"
    enabled: bool = True


class Levels(BaseModel):
    medium: int = Field(gt=0, le=100)
    high: int = Field(gt=0, le=100)
    critical: int = Field(gt=0, le=100)

    @model_validator(mode="after")
    def rising(self) -> "Levels":
        if not self.medium < self.high < self.critical:
            raise ValueError("Levels must rise: Medium, then High, then Critical")
        return self


class Config(BaseModel):
    rules: list[Rule] = Field(min_length=1, max_length=100)
    levels: Levels
    website_types: list[str] = Field(min_length=1, max_length=100)
    fraud_types: list[str] = Field(min_length=1, max_length=100)
    authorised_gateways: list[str] = Field(max_length=200)

    @model_validator(mode="after")
    def unique(self) -> "Config":
        if len({r.code for r in self.rules}) != len(self.rules):
            raise ValueError("Each flag code must be unique")
        return self


@router.get("/rules")
def get_rules(_: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return rules.load(db)


@router.put("/rules")
def put_rules(
    body: Config, admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    old = rules.load(db)
    config = rules.save(db, body.model_dump())
    # Every website gets a new result under the new version; older results are kept.
    sites = scoring.latest_sites(db)
    for site in sites:
        scoring.score(db, site)
    audit(db, admin.username, "settings_change", f"Scoring rules; {len(sites)} websites rescored",
          old=f"version {old['version']}", new=f"version {config['version']}")
    db.commit()
    return config
