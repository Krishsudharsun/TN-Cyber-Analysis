"""Passive payment detection from a saved page (FR-21, FR-22). Nothing is clicked or paid."""
import re
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np

from .extract import extract

GATEWAYS = {
    "razorpay.com": "Razorpay", "rzp.io": "Razorpay", "payu.in": "PayU", "cashfree.com": "Cashfree",
    "ccavenue.com": "CCAvenue", "instamojo.com": "Instamojo", "billdesk.com": "BillDesk",
    "paytm.com": "Paytm", "paytm.me": "Paytm", "phonepe.com": "PhonePe", "stripe.com": "Stripe",
    "paypal.com": "PayPal", "paypal.me": "PayPal", "nowpayments.io": "NOWPayments",
}
_PAYMENT_LINK_HOSTS = ("rzp.io", "paytm.me", "paypal.me")
_PERSONAL_HANDLES = {
    "ybl", "ibl", "axl", "okaxis", "oksbi", "okhdfcbank", "okicici", "paytm", "upi", "apl",
}
_TEXT_MODES = (
    ("IMPS/NEFT/RTGS", r"\b(?:IMPS|NEFT|RTGS)\b"),
    ("Bank transfer", r"\bbank transfer\b|\bIFSC\b"),
    ("Cards", r"\b(?:credit|debit) card\b|\b(?:visa|mastercard|rupay)\b"),
    ("Net banking", r"\bnet ?banking\b"),
    ("Wallet", r"\b(?:wallet (?:payment|transfer)|pay (?:by|via|with) (?:\w+ )?wallet)\b"),
    ("Crypto", r"\b(?:bitcoin|btc|usdt|ethereum|trc-?20|crypto(?:currency)? (?:payment|deposit))\b"),
    ("Gift card", r"\bgift ?cards?\b"),
    ("International", r"\b(?:SWIFT code|IBAN|western union|moneygram)\b"),
    ("UPI", r"\bUPI\b"),
)


def _item(mode: str, detail: str, source: str, identifier: str = "", gateway: str = "",
          gateway_domain: str = "") -> dict:
    return {
        "mode": mode, "detail": detail[:300], "source": source, "identifier": identifier[:255],
        "gateway": gateway, "gateway_domain": gateway_domain,
        "anonymous": mode in ("Crypto", "Gift card"),
        "suspicious": mode in ("Crypto", "Gift card") or is_personal_upi(identifier),
    }


def is_personal_upi(identifier: str) -> bool:
    """A consumer-app handle. It suggests a personal account; an officer must verify."""
    return "@" in identifier and identifier.rsplit("@", 1)[1].lower() in _PERSONAL_HANDLES


def read_qr_codes(png: bytes) -> list[tuple[str, bytes]]:
    """(decoded text, cropped image) for every readable QR code on the screenshot."""
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return []
    try:
        ok, texts, points, _ = cv2.QRCodeDetector().detectAndDecodeMulti(image)
    except cv2.error:
        return []
    found = []
    for text, corners in zip(texts, points, strict=False) if ok else []:
        if not text:
            continue
        x, y, width, height = cv2.boundingRect(corners.astype(np.int32))
        crop = image[max(0, y - 10) : y + height + 10, max(0, x - 10) : x + width + 10]
        encoded, buffer = cv2.imencode(".png", crop)
        if encoded:
            found.append((text, buffer.tobytes()))
    return found


def detect(text: str, links: list[str], qr_texts: list[str]) -> list[dict]:
    found: dict[tuple[str, str], dict] = {}

    def add(item: dict) -> None:
        found.setdefault((item["mode"], item["identifier"] or item["gateway_domain"]), item)

    def around(match: re.Match[str]) -> str:
        return " ".join(text[max(0, match.start() - 40) : match.end() + 40].split())

    for entry in extract(text):
        if entry.type == "upi":
            add(_item("UPI", entry.context, "text", entry.value))
        elif entry.type == "bank_account":
            add(_item("Bank transfer", entry.context, "text", entry.value))
        elif entry.type == "crypto_wallet":
            add(_item("Crypto", entry.context, "text", entry.value))
    identified = {mode for mode, _ in found}
    for mode, pattern in _TEXT_MODES:
        if mode not in identified and (match := re.search(pattern, text, re.I)):
            add(_item(mode, around(match), "text"))

    for code in qr_texts:
        if code.lower().startswith("upi://"):
            payee = parse_qs(urlsplit(code).query).get("pa", [""])[0].lower()
            add(_item("UPI QR", code, "qr", payee))
        else:
            add(_item("QR code", code, "qr"))

    for link in links:
        if link.lower().startswith("upi://"):
            payee = parse_qs(urlsplit(link).query).get("pa", [""])[0].lower()
            add(_item("Payment link", link, "link", payee))
            continue
        try:
            host = (urlsplit(link).hostname or "").lower()
        except ValueError:
            continue
        for domain, name in GATEWAYS.items():
            if host == domain or host.endswith("." + domain):
                mode = "Payment link" if domain in _PAYMENT_LINK_HOSTS else "Payment gateway"
                add(_item(mode, link, "link", gateway=name, gateway_domain=domain))
    return list(found.values())
