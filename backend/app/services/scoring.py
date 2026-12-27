"""Rule-based risk score with a reason for every flag (FR-22 to FR-25, NFR-10).

percentage = 100 x (weights of flags found) / (weights of criteria that could be checked)
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    DomainIntel,
    Indicator,
    IndicatorLink,
    ListEntry,
    Payment,
    Review,
    RiskResult,
    Website,
)
from . import blacklist, correlate, normalise, payments, rules

FOUND, NOT_FOUND, NOT_APPLICABLE = "found", "not_found", "not_applicable"


def _checks(db: Session, site: Website, config: dict) -> dict[str, tuple[str, str]]:
    """code -> (state, reason) for every rule that can be worked out automatically."""
    indicator = db.get_one(Indicator, site.indicator_id)
    host = blacklist.host_of(indicator)
    # A social platform's own forms and scripts say nothing about the suspect profile.
    platform = indicator.type in blacklist.SOCIAL_TYPES
    page_read = not site.failure_reason and not platform
    findings = site.findings or {}
    paid = db.scalars(select(Payment).where(Payment.website_id == site.id)).all()
    result: dict[str, tuple[str, str]] = {}

    def put(code: str, checked: bool, found: str, clear: str, why_not: str = "") -> None:
        if not checked:
            result[code] = (NOT_APPLICABLE, why_not)
        else:
            result[code] = (FOUND, found) if found else (NOT_FOUND, clear)

    unread = ("Social platform page: check by eye" if platform
              else f"The page was not read ({site.failure_reason})")

    listed = blacklist.check(db, indicator)
    put("BLACKLIST_CONFIRMED", listed["result"] != "Unknown",
        "Listed as confirmed by " + ", ".join(sorted({m["source"] for m in listed["matches"]}))
        if listed["result"] == "Confirmed Blacklisted" else "",
        f"Blacklist result: {listed['result']}", "No blacklist has been loaded")

    forms = findings.get("forms", [])
    sensitive = findings.get("sensitive_fields", [])
    asks = [f for f in forms if f in ("Login form", "Registration form")]
    asks += [f"field: {s}" for s in sensitive]
    put("CREDENTIAL_PAGE", page_read, "Page has " + ", ".join(asks) if asks else "",
        "No login or secret fields", unread)

    intel = db.scalar(select(DomainIntel).where(DomainIntel.indicator_id == indicator.id)
                      .order_by(DomainIntel.id.desc()))
    age = intel.registration.get("age_days") if intel else None
    put("YOUNG_DOMAIN", age is not None,
        f"Domain is {age} days old" if age is not None and age < 30 else "",
        f"Domain is {age} days old", "Domain age is not known")

    compare: set[str] = set()
    if host and not normalise.is_ip(host):
        compare = set(db.scalars(select(Indicator.value).where(Indicator.type == "domain")))
        compare |= set(db.scalars(select(ListEntry.value).where(ListEntry.type == "domain")))
        compare.discard(host)
    alike = correlate.lookalikes(host, sorted(compare)) if compare else []
    put("LOOKALIKE", bool(compare),
        ", ".join(f"{a['domain']} ({a['reason']})" for a in alike[:3]),
        "No similar domain seen", "No other domain to compare with")

    same = [indicator.id] if platform else [
        i.id for i in db.scalars(select(Indicator).where(Indicator.type.in_(("domain", "url"))))
        if blacklist.host_of(i) == host
    ]
    complaints = set(db.scalars(
        select(IndicatorLink.complaint_pk).where(IndicatorLink.indicator_id.in_(same))))
    put("PREVIOUS_COMPLAINTS", True,
        f"Named in {len(complaints)} complaints" if len(complaints) > 1 else "",
        "Named in no earlier complaint")

    claims = findings.get("claims", [])
    put("UNREALISTIC_RETURN", page_read, f"“{claims[0]}”" if claims else "",
        "No such claim found", unread)

    identifiers = [p.identifier for p in paid if p.identifier]
    personal = [i for i in identifiers if payments.is_personal_upi(i)]
    put("PERSONAL_UPI", page_read,
        f"UPI ID on a personal-app handle: {personal[0]} (verify the payee)" if personal else "",
        "No personal UPI ID seen", unread)
    named = set(db.scalars(select(Indicator.value).join(IndicatorLink).where(
        Indicator.type.in_(blacklist.PAYMENT_TYPES))))
    reused = sorted(set(identifiers) & named)
    put("PAYEE_IN_COMPLAINTS", page_read,
        f"{', '.join(reused)} also appears in complaints" if reused else "",
        "No payee ID from the page is in a complaint", unread)

    for code, mode, label in (("CRYPTO_PAYMENT", "Crypto", "cryptocurrency"),
                              ("GIFT_CARD", "Gift card", "gift cards")):
        hit = next((p for p in paid if p.mode == mode), None)
        put(code, page_read, f"Mentions {label}: {hit.detail}" if hit else "",
            f"No {label} seen", unread)
    account = next((p for p in paid if p.mode == "Bank transfer" and p.identifier), None)
    put("DIRECT_BANK_TRANSFER", page_read,
        f"Account number shown: {account.identifier}" if account else "",
        "No account number shown", unread)
    qr = next((p for p in paid if p.mode in ("UPI QR", "QR code")), None)
    put("QR_PAYMENT", page_read,
        f"QR code on page: {qr.identifier or qr.detail}" if qr and qr.mode == "UPI QR" else "",
        "No payment QR code seen", unread)

    authorised = {g.lower() for g in config["authorised_gateways"]}
    gateways = sorted({p.gateway_domain for p in paid if p.gateway_domain})
    unknown = [g for g in gateways if g not in authorised]
    put("UNAUTHORISED_GATEWAY", page_read and bool(authorised),
        f"Not on the authorised list: {', '.join(unknown)}" if unknown else "",
        "No unlisted gateway seen",
        unread if not page_read else "No authorised gateway list has been entered")

    # Red flags from the AI count only when a configured rule has the same code.
    for flag in site.ai_flags or []:
        state = result.get(flag["code"], (NOT_APPLICABLE, ""))[0]
        if state != FOUND:
            result[flag["code"]] = (FOUND, f"AI: “{flag['evidence'][:200]}” (verify)")
    return result


def latest_review(db: Session, website_id: int) -> Review | None:
    return db.scalar(
        select(Review).where(Review.website_id == website_id).order_by(Review.id.desc())
    )


def _percentage(flags: list[dict]) -> float | None:
    applicable = sum(f["weight"] for f in flags if f["state"] != NOT_APPLICABLE)
    if not applicable:
        return None
    return round(100 * sum(f["weight"] for f in flags if f["state"] == FOUND) / applicable, 1)


def score(db: Session, site: Website) -> RiskResult:
    """Calculate and store a new result. Earlier results are kept."""
    config = rules.load(db)
    automatic = _checks(db, site, config)
    review = latest_review(db, site.id)
    confirmed: dict = review.officer_values.get("flags", {}) if review else {}

    flags = []
    for rule in config["rules"]:
        if not rule["enabled"]:
            continue
        state, reason = automatic.get(
            rule["code"], (NOT_APPLICABLE, "Needs an officer to check it"))
        by = "auto"
        if rule["code"] in confirmed and review:
            state = FOUND if confirmed[rule["code"]] else NOT_FOUND
            answer = "Confirmed" if confirmed[rule["code"]] else "Ruled out"
            reason, by = f"{answer} by {review.officer}. {reason}".strip(), "officer"
        flags.append({**{k: rule[k] for k in ("code", "title", "weight", "kind", "origin")},
                      "state": state, "reason": reason, "source": by})

    percentage = _percentage(flags)
    paid = db.scalars(select(Payment).where(Payment.website_id == site.id)).all()
    states = {f["code"]: f["state"] for f in flags}
    gateway_hosts = {p.gateway_domain for p in paid if p.gateway_domain}
    listed = db.scalar(select(ListEntry.id).where(
        ListEntry.list_name == "blacklist", ListEntry.value.in_(gateway_hosts)))
    if "UNAUTHORISED_GATEWAY" in confirmed:
        unauthorised = "Yes" if confirmed["UNAUTHORISED_GATEWAY"] else "No"
    elif listed:
        unauthorised = "Yes"
    elif site.failure_reason:
        unauthorised = "Requires Verification"
    elif gateway_hosts - {g.lower() for g in config["authorised_gateways"]}:
        unauthorised = "Requires Verification"
    else:
        unauthorised = "No"
    suspicious = any(p.suspicious for p in paid) or any(
        f["kind"] == "payment" and f["state"] == FOUND for f in flags)
    anonymous = "Yes" if any(p.anonymous for p in paid) else "No"

    payment_flags = [f for f in flags if f["kind"] == "payment"]
    record = RiskResult(
        website_id=site.id,
        payment_flags=payment_flags,
        website_flags=[f for f in flags if f["kind"] != "payment"],
        percentage=percentage,
        level=rules.level(percentage, config["levels"]),
        rule_version=config["version"],
        summary={
            "payment_percentage": _percentage(payment_flags),
            "flags_found": sum(f["state"] == FOUND for f in flags),
            "applicable": sum(f["state"] != NOT_APPLICABLE for f in flags),
            "weight_found": sum(f["weight"] for f in flags if f["state"] == FOUND),
            "weight_applicable": sum(f["weight"] for f in flags if f["state"] != NOT_APPLICABLE),
            "anonymous": "Unknown" if site.failure_reason else anonymous,
            "suspicious": "Yes" if suspicious else "Unknown" if site.failure_reason else "No",
            "unauthorised_gateway": unauthorised,
        },
    )
    db.add(record)
    db.flush()
    return record


def latest(db: Session, website_id: int) -> RiskResult | None:
    return db.scalar(
        select(RiskResult).where(RiskResult.website_id == website_id)
        .order_by(RiskResult.id.desc())
    )


def latest_sites(db: Session) -> list[Website]:
    """The visit of each website that reviews and exports refer to."""
    newest: dict[int, Website] = {}
    for site in db.scalars(select(Website).where(
            Website.state == "done", Website.keeps_review.isnot(True)).order_by(Website.id)):
        newest[site.indicator_id] = site
    return list(newest.values())

