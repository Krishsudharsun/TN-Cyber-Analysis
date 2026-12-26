"""Uses its own local test pages, as SRS section 9 asks."""
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import config
from app.services import browser, intel, netguard, visit_worker

PAGE = b"""<html><head><title>Demo Invest</title><meta name="description" content="demo"></head>
<body><h1>Double your money in 7 days</h1><p>Pay to payee.demo@ybl or call 9000000001</p>
<form method="post" action="/steal"><input name="user"><input type="password" name="pw"></form>
<form><input name="upi_id"><input name="amount"></form>
<script>fetch('/steal', {method: 'POST', body: 'x'}).catch(() => {});</script>
<img src="http://127.0.0.1:9999/internal.png"></body></html>"""
posts: list[str] = []


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/to-private":
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
            self.end_headers()
            return
        status, body = 200, PAGE
        if self.path == "/captcha":
            body = b"<body>Please verify you are human</body>"
        if self.path == "/missing":
            status, body = 404, b"<body>nothing</body>"
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        posts.append(self.path)

    def log_message(self, *args):
        pass


@pytest.fixture
def site(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(config, "ALLOW_HOSTS", frozenset({host}))
    monkeypatch.setattr(config, "BROWSER_SANDBOX", False)  # tests may run as root
    yield f"http://{host}"
    server.shutdown()


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.1.2.3", "192.168.0.5", "169.254.169.254", "0.0.0.0", "::1", "fd00::1",
     "::ffff:127.0.0.1", "64:ff9b::7f00:1", "100.64.0.1"],
)
def test_private_addresses_are_not_public(address):
    assert not netguard.is_public(address)


def test_localhost_is_blocked_without_an_allow_entry(monkeypatch):
    monkeypatch.setattr(config, "BROWSER_SANDBOX", False)
    result = browser.visit("http://localhost/")
    assert result.failure_reason.startswith("Blocked")
    assert result.screenshot is None


def test_redirect_to_private_address_is_blocked(site):
    result = browser.visit(f"{site}/to-private")
    assert result.failure_reason.startswith("Blocked")
    assert result.blocked[0]["host"] == "169.254.169.254"
    assert result.screenshot is None


def test_failure_reasons(site):
    assert browser.visit(f"{site}/captcha").failure_reason == "CAPTCHA"
    assert browser.visit(f"{site}/missing").failure_reason == "Unavailable"
    assert browser.visit("http://no-such-host.invalid/").failure_reason == "DNS failure"


def test_visit_saves_verifiable_evidence_and_never_posts(client, admin, site):
    from app.db import SessionLocal
    from app.models import Indicator

    with SessionLocal() as db:
        indicator = Indicator(type="url", value=f"{site}/")
        db.add(indicator)
        db.commit()
    url = f"/api/indicators/{indicator.id}"
    assert client.post(f"{url}/visit", headers=admin).status_code == 202
    visit_worker.wait_idle()
    record = client.get(f"{url}/record", headers=admin).json()
    visit = record["visits"][0]
    assert (visit["http_status"], visit["failure_reason"]) == (200, "")
    assert visit["title"] == "Demo Invest"
    assert visit["findings"]["forms"] == ["Login form", "Payment form"]
    assert {"type": "upi", "value": "payee.demo@ybl"} in visit["findings"]["contacts"]
    assert visit["findings"]["claims"]
    assert [b["host"] for b in visit["blocked"]] == ["127.0.0.1"]  # the hidden image on port 9999
    assert posts == []

    shot = next(e for e in visit["evidence"] if e["kind"] == "screenshot")
    check = client.get(f"/api/evidence/{shot['id']}/verify", headers=admin).json()
    assert check["match"] is True
    image = client.get(f"/api/evidence/{shot['id']}/file", headers=admin)
    assert image.content.startswith(b"\x89PNG")
    assert client.get(f"/api/evidence/{shot['id']}/file").status_code == 401


def test_lookups_are_off_until_an_admin_allows_them(client, admin, monkeypatch):
    from app.db import SessionLocal
    from app.models import Indicator

    with SessionLocal() as db:
        items = [Indicator(type="domain", value=v) for v in ("a-demo.com", "b-demo.com")]
        db.add_all(items)
        db.commit()
    url = f"/api/indicators/{items[0].id}/lookup"
    assert client.post(url, headers=admin).status_code == 409
    client.put("/api/settings", headers=admin, json={"lookups_enabled": True})
    fake = {"registration": {}, "dns": {}, "ssl": {"sha256": "abc"}, "source": "test",
            "hosting": {"addresses": [{"ip": "93.184.216.34"}]}}
    monkeypatch.setattr(intel, "lookup", lambda host: fake)
    for item in items:
        assert client.post(f"/api/indicators/{item.id}/lookup", headers=admin).status_code == 201
    record = client.get(f"/api/indicators/{items[0].id}/record", headers=admin).json()
    assert record["related"][0]["domain"] == "b-demo.com"
    assert "Same IP address: 93.184.216.34" in record["related"][0]["reasons"]
    assert record["blacklist"]["result"] == "Unknown"


def test_blacklist_import_and_result(client, admin):
    from app.db import SessionLocal
    from app.models import Indicator

    with SessionLocal() as db:
        item = Indicator(type="domain", value="pay.evil-demo.top")
        db.add(item)
        db.commit()
    data = (
        b"type,value,source,category,reliability\n"
        b"domain,evil-demo[.]top,Demo list,Phishing,confirmed\n"
        b"domain,???,Demo list,,\n"
    )
    result = client.post(
        "/api/lists/import", headers=admin, files={"file": ("b.csv", data)}
    ).json()
    assert result == {"added": 1, "skipped": 0, "failed": 1}
    record = client.get(f"/api/indicators/{item.id}/record", headers=admin).json()
    assert record["blacklist"]["result"] == "Confirmed Blacklisted"


def test_rdap_parsing():
    data = {
        "events": [{"eventAction": "registration", "eventDate": "2026-12-01T00:00:00Z"}],
        "status": ["active"],
        "entities": [{
            "roles": ["registrar"],
            "vcardArray": ["vcard", [["fn", {}, "text", "Demo Registrar"]]],
            "entities": [{"roles": ["abuse"],
                          "vcardArray": ["vcard", [["email", {}, "text", "abuse@example.com"]]]}],
        }],
    }
    parsed = intel.parse_domain_rdap(data, datetime(2026, 12, 25, tzinfo=UTC))
    assert parsed["age_days"] == 24
    assert parsed["registrar"] == "Demo Registrar"
    assert parsed["abuse_contact"] == "abuse@example.com"
