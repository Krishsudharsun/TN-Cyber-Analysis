from datetime import UTC, datetime, timedelta

import pytest

from app.db import SessionLocal
from app.models import Indicator
from app.services import ai_client, browser, scheduler, visit_worker

page = {"text": "Pay to first.demo@ybl", "failure": ""}


@pytest.fixture(autouse=True)
def fake_site(monkeypatch):
    page.update(text="Pay to first.demo@ybl", failure="")

    def visit(url):
        if page["failure"]:
            return browser.Visit(final_url=url, failure_reason=page["failure"])
        return browser.Visit(final_url=url, http_status=200, title="Shop", text=page["text"])

    def off(**_):
        raise ai_client.AIUnavailable("off")

    monkeypatch.setattr(browser, "visit", visit)
    monkeypatch.setattr(ai_client, "classify", off)


def watched_site(client, admin):
    with SessionLocal() as db:
        indicator = Indicator(type="domain", value="watch-demo.com")
        db.add(indicator)
        db.commit()
    url = f"/api/indicators/{indicator.id}"
    client.post(f"{url}/visit", headers=admin)
    visit_worker.wait_idle()
    assert client.post(f"{url}/watch", headers=admin).status_code == 201
    site = client.get(f"{url}/record", headers=admin).json()["visits"][0]["id"]
    body = {"decision": "modify", "website_type": "Other", "fraud_type": "Other"}
    client.post(f"/api/websites/{site}/reviews", headers=admin, json=body)
    return url, site


def check(client, admin, url):
    assert client.post(f"{url}/check", headers=admin).status_code == 202
    visit_worker.wait_idle()
    return client.get("/api/monitoring", headers=admin).json()


def test_no_change_keeps_the_review(client, admin):
    url, site = watched_site(client, admin)
    assert check(client, admin, url)["alerts"] == []
    assert client.post(f"/api/websites/{site}/notices", headers=admin).status_code == 201
    assert client.get("/api/reviews/queue", headers=admin).json()[0]["verification"] == "Verified"


def test_change_alerts_with_old_and_new_and_needs_review(client, admin):
    url, site = watched_site(client, admin)
    page["text"] = "Pay to second.demo@ybl"
    alerts = {a["change"]: a for a in check(client, admin, url)["alerts"]}
    assert alerts["Payment ID"]["old_value"] == "first.demo@ybl"
    assert alerts["Payment ID"]["new_value"] == "second.demo@ybl"
    assert "Content" in alerts
    assert client.post(f"/api/websites/{site}/notices", headers=admin).status_code == 409
    assert client.get("/api/reviews/queue", headers=admin).json()[0]["verification"] == "Pending"


def test_site_going_down_alerts_but_keeps_the_review(client, admin):
    url, site = watched_site(client, admin)
    page["failure"] = "DNS failure"
    alerts = check(client, admin, url)["alerts"]
    assert [a["change"] for a in alerts] == ["Availability"]
    assert client.post(f"/api/websites/{site}/notices", headers=admin).status_code == 201
    page["failure"] = ""  # back with the same content: only availability changes
    assert [a["change"] for a in check(client, admin, url)["alerts"]] == ["Availability"] * 2


def test_scheduler_respects_the_interval(client, admin):
    url, _ = watched_site(client, admin)
    assert scheduler.run_due() == 1  # never checked
    visit_worker.wait_idle()
    assert scheduler.run_due() == 0
    assert scheduler.run_due(datetime.now(UTC) + timedelta(hours=25)) == 1
    visit_worker.wait_idle()
    client.delete(f"{url}/watch", headers=admin)
    assert scheduler.run_due(datetime.now(UTC) + timedelta(hours=99)) == 0


def test_acknowledge(client, admin):
    url, _ = watched_site(client, admin)
    page["text"] = "changed"
    first = check(client, admin, url)
    alert = first["alerts"][0]["id"]
    client.post(f"/api/alerts/{alert}/acknowledge", headers=admin)
    after = client.get("/api/monitoring", headers=admin).json()
    assert after["open_alerts"] == first["open_alerts"] - 1
