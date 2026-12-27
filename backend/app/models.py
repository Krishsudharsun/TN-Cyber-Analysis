"""Database design for SRS section 7.

Phase 1-2 tables are in use. Phase 3-6 tables are declared now so the schema is agreed early.
"""
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16))  # analyst | admin
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(Text, default="")
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    time: Mapped[str] = mapped_column(String(32), default=now)


class ColumnMapping(Base):
    __tablename__ = "column_mappings"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    mapping: Mapped[dict] = mapped_column(JSON)


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    user: Mapped[str] = mapped_column(String(64))
    loaded: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    time: Mapped[str] = mapped_column(String(32), default=now)


class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    date: Mapped[str] = mapped_column(String(32), default="")
    additional_info: Mapped[str] = mapped_column(Text, default="")
    suspect_details: Mapped[str] = mapped_column(Text, default="")
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id"))
    # pending | done | unavailable | needs_review | disabled
    ai_status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    ai_model: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[str] = mapped_column(String(32), default=now)
    links: Mapped[list["IndicatorLink"]] = relationship(back_populates="complaint")


class Indicator(Base):
    __tablename__ = "indicators"
    __table_args__ = (UniqueConstraint("type", "value"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(24), index=True)
    value: Mapped[str] = mapped_column(String(2048), index=True)
    created_at: Mapped[str] = mapped_column(String(32), default=now)
    links: Mapped[list["IndicatorLink"]] = relationship(back_populates="indicator")


class IndicatorLink(Base):
    """One indicator seen in one complaint."""

    __tablename__ = "indicator_links"
    __table_args__ = (UniqueConstraint("indicator_id", "complaint_pk"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    indicator_id: Mapped[int] = mapped_column(ForeignKey("indicators.id"), index=True)
    complaint_pk: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    method: Mapped[str] = mapped_column(String(8))  # regex | ai | both
    raw: Mapped[str] = mapped_column(Text, default="")
    context: Mapped[str] = mapped_column(Text, default="")
    found_in_text: Mapped[bool] = mapped_column(Boolean, default=True)
    indicator: Mapped[Indicator] = relationship(back_populates="links")
    complaint: Mapped[Complaint] = relationship(back_populates="links")


class ListEntry(Base):
    """Blacklist, whitelist, monitoring and actioned lists."""

    __tablename__ = "list_entries"
    __table_args__ = (UniqueConstraint("list_name", "type", "value"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    list_name: Mapped[str] = mapped_column(String(16))  # blacklist|whitelist|monitoring|actioned
    type: Mapped[str] = mapped_column(String(24))
    value: Mapped[str] = mapped_column(String(2048))
    source: Mapped[str] = mapped_column(String(128), default="Manual")
    category: Mapped[str] = mapped_column(String(128), default="")
    reliability: Mapped[str] = mapped_column(String(32), default="")
    added_at: Mapped[str] = mapped_column(String(32), default=now)


# ---- Phase 3 onwards ----


class Website(Base):
    __tablename__ = "websites"
    id: Mapped[int] = mapped_column(primary_key=True)
    indicator_id: Mapped[int] = mapped_column(ForeignKey("indicators.id"), index=True)
    url: Mapped[str] = mapped_column(Text)
    final_url: Mapped[str] = mapped_column(Text, default="")
    redirects: Mapped[list] = mapped_column(JSON, default=list)
    http_status: Mapped[int | None] = mapped_column(Integer)
    failure_reason: Mapped[str] = mapped_column(String(64), default="")
    website_type: Mapped[str] = mapped_column(String(128), default="")
    fraud_type: Mapped[str] = mapped_column(String(128), default="")
    ai_confidence: Mapped[float | None] = mapped_column(Float)
    ai_reasons: Mapped[list] = mapped_column(JSON, default=list)
    ai_model: Mapped[str] = mapped_column(String(128), default="")
    accessed_at: Mapped[str] = mapped_column(String(32), default=now)
    state: Mapped[str] = mapped_column(String(16), default="queued")  # queued | running | done
    ai_status: Mapped[str] = mapped_column(String(16), default="")
    ai_flags: Mapped[list] = mapped_column(JSON, default=list)
    ocr_text: Mapped[str] = mapped_column(Text, default="")
    # True for a monitoring recheck with nothing new to review: the earlier review still stands.
    keeps_review: Mapped[bool] = mapped_column(Boolean, default=False)
    requested_by: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(Text, default="")
    page_text: Mapped[str] = mapped_column(Text, default="")
    page_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    findings: Mapped[dict] = mapped_column(JSON, default=dict)
    blocked: Mapped[list] = mapped_column(JSON, default=list)


class DomainIntel(Base):
    __tablename__ = "domain_intel"
    id: Mapped[int] = mapped_column(primary_key=True)
    indicator_id: Mapped[int] = mapped_column(ForeignKey("indicators.id"), index=True)
    registration: Mapped[dict] = mapped_column(JSON, default=dict)
    dns: Mapped[dict] = mapped_column(JSON, default=dict)
    hosting: Mapped[dict] = mapped_column(JSON, default=dict)
    ssl: Mapped[dict] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(128))
    looked_up_at: Mapped[str] = mapped_column(String(32), default=now)


class BlacklistHit(Base):
    __tablename__ = "blacklist_hits"
    id: Mapped[int] = mapped_column(primary_key=True)
    indicator_id: Mapped[int] = mapped_column(ForeignKey("indicators.id"), index=True)
    status: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(128))
    category: Mapped[str] = mapped_column(String(128), default="")
    reliability: Mapped[str] = mapped_column(String(32), default="")
    date: Mapped[str] = mapped_column(String(32), default=now)


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    website_id: Mapped[int] = mapped_column(ForeignKey("websites.id"), index=True)
    mode: Mapped[str] = mapped_column(String(32))
    gateway: Mapped[str] = mapped_column(String(128), default="")
    gateway_domain: Mapped[str] = mapped_column(String(255), default="")
    identifier: Mapped[str] = mapped_column(String(255), default="")
    anonymous: Mapped[bool | None] = mapped_column(Boolean)
    suspicious: Mapped[bool | None] = mapped_column(Boolean)
    detail: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(8), default="text")  # text | link | qr


class Evidence(Base):
    """Append only. Files are never overwritten (NFR-05)."""

    __tablename__ = "evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    website_id: Mapped[int] = mapped_column(ForeignKey("websites.id"), index=True)
    file_path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    source_reference: Mapped[str] = mapped_column(Text, default="")
    captured_at: Mapped[str] = mapped_column(String(32), default=now)
    kind: Mapped[str] = mapped_column(String(16), default="screenshot")  # screenshot|html|text


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class RiskResult(Base):
    __tablename__ = "risk_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    website_id: Mapped[int] = mapped_column(ForeignKey("websites.id"), index=True)
    payment_flags: Mapped[list] = mapped_column(JSON, default=list)
    website_flags: Mapped[list] = mapped_column(JSON, default=list)
    percentage: Mapped[float | None] = mapped_column(Float)  # null means Unknown
    level: Mapped[str] = mapped_column(String(16), default="Unknown")
    rule_version: Mapped[int] = mapped_column(Integer)
    calculated_at: Mapped[str] = mapped_column(String(32), default=now)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    website_id: Mapped[int] = mapped_column(ForeignKey("websites.id"), index=True)
    decision: Mapped[str] = mapped_column(String(32))
    verification_status: Mapped[str] = mapped_column(String(32), default="Pending")
    ai_original: Mapped[dict] = mapped_column(JSON, default=dict)
    officer_values: Mapped[dict] = mapped_column(JSON, default=dict)
    remarks: Mapped[str] = mapped_column(Text, default="")
    recommended_action: Mapped[str] = mapped_column(String(16), default="Verify")
    officer: Mapped[str] = mapped_column(String(64))
    time: Mapped[str] = mapped_column(String(32), default=now)


class Notice(Base):
    __tablename__ = "notices"
    id: Mapped[int] = mapped_column(primary_key=True)
    website_id: Mapped[int] = mapped_column(ForeignKey("websites.id"), index=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id"))
    subject: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(32), default=now)
    updated_at: Mapped[str] = mapped_column(String(32), default=now)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    indicator_id: Mapped[int] = mapped_column(ForeignKey("indicators.id"), index=True)
    change: Mapped[str] = mapped_column(String(64))
    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
    time: Mapped[str] = mapped_column(String(32), default=now)
    acknowledged_by: Mapped[str] = mapped_column(String(64), default="")


class MonitorState(Base):
    """What was last known about a watched site."""

    __tablename__ = "monitor_state"
    indicator_id: Mapped[int] = mapped_column(ForeignKey("indicators.id"), primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    checked_at: Mapped[str] = mapped_column(String(32), default="")
