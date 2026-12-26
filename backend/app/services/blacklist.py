"""Blacklist result (FR-19) and related-domain grouping (FR-20)."""
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DomainIntel, Indicator, IndicatorLink, ListEntry, Website
from . import normalise

PAYMENT_TYPES = {"upi", "bank_account", "crypto_wallet"}
SOCIAL_TYPES = {"instagram", "facebook", "telegram", "whatsapp", "social_other"}
VISITABLE = {"domain", "url"} | SOCIAL_TYPES


def visit_url(indicator: Indicator) -> str:
    """The public page for a website, URL or social handle."""
    value = indicator.value
    if indicator.type == "url":
        return value
    if indicator.type == "domain":
        return f"http://{value}"
    # Invite links and other social links are stored as "host/path".
    if "/" in value:
        return f"https://{value}"
    if indicator.type == "whatsapp":
        return f"https://wa.me/{value.lstrip('+')}"
    if value.startswith("id:"):
        return f"https://facebook.com/profile.php?id={value[3:]}"
    host = {"instagram": "instagram.com", "facebook": "facebook.com", "telegram": "t.me"}
    return f"https://{host.get(indicator.type, '')}/{value}"


def host_of(indicator: Indicator) -> str:
    if indicator.type == "url":
        return urlsplit(indicator.value).hostname or ""
    if indicator.type in SOCIAL_TYPES:
        return ""  # a handle on a shared platform has no domain of its own
    return indicator.value


def check(db: Session, indicator: Indicator) -> dict:
    host = host_of(indicator)
    labels = host.split(".")
    values = {indicator.value, *(".".join(labels[i:]) for i in range(len(labels) - 1))}
    entries = db.scalars(select(ListEntry).where(ListEntry.value.in_(values))).all()
    listed = [e for e in entries if e.list_name == "blacklist"]
    if listed:
        levels = {e.reliability.lower() for e in listed}
        if "confirmed" in levels:
            result = "Confirmed Blacklisted"
        else:
            result = "Suspected" if levels == {"suspected"} else "Reported"
    else:
        any_source = db.scalar(select(ListEntry.id).where(ListEntry.list_name == "blacklist"))
        result = "Not Found" if any_source else "Unknown"
    return {
        "result": result,
        "matches": [
            {"value": e.value, "source": e.source, "category": e.category,
             "reliability": e.reliability, "date": e.added_at[:10]}
            for e in listed
        ],
        "takedowns": [
            {"value": e.value, "source": e.source, "date": e.added_at[:10]}
            for e in entries if e.list_name == "actioned"
        ],
    }


def related(db: Session, indicator: Indicator) -> list[dict]:
    """Other domains that share infrastructure, registration, redirects or payment IDs."""
    facts: dict[str, set[tuple[str, str]]] = {}

    def add(domain: str, reason: str, value: object) -> None:
        if value:
            facts.setdefault(domain, set()).add((reason, str(value)))

    sites = db.scalars(select(Indicator).where(Indicator.type.in_(("domain", "url")))).all()
    hosts = {i.id: host_of(i) for i in sites}

    latest: dict[str, DomainIntel] = {}
    for intel in db.scalars(select(DomainIntel).order_by(DomainIntel.id)):
        if host := hosts.get(intel.indicator_id):
            latest[host] = intel
    for host, intel in latest.items():
        # CDN addresses and name servers are shared by unrelated sites.
        if not intel.hosting.get("cdn"):
            for address in intel.hosting.get("addresses", []):
                add(host, "Same IP address", address.get("ip"))
            for server in intel.dns.get("NS", []):
                add(host, "Same name server", server)
        add(host, "Same SSL certificate", intel.ssl.get("sha256"))
        registrar, created = intel.registration.get("registrar"), intel.registration.get("created")
        if registrar and created:
            add(host, "Same registrar and registration day", f"{registrar}, {created[:10]}")

    for site in db.scalars(select(Website).where(Website.state == "done")):
        host = hosts.get(site.indicator_id)
        if not host:
            continue
        final = normalise.domain(site.final_url)
        if final and final != host and not site.failure_reason:
            add(host, "Redirects to", final)
            add(final, "Redirects to", final)
        for contact in site.findings.get("contacts", []):
            if contact["type"] == "upi":
                add(host, "Same payment ID", contact["value"])

    links = db.execute(
        select(IndicatorLink.complaint_pk, Indicator.type, Indicator.value, Indicator.id).join(
            Indicator
        )
    ).all()
    payments: dict[int, set[str]] = {}
    for complaint, kind, value, _ in links:
        if kind in PAYMENT_TYPES:
            payments.setdefault(complaint, set()).add(value)
    for complaint, _, _, indicator_id in links:
        if host := hosts.get(indicator_id):
            for value in payments.get(complaint, ()):
                add(host, "Same payment ID", value)

    own_host = host_of(indicator)
    if not own_host:
        return []
    own = facts.get(own_host, set())
    found = []
    for host, shared_facts in sorted(facts.items()):
        if host != own_host and (shared := own & shared_facts):
            found.append(
                {"domain": host, "reasons": [f"{reason}: {value}" for reason, value in sorted(shared)]}
            )
    return found[:50]
