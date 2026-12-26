"""Regex indicator extraction (FR-07)."""
import re
from dataclasses import dataclass

from . import normalise

# Bare domains are only accepted with a known ending, so "report.pdf" or "Rs.500" are ignored.
TLDS = (
    "com|net|org|in|co|io|info|biz|xyz|top|online|site|shop|store|club|vip|app|dev|live|life|"
    "work|loan|win|bid|icu|cyou|buzz|link|click|fun|pro|tech|space|website|trade|finance|money|"
    "cash|fund|capital|exchange|market|ltd|uk|us|ru|cn|cc|tk|ml|ga|cf|gq|pw|me|tv|ws|to|asia|ai"
)

_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>\"'|]+", re.I)
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_UPI = re.compile(r"(?<![\w.+-])[\w.-]{2,}@[a-z][a-z0-9]{1,30}(?![\w-])(?!\.\w)", re.I)
_DOMAIN = re.compile(
    rf"(?<![\w@./-])(?:[a-z0-9-]+\.)+(?:{TLDS})(?![\w-])(?:/[^\s<>\"'|]*)?", re.I
)
_PHONE = re.compile(r"(?<![\w+])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\w)")
_INTL_PHONE = re.compile(r"(?<![\w+])\+(?!91)\d{1,3}[\s-]?\d{6,12}(?!\w)")
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_ACCOUNT = re.compile(
    r"\b(?:a/c|acc(?:oun)?t)\s*(?:no\.?|number|num)?\s*[:#-]?\s*(\d{9,18})\b", re.I
)
_CRYPTO = re.compile(
    r"\b(?:0x[a-fA-F0-9]{40}|bc1[a-z0-9]{25,59}|T[1-9A-HJ-NP-Za-km-z]{33}"
    r"|[13](?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*[A-Z])[1-9A-HJ-NP-Za-km-z]{25,34})\b"
)
_HANDLE = re.compile(
    r"\b(instagram|insta|telegram|facebook)\b"
    r"(?:\s+(?:id|handle|user(?:name)?|account|page|channel))?\s*(?:is\s+|[:=-]\s*)?"
    r"@([A-Za-z0-9_.]{3,64})",
    re.I,
)


@dataclass(frozen=True)
class Found:
    type: str
    value: str
    raw: str
    context: str


def _context(text: str, start: int, end: int) -> str:
    return " ".join(text[max(0, start - 50) : end + 50].split())


def extract(text: str) -> list[Found]:
    text = normalise.refang(text)
    results: dict[tuple[str, str], Found] = {}
    taken: list[tuple[int, int]] = []  # spans already explained by an earlier pattern

    def free(match: re.Match[str]) -> bool:
        return all(match.end() <= a or match.start() >= b for a, b in taken)

    def add(kind: str, value: str | None, match: re.Match[str]) -> None:
        if value:
            context = _context(text, *match.span())
            results.setdefault((kind, value), Found(kind, value, match.group(), context))

    def add_link(match: re.Match[str]) -> None:
        raw = normalise.strip_punctuation(match.group())
        if found := normalise.social(raw):
            add(found[0], found[1], match)
            return
        if "/" in raw or raw.lower().startswith("http"):
            add("url", normalise.url(raw), match)
        host = normalise.domain(raw)
        if host and not normalise.is_ip(host):  # a bare IP stays a URL only
            add("domain", host, match)

    for match in _URL.finditer(text):
        add_link(match)
        taken.append(match.span())
    for match in _EMAIL.finditer(text):
        if free(match):
            add("email", match.group().lower().rstrip("."), match)
            taken.append(match.span())
    for match in _UPI.finditer(text):
        if free(match):
            add("upi", match.group().lower(), match)
            taken.append(match.span())
    for match in _DOMAIN.finditer(text):
        if free(match):
            add_link(match)
            taken.append(match.span())
    for match in _ACCOUNT.finditer(text):
        if free(match):
            add("bank_account", match.group(1), match)
            taken.append(match.span())
    for pattern in (_PHONE, _INTL_PHONE):
        for match in pattern.finditer(text):
            if free(match):
                add("phone", normalise.phone(match.group()), match)
                taken.append(match.span())
    for match in _IFSC.finditer(text):
        if free(match):
            add("ifsc", match.group(), match)
    for match in _CRYPTO.finditer(text):
        if free(match):
            add("crypto_wallet", match.group(), match)
    for match in _HANDLE.finditer(text):
        platform = match.group(1).lower().replace("insta", "instagram", 1)
        platform = "instagram" if platform.startswith("instagram") else platform
        add(platform, match.group(2).rstrip(".").lower(), match)
    return list(results.values())
