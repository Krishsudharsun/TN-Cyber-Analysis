"""Configurable scoring rules, levels, categories and authorised gateways (FR-23, NFR-09)."""
import json

from sqlalchemy.orm import Session

from ..models import AppSetting

KEY = "scoring_rules"


def _rule(code: str, title: str, weight: int, kind: str, origin: str) -> dict:
    return {"code": code, "title": title, "weight": weight, "kind": kind, "origin": origin,
            "enabled": True}


# "SRS" rows carry the SRS starting weights. "Proposed" rows are placeholders until the 16 flags
# in section (g) of the hackathon document are available.
DEFAULTS: dict = {
    "version": 1,
    "levels": {"medium": 25, "high": 50, "critical": 75},
    "website_types": [
        "Fake investment/trading website", "Phishing / credential theft", "Fake shopping website",
        "Fake job website", "Loan scam", "Lottery or prize scam", "Impersonation", "Other",
    ],
    "fraud_types": [
        "Investment fraud", "Phishing", "Shopping fraud", "Job fraud", "Loan fraud",
        "Lottery fraud", "Impersonation", "Other",
    ],
    "authorised_gateways": [],
    "rules": [
        _rule("BLACKLIST_CONFIRMED", "Confirmed blacklist match", 25, "website", "SRS"),
        _rule("CREDENTIAL_PAGE", "Credential or fake login page", 20, "website", "SRS"),
        _rule("YOUNG_DOMAIN", "Domain under 30 days old", 10, "website", "SRS"),
        _rule("LOOKALIKE", "Look-alike domain", 15, "website", "SRS"),
        _rule("PREVIOUS_COMPLAINTS", "Previous NCRP complaints", 15, "website", "SRS"),
        _rule("UNREALISTIC_RETURN", "Unrealistic return or prize claim", 10, "website", "Proposed"),
        _rule("PERSONAL_UPI", "Personal UPI/account for a business", 15, "payment", "SRS"),
        _rule("PAYEE_IN_COMPLAINTS", "Payee ID named in a complaint", 15, "payment", "Proposed"),
        _rule("CRYPTO_PAYMENT", "Asks for cryptocurrency", 15, "payment", "Proposed"),
        _rule("GIFT_CARD", "Asks for gift cards", 15, "payment", "Proposed"),
        _rule("DIRECT_BANK_TRANSFER", "Direct transfer to a bank account", 10, "payment",
              "Proposed"),
        _rule("QR_PAYMENT", "Payment by QR code", 5, "payment", "Proposed"),
        _rule("UNAUTHORISED_GATEWAY", "Unauthorised payment gateway", 15, "payment", "Proposed"),
    ],
}


def load(db: Session) -> dict:
    stored = db.get(AppSetting, KEY)
    return json.loads(stored.value if stored else json.dumps(DEFAULTS))


def save(db: Session, config: dict) -> dict:
    config = {**config, "version": load(db)["version"] + 1}
    db.merge(AppSetting(key=KEY, value=json.dumps(config)))
    db.flush()
    return config


def level(percentage: float | None, levels: dict) -> str:
    if percentage is None:
        return "Unknown"
    for name in ("critical", "high", "medium"):
        if percentage >= levels[name]:
            return name.title()
    return "Low"
