"""Turn the many spellings of one indicator into one stored value (FR-08)."""
import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

_REFANG = (
    (re.compile(r"h(?:xx|\*\*)p(s?)", re.I), r"http\1"),
    (re.compile(r"\s?[\[\(\{]\s?(?:\.|dot)\s?[\]\)\}]\s?", re.I), "."),
    (re.compile(r"\s?[\[\(\{]\s?(?:@|at)\s?[\]\)\}]\s?", re.I), "@"),
    (re.compile(r"\[:\]|\[://\]"), lambda m: "://" if "//" in m.group() else ":"),
)

SOCIAL_HOSTS = {
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "fb.me": "facebook",
    "t.me": "telegram",
    "telegram.me": "telegram",
    "wa.me": "whatsapp",
    "api.whatsapp.com": "whatsapp",
    "chat.whatsapp.com": "whatsapp",
    "twitter.com": "social_other",
    "x.com": "social_other",
    "youtube.com": "social_other",
    "youtu.be": "social_other",
}


def refang(text: str) -> str:
    for pattern, replacement in _REFANG:
        text = pattern.sub(replacement, text)
    return text


def strip_punctuation(value: str) -> str:
    return value.strip().rstrip(".,;:!?'\">)]}").lstrip("'\"<([{")


def is_ip(host: str) -> bool:
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        return False
    return True


def domain(value: str) -> str | None:
    host = strip_punctuation(refang(value)).lower()
    if "://" in host:
        try:
            host = urlsplit(host).hostname or ""
        except ValueError:
            return None
    host = host.split("/")[0].split(":")[0].rstrip(".")
    host = host.removeprefix("www.")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    if not is_ip(host) and not re.fullmatch(r"(?:[a-z0-9_-]{1,63}\.)+[a-z0-9-]{2,63}", host):
        return None
    return host


def url(value: str) -> str | None:
    raw = strip_punctuation(refang(value))
    if not re.match(r"https?://", raw, re.I):
        raw = "http://" + raw
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return None
    host = domain(parts.hostname or "")
    if host is None:
        return None
    netloc = f"{host}:{port}" if port and port not in (80, 443) else host
    return urlunsplit((parts.scheme.lower(), netloc, parts.path.rstrip("/"), parts.query, ""))


def phone(value: str) -> str | None:
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return "+91" + digits
    # Foreign numbers must carry an explicit + sign.
    if value.strip().startswith("+") and 8 <= len(digits) <= 15:
        return "+" + digits
    return None


def social(value: str) -> tuple[str, str] | None:
    """Return (type, value) for a social link, else None."""
    raw = strip_punctuation(refang(value))
    if not re.match(r"https?://", raw, re.I):
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    for prefix in ("www.", "m.", "mobile."):
        host = host.removeprefix(prefix)
    kind = SOCIAL_HOSTS.get(host)
    if kind is None:
        return None
    path = parts.path.strip("/")
    segments = path.split("/") if path else []
    if host in ("wa.me", "api.whatsapp.com"):
        number = segments[0] if host == "wa.me" and segments else ""
        if match := re.search(r"phone=(\+?\d+)", parts.query):
            number = match.group(1)
        normal = phone("+" + number.lstrip("+")) if number else None
        return (kind, normal) if normal else None
    if not segments:
        return None
    if host == "chat.whatsapp.com" or segments[0] == "joinchat" or segments[0].startswith("+"):
        return (kind, f"{host}/{path}")  # invite codes are case sensitive
    if segments[0] == "profile.php":
        match = re.search(r"id=(\d+)", parts.query)
        return (kind, f"id:{match.group(1)}") if match else None
    if kind == "social_other":
        return (kind, f"{host}/{path}".lower())
    return (kind, segments[0].lower().lstrip("@"))


def by_type(kind: str, value: str) -> tuple[str, str] | None:
    """Normalise a value of a known type, e.g. one returned by the AI."""
    cleaned = strip_punctuation(refang(value))
    if not cleaned:
        return None
    if kind in ("url", "domain", "instagram", "facebook", "telegram", "whatsapp", "social_other"):
        if found := social(cleaned):
            return found
    if kind == "url":
        result = url(cleaned)
    elif kind == "domain":
        result = domain(cleaned)
    elif kind == "phone":
        result = phone(cleaned)
    elif kind in ("email", "upi"):
        result = cleaned.lower() if re.fullmatch(r"[^@\s]+@[^@\s]+", cleaned) else None
    elif kind == "whatsapp":
        result = phone(cleaned)
    elif kind in ("instagram", "facebook", "telegram"):
        handle = cleaned.lstrip("@").lower()
        result = handle if re.fullmatch(r"[a-z0-9_.]{3,64}", handle) else None
    elif kind == "ifsc":
        result = cleaned.upper() if re.fullmatch(r"[A-Za-z]{4}0[A-Za-z0-9]{6}", cleaned) else None
    elif kind == "bank_account":
        digits = re.sub(r"[\s-]", "", cleaned)
        result = digits if re.fullmatch(r"\d{9,18}", digits) else None
    else:
        result = cleaned
    return (kind, result) if result else None
