"""Domain registration, DNS, hosting and SSL lookups (FR-17, FR-18).

Only the domain name or IP address is sent out (NFR-01). Every value that cannot be found is
left out and shown as "Unavailable". Historical DNS needs an authorised source; none is set up.
"""
import hashlib
import socket
import ssl
from datetime import UTC, datetime

import dns.exception
import dns.resolver
import httpx
from cryptography import x509
from cryptography.x509.oid import NameOID

from . import netguard, normalise
from .correlate import registered_domain

RDAP = "https://rdap.org"
_CDNS = ("cloudflare", "akamai", "fastly", "cloudfront", "incapsula", "sucuri", "edgecast")


def _rdap(path: str) -> dict | None:
    try:
        response = httpx.get(f"{RDAP}/{path}", timeout=10, follow_redirects=True)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _vcard(entity: dict) -> dict:
    fields = {}
    for item in (entity.get("vcardArray") or [None, []])[1]:
        if item[0] in ("fn", "org", "email", "tel") and isinstance(item[3], str):
            fields[item[0]] = item[3].removeprefix("tel:")
    return fields


def parse_domain_rdap(data: dict, today: datetime | None = None) -> dict:
    events = {e.get("eventAction"): e.get("eventDate") for e in data.get("events", [])}
    result: dict = {
        "created": events.get("registration"),
        "expires": events.get("expiration"),
        "updated": events.get("last changed"),
        "status": data.get("status") or None,
    }
    pending = list(data.get("entities", []))
    while pending:
        entity = pending.pop(0)
        pending += entity.get("entities", [])
        card, roles = _vcard(entity), entity.get("roles", [])
        if "registrar" in roles:
            result["registrar"] = card.get("fn")
        for role, key in (("abuse", "abuse_contact"), ("legal", "legal_contact")):
            if role in roles:
                result[key] = ", ".join(v for k, v in card.items() if k in ("email", "tel")) or None
    if result["created"]:
        try:
            created = datetime.fromisoformat(result["created"].replace("Z", "+00:00"))
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            result["age_days"] = ((today or datetime.now(UTC)) - created).days
        except ValueError:
            pass
    return {k: v for k, v in result.items() if v is not None}


def _query(name: str, record: str) -> list[str]:
    try:
        answer = dns.resolver.resolve(name, record, lifetime=5)
    except (dns.exception.DNSException, ValueError):
        return []
    return sorted(item.to_text().strip('"').rstrip(".") for item in answer)


def dns_records(host: str) -> dict:
    zone = registered_domain(host)
    records = {
        "A": _query(host, "A"),
        "AAAA": _query(host, "AAAA"),
        "CNAME": _query(host, "CNAME"),
        "NS": _query(zone, "NS"),
        "MX": _query(zone, "MX"),
    }
    return {k: v for k, v in records.items() if v}


def _asn(ip: str) -> str | None:
    """Team Cymru's public DNS service: IPv4 address to AS number."""
    if ":" in ip:
        return None
    answer = _query(".".join(reversed(ip.split("."))) + ".origin.asn.cymru.com", "TXT")
    return f"AS{answer[0].split('|')[0].strip().split()[0]}" if answer else None


def hosting(records: dict) -> dict:
    addresses = []
    for ip in (records.get("A", []) + records.get("AAAA", []))[:4]:
        if not netguard.is_public(ip):
            addresses.append({"ip": ip, "note": "private address"})
            continue
        network = _rdap(f"ip/{ip}") or {}
        entry = {"ip": ip, "network": network.get("name"), "country": network.get("country"),
                 "asn": _asn(ip)}
        for entity in network.get("entities", []):
            if "registrant" in entity.get("roles", []):
                entry["provider"] = _vcard(entity).get("fn")
        addresses.append({k: v for k, v in entry.items() if v})
    clues = " ".join(
        [*records.get("CNAME", []), *records.get("NS", [])]
        + [f"{a.get('network', '')} {a.get('provider', '')}" for a in addresses]
    ).lower()
    cdn = next((name for name in _CDNS if name in clues), None)
    result: dict = {"addresses": addresses}
    if cdn:
        result["cdn"] = cdn
    return result


def certificate(host: str) -> dict:
    """Read the certificate even if it is invalid, then say whether it verifies."""
    try:
        address = netguard.resolve_public(host, 443)
        loose = ssl.create_default_context()
        loose.check_hostname = False
        loose.verify_mode = ssl.CERT_NONE
        with socket.create_connection((address, 443), timeout=8) as raw:
            with loose.wrap_socket(raw, server_hostname=host) as secure:
                der = secure.getpeercert(binary_form=True)
    except (netguard.Blocked, netguard.DnsFailure, OSError):
        return {}
    if not der:
        return {}
    cert = x509.load_der_x509_certificate(der)

    def name_of(name: x509.Name) -> str:
        values = name.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
        values = values or name.get_attributes_for_oid(NameOID.COMMON_NAME)
        return str(values[0].value) if values else ""

    try:
        with socket.create_connection((address, 443), timeout=8) as raw:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=host):
                trusted = True
    except OSError:
        trusted = False
    return {
        "issuer": name_of(cert.issuer),
        "subject": name_of(cert.subject),
        "valid_from": cert.not_valid_before_utc.date().isoformat(),
        "valid_to": cert.not_valid_after_utc.date().isoformat(),
        "trusted": trusted,
        "sha256": hashlib.sha256(der).hexdigest(),
    }


def lookup(host: str) -> dict:
    if normalise.is_ip(host):
        records, data = {"A": [host]}, None
    else:
        records = dns_records(host)
        data = _rdap(f"domain/{registered_domain(host)}")
    return {
        "registration": parse_domain_rdap(data) if data else {},
        "dns": records,
        "hosting": hosting(records),
        "ssl": certificate(host),
        "source": "RDAP (rdap.org), system DNS, Team Cymru ASN, live TLS",
    }
