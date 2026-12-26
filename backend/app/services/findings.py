"""Forms, contact details and suspicious claims found on a page (FR-14)."""
import re

from .extract import extract

_PAYMENT = re.compile(r"card|cvv|cvc|upi|amount|ifsc|cc-|expiry|beneficiary|utr")
_SENSITIVE = re.compile(r"otp|aadhaar|aadhar|\bpan\b|pin")
_CONTACT_TYPES = {"phone", "email", "upi", "whatsapp", "telegram", "instagram", "facebook"}
CLAIMS = (
    r"double your (?:money|investment)",
    r"guaranteed (?:returns?|profit|income)",
    r"\d{2,}\s?% (?:daily|weekly|monthly)? ?(?:returns?|profit)",
    r"(?:100\s?% )?risk[- ]free",
    r"earn (?:rs\.?|₹|inr)\s?[\d,]+ (?:daily|per day)",
    r"limited (?:time )?offer",
    r"you (?:have )?won",
    r"kyc (?:will )?expire",
    r"account (?:will be )?blocked",
)


def _quote(text: str, start: int, end: int) -> str:
    """The match with some context, cut between words rather than inside them."""
    left, right = max(0, start - 30), min(len(text), end + 30)
    while left and not text[left - 1].isspace():
        left -= 1
    while right < len(text) and not text[right].isspace():
        right += 1
    return " ".join(text[left:right].split())


def analyse(forms: list[dict], text: str) -> dict:
    kinds: set[str] = set()
    sensitive: set[str] = set()
    for form in forms:
        fields = " | ".join(form["fields"])
        passwords = sum(field.startswith("password") for field in form["fields"])
        if _PAYMENT.search(fields):
            kinds.add("Payment form")
        if passwords >= 2 or (passwords and re.search(r"confirm|register|signup", fields)):
            kinds.add("Registration form")
        elif passwords:
            kinds.add("Login form")
        sensitive.update(m.group() for m in _SENSITIVE.finditer(fields))
    spans: list[tuple[int, int]] = []
    matches = (re.search(pattern, text, re.I) for pattern in CLAIMS)
    for start, end in sorted(match.span() for match in matches if match):
        # Claims that sit close together are shown as one quotation.
        if spans and start - spans[-1][1] <= 30:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
    claims = [_quote(text, a, b) for a, b in spans]
    contacts = [
        {"type": f.type, "value": f.value} for f in extract(text) if f.type in _CONTACT_TYPES
    ]
    return {
        "forms": sorted(kinds),
        "sensitive_fields": sorted(sensitive),
        "contacts": contacts[:50],
        "claims": claims,
    }
