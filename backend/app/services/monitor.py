"""Watched sites: compare each visit with what was known before and raise alerts (FR-30)."""
import hashlib
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import (
    Alert,
    AppSetting,
    DomainIntel,
    Indicator,
    ListEntry,
    MonitorState,
    Payment,
    Website,
    now,
)
from . import blacklist, intel, scoring

HOURS = "monitor_hours"
DEFAULT_HOURS = 24


def interval_hours(db: Session) -> int:
    setting = db.get(AppSetting, HOURS)
    return int(setting.value) if setting else DEFAULT_HOURS


def entry_for(db: Session, indicator: Indicator) -> ListEntry | None:
    return db.scalar(select(ListEntry).where(
        ListEntry.list_name == "monitoring", ListEntry.type == indicator.type,
        ListEntry.value == indicator.value))


def is_watched(db: Session, indicator: Indicator) -> bool:
    return entry_for(db, indicator) is not None


def watched(db: Session) -> list[Indicator]:
    """Indicators on the monitoring list that can be visited."""
    found = []
    for entry in db.scalars(select(ListEntry).where(
            ListEntry.list_name == "monitoring", ListEntry.type.in_(blacklist.VISITABLE))):
        indicator = db.scalar(select(Indicator).where(
            Indicator.type == entry.type, Indicator.value == entry.value))
        if indicator is None:  # added by hand in Settings, not yet seen in a complaint
            indicator = Indicator(type=entry.type, value=entry.value)
            db.add(indicator)
            db.flush()
        found.append(indicator)
    return found


def snapshot(db: Session, site: Website) -> dict[str, str]:
    """Only facts that are actually known. A missing key is never reported as a change."""
    indicator = db.get_one(Indicator, site.indicator_id)
    facts: dict[str, str] = {
        "Availability": site.failure_reason or "Available",
        "Blacklist": blacklist.check(db, indicator)["result"],
    }
    if not site.failure_reason:
        # Digits are ignored so clocks and visitor counters do not raise alerts.
        words = " ".join(re.sub(r"\d+", "", site.page_text or "").split()).lower()
        facts["Content"] = f"{site.title or 'Untitled'} [{hashlib.sha256(words.encode()).hexdigest()[:12]}]"
        facts["Final address"] = site.final_url
        paid = db.scalars(select(Payment).where(Payment.website_id == site.id)).all()
        facts["Payment ID"] = ", ".join(sorted({p.identifier for p in paid if p.identifier}))
        facts["Payment gateway"] = ", ".join(
            sorted({p.gateway_domain for p in paid if p.gateway_domain}))

    looked_up = db.scalar(select(DomainIntel).where(DomainIntel.indicator_id == indicator.id)
                          .order_by(DomainIntel.id.desc()))
    if looked_up:
        addresses = looked_up.hosting.get("addresses", [])
        known = {
            "IP address": ", ".join(sorted(a["ip"] for a in addresses if a.get("ip"))),
            "Hosting": ", ".join(sorted({a.get("provider") or a.get("asn") or ""
                                         for a in addresses} - {""})),
            "Name servers": ", ".join(looked_up.dns.get("NS", [])),
            "Mail servers": ", ".join(looked_up.dns.get("MX", [])),
            "Registrar": looked_up.registration.get("registrar", ""),
            "SSL certificate": " ".join(
                str(looked_up.ssl[k]) for k in ("issuer", "valid_to", "sha256")
                if looked_up.ssl.get(k)),
        }
        facts.update({k: v for k, v in known.items() if v})
    facts["Related domains"] = ", ".join(r["domain"] for r in blacklist.related(db, indicator))
    return facts


def _lookup(website_id: int) -> None:
    """Refresh domain facts for the check, only if an administrator allows lookups."""
    with SessionLocal() as db:
        setting = db.get(AppSetting, "lookups_enabled")
        site = db.get_one(Website, website_id)
        host = blacklist.host_of(db.get_one(Indicator, site.indicator_id))
        indicator_id = site.indicator_id
        if not host or not setting or setting.value != "1":
            return
    data = intel.lookup(host)
    if data["registration"] or data["dns"]:  # a failed lookup is not a change
        with SessionLocal() as db:
            db.add(DomainIntel(indicator_id=indicator_id, **data))
            db.commit()


def after_visit(website_id: int) -> None:
    with SessionLocal() as db:
        site = db.get_one(Website, website_id)
        indicator = db.get_one(Indicator, site.indicator_id)
        if not is_watched(db, indicator):
            return
        by_monitor = site.requested_by == "monitor"
        # Taken before the new lookup, so that it describes the earlier visit.
        earlier = db.scalar(select(Website).where(
            Website.indicator_id == indicator.id, Website.id < site.id, Website.state == "done")
            .order_by(Website.id.desc()))
        state = db.get(MonitorState, indicator.id)
        before = dict(state.snapshot) if state and state.snapshot else (
            snapshot(db, earlier) if earlier else {})
    _lookup(website_id)

    with SessionLocal() as db:
        site = db.get_one(Website, website_id)
        current = snapshot(db, site)
        changes = [(k, before[k], v) for k, v in current.items() if k in before and before[k] != v]
        for name, old, new in changes:
            db.add(Alert(indicator_id=site.indicator_id, change=name, old_value=old,
                         new_value=new))
        # A recheck replaces the reviewed visit only if the page was read and something changed.
        if by_monitor and earlier and (site.failure_reason or not changes):
            site.keeps_review = True
        elif by_monitor and scoring.latest(db, site.id) is None:
            scoring.score(db, site)
        state = db.get(MonitorState, site.indicator_id) or MonitorState(
            indicator_id=site.indicator_id)
        # Facts that could not be read this time keep their last known value.
        state.snapshot = {**before, **current}
        state.checked_at = now()
        db.add(state)
        db.commit()
