import cv2

from app import contract
from app.db import SessionLocal
from app.models import Indicator, Website
from app.services import ai_client, assess, payments, rules

PAGE = "Double your money. Pay to payee.demo@ybl by UPI, or send USDT."


def make_site(monkeypatch, ai=True, text=PAGE):
    def classify(**_):
        if not ai:
            raise ai_client.AIUnavailable("off")
        return contract.ClassifyResponse(
            website_type="Fake investment/trading website", fraud_type="Investment fraud",
            confidence=0.8, red_flags=[], reasons=["test"],
            model=contract.ModelInfo(name="m", version="1"))

    monkeypatch.setattr(ai_client, "classify", classify)
    with SessionLocal() as db:
        indicator = Indicator(type="domain", value="shop-demo.com")
        db.add(indicator)
        db.flush()
        site = Website(
            indicator_id=indicator.id, url="http://shop-demo.com", state="done",
            final_url="http://shop-demo.com/", page_text=text,
            findings={"forms": ["Login form"], "claims": ["Double your money"]})
        db.add(site)
        db.commit()
        site_id = site.id
    assess.assess(site_id)
    return f"/api/websites/{site_id}"


def flags(result):
    return {f["code"]: f["state"] for f in result["risk"]["flags"]}


def test_score_can_be_traced(client, admin, monkeypatch):
    url = make_site(monkeypatch)
    result = client.get(f"{url}/assessment", headers=admin).json()
    risk = result["risk"]
    found = sum(f["weight"] for f in risk["flags"] if f["state"] == "found")
    applicable = sum(f["weight"] for f in risk["flags"] if f["state"] != "not_applicable")
    assert risk["percentage"] == round(100 * found / applicable, 1)
    assert flags(result)["CREDENTIAL_PAGE"] == "found"
    assert flags(result)["PERSONAL_UPI"] == "found"
    assert flags(result)["CRYPTO_PAYMENT"] == "found"
    assert flags(result)["YOUNG_DOMAIN"] == "not_applicable"
    assert all(f["reason"] for f in risk["flags"])
    assert (risk["anonymous"], risk["suspicious"]) == ("Yes", "Yes")
    assert risk["unauthorised_gateway"] == "No"
    assert result["verification"] == "Pending"


def test_changing_a_weight_rescores_with_a_new_version(client, admin, monkeypatch):
    url = make_site(monkeypatch)
    before = client.get(f"{url}/assessment", headers=admin).json()["risk"]
    config = client.get("/api/rules", headers=admin).json()
    next(r for r in config["rules"] if r["code"] == "CREDENTIAL_PAGE")["weight"] = 90
    assert client.put("/api/rules", headers=admin, json=config).status_code == 200
    after = client.get(f"{url}/assessment", headers=admin).json()["risk"]
    assert after["rule_version"] == before["rule_version"] + 1
    assert after["percentage"] > before["percentage"]


def test_officer_review_keeps_both_values(client, admin, monkeypatch):
    url = make_site(monkeypatch)
    body = {"decision": "modify", "website_type": "Fake shopping website",
            "fraud_type": "Shopping fraud", "recommended_action": "Notice",
            "flags": {"CRYPTO_PAYMENT": False, "YOUNG_DOMAIN": True}}
    result = client.post(f"{url}/reviews", headers=admin, json=body).json()
    assert result["verification"] == "Verified"
    assert result["ai"]["website_type"] == "Fake investment/trading website"
    assert result["reviews"][0]["website_type"] == "Fake shopping website"
    assert flags(result)["CRYPTO_PAYMENT"] == "not_found"
    assert flags(result)["YOUNG_DOMAIN"] == "found"


def test_review_rules(client, admin, monkeypatch):
    url = make_site(monkeypatch, ai=False)
    assert client.get(f"{url}/assessment", headers=admin).json()["ai"]["status"] == "unavailable"
    for body in (
        {"decision": "accept"},
        {"decision": "reject", "recommended_action": "Block"},
        {"decision": "modify"},
        {"decision": "further", "flags": {"NOPE": True}},
    ):
        assert client.post(f"{url}/reviews", headers=admin, json=body).status_code == 422, body


def test_only_admin_changes_rules(client, admin):
    user = {"username": "officer", "password": "officer-pass", "role": "analyst"}
    client.post("/api/users", headers=admin, json=user)
    token = client.post("/api/login", json=user).json()["token"]
    analyst = {"Authorization": f"Bearer {token}"}
    config = client.get("/api/rules", headers=analyst).json()
    assert client.put("/api/rules", headers=analyst, json=config).status_code == 403


def test_officer_evidence_is_checked(client, admin, monkeypatch):
    url = make_site(monkeypatch)
    bad = client.post(f"{url}/evidence", headers=admin, files={"file": ("a.exe", b"MZ")})
    fake = client.post(f"{url}/evidence", headers=admin, files={"file": ("a.png", b"<html>")})
    good = client.post(f"{url}/evidence", headers=admin, files={"file": ("note.txt", b"seen")})
    assert (bad.status_code, fake.status_code, good.status_code) == (422, 422, 201)


def test_upi_qr_code_is_read_from_a_screenshot():
    code = cv2.QRCodeEncoder.create().encode("upi://pay?pa=qr.demo@ybl&pn=Demo")
    code = cv2.resize(code, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    page = cv2.copyMakeBorder(code, 100, 100, 200, 200, cv2.BORDER_CONSTANT, value=255)
    png = cv2.imencode(".png", page)[1].tobytes()
    codes = payments.read_qr_codes(png)
    assert codes and codes[0][1].startswith(b"\x89PNG")
    found = payments.detect("", [], [codes[0][0]])
    assert (found[0]["mode"], found[0]["identifier"]) == ("UPI QR", "qr.demo@ybl")


def test_gateway_links_and_levels():
    found = payments.detect("", ["https://checkout.razorpay.com/v1/checkout.js",
                                 "https://notrazorpay.com/x"], [])
    assert [f["gateway_domain"] for f in found] == ["razorpay.com"]
    levels = rules.DEFAULTS["levels"]
    assert [rules.level(p, levels) for p in (None, 24.9, 25, 50, 75)] == [
        "Unknown", "Low", "Medium", "High", "Critical"]
