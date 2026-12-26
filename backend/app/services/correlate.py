"""Status of an indicator (FR-09, FR-11) and look-alike domains (FR-10)."""
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ListEntry

# Highest priority first.
_LIST_STATUS = (
    ("whitelist", "Whitelisted/Benign"),
    ("blacklist", "Blacklisted"),
    ("actioned", "Previously Actioned"),
    ("monitoring", "Under Monitoring"),
)
STATUSES = [label for _, label in _LIST_STATUS] + ["Previously Reported", "New"]
_MULTI_PART = {"co", "com", "net", "org", "gov", "ac"}
_HOMOGLYPHS = str.maketrans({"0": "o", "1": "l", "3": "e", "5": "s"})


class Lists:
    """All list entries, loaded once per request."""

    def __init__(self, db: Session) -> None:
        self.entries: dict[tuple[str, str], set[str]] = {}
        for entry in db.scalars(select(ListEntry)):
            self.entries.setdefault((entry.type, entry.value), set()).add(entry.list_name)

    def names_for(self, kind: str, value: str) -> set[str]:
        names = set(self.entries.get((kind, value), ()))
        if kind in ("domain", "url"):
            host = value.split("://", 1)[-1].split("/")[0].split(":")[0]
            labels = host.split(".")
            # A listed domain also covers its subdomains and pages.
            for index in range(len(labels) - 1):
                names |= self.entries.get(("domain", ".".join(labels[index:])), set())
        return names

    def status(self, kind: str, value: str, complaint_count: int) -> str:
        names = self.names_for(kind, value)
        for list_name, label in _LIST_STATUS:
            if list_name in names:
                return label
        return "Previously Reported" if complaint_count > 1 else "New"


def _split(domain: str) -> tuple[str, str]:
    """('brand', 'co.in') from 'pay.brand.co.in'."""
    labels = domain.split(".")
    size = 2 if len(labels) > 2 and labels[-2] in _MULTI_PART else 1
    return labels[-size - 1], ".".join(labels[-size:])


def registered_domain(host: str) -> str:
    """'brand.co.in' from 'pay.brand.co.in'."""
    if "." not in host:
        return host
    return ".".join(_split(host))


def edit_distance(a: str, b: str) -> int:
    """Damerau-Levenshtein: a swap of neighbouring letters counts once."""
    previous2: list[int] = []
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            cost = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cost = min(cost, previous2[j - 2] + 1)
            current.append(cost)
        previous2, previous = previous, current
    return previous[-1]


def _skeleton(label: str) -> str:
    return label.replace("-", "").replace("rn", "m").replace("vv", "w").translate(_HOMOGLYPHS)


def lookalike_reason(a: str, b: str) -> str | None:
    label_a, ending_a = _split(a)
    label_b, ending_b = _split(b)
    if label_a == label_b:
        return "Same name, different ending" if ending_a != ending_b else None
    if _skeleton(label_a) == _skeleton(label_b):
        return "Look-alike characters or hyphens"
    shortest = min(len(label_a), len(label_b))
    limit = 2 if shortest >= 9 else 1 if shortest >= 5 else 0
    if limit and edit_distance(label_a, label_b) <= limit:
        return "Typing variation"
    return None


def lookalikes(domain: str, others: Iterable[str]) -> list[dict]:
    found = []
    for other in others:
        if other != domain and (reason := lookalike_reason(domain, other)):
            found.append({"domain": other, "reason": reason})
    return found[:25]
