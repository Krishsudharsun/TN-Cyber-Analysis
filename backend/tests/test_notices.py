import csv
import io

from docx import Document
from openpyxl import load_workbook

from app import contract
from app.db import SessionLocal
from app.models import Indicator, Website
from app.routers.notices import safe_cell
from app.services import ai_client, blacklist


def make_site(value="shop-demo.com", kind="domain"):
    with SessionLocal() as db:
        indicator = Indicator(type=kind, value=value)
        db.add(indicator)
        db.flush()
        site = Website(indicator_id=indicator.id, url=blacklist.visit_url(indicator),
                       state="done", findings={})
        db.add(site)
        db.commit()
        return indicator.id, site.id


def review(client, headers, site_id, decision="modify"):
    body = {"decision": decision, "website_type": "Fake shopping website",
            "fraud_type": "Shopping fraud", "remarks": "=HYPERLINK(1)"}
    return client.post(f"/api/websites/{site_id}/reviews", headers=headers, json=body)


def test_no_notice_until_verified(client, admin):
    _, site = make_site()
    url = f"/api/websites/{site}/notices"
    assert client.post(url, headers=admin).status_code == 409
    review(client, admin, site, "reject")
    assert client.post(url, headers=admin).status_code == 409
    review(client, admin, site)
    notice = client.post(url, headers=admin)
    assert notice.status_code == 201
    assert "Fake shopping website" in notice.json()["body"]
    assert "PLACEHOLDER" in notice.json()["body"]


def test_notice_files_are_editable_drafts(client, admin):
    _, site = make_site()
    review(client, admin, site)
    notice = client.post(f"/api/websites/{site}/notices", headers=admin).json()
    url = f"/api/notices/{notice['id']}"
    edit = {"subject": "Edited <subject>", "body": "Amount ₹500 & <b>unclosed\n" + "a" * 300}
    assert client.put(url, headers=admin, json=edit).status_code == 200
    word = client.get(f"{url}/file?format=docx", headers=admin).content
    document = Document(io.BytesIO(word))
    assert "DRAFT" in document.sections[0].header.paragraphs[0].text
    assert any("₹500" in p.text for p in document.paragraphs)
    assert client.get(f"{url}/file?format=pdf", headers=admin).content.startswith(b"%PDF")
    # A later rejection withdraws the draft.
    review(client, admin, site, "reject")
    assert client.get(f"{url}/file?format=pdf", headers=admin).status_code == 409


def test_export_is_safe_and_complete(client, admin):
    from tests.test_api import upload

    upload(client, admin, [("C1", "paid on shop-demo.com", ""), ("C2", "called me", "")])
    with SessionLocal() as db:
        indicator = db.query(Indicator).filter_by(value="shop-demo.com").one()
        site = Website(indicator_id=indicator.id, url="http://shop-demo.com", state="done")
        db.add(site)
        db.commit()
        site_id = site.id
    review(client, admin, site_id)
    text = client.get("/api/export?format=csv", headers=admin).content.decode("utf-8-sig")
    records = {r["Complaint ID"]: r for r in csv.DictReader(io.StringIO(text))}
    assert set(records) == {"C1", "C2"}
    assert records["C1"]["Human Verification"] == "Verified"
    assert records["C1"]["Reviewer Remarks"] == "'=HYPERLINK(1)"
    data = client.get("/api/export?format=xlsx", headers=admin).content
    sheet = load_workbook(io.BytesIO(data)).active
    assert sheet.max_row == 3
    assert all(cell.data_type != "f" for row in sheet.iter_rows() for cell in row)


def test_formula_prefixes():
    assert [safe_cell(v) for v in ("=1", "+91", "-2", "@a", "ok", None)] == [
        "'=1", "'+91", "'-2", "'@a", "ok", ""]


def test_social_profile_can_be_reviewed(client, admin):
    indicator, site = make_site("demo_deals", "instagram")
    with SessionLocal() as db:
        assert db.get(Website, site).url == "https://instagram.com/demo_deals"
    result = review(client, admin, site).json()
    states = {f["code"]: f["state"] for f in result["risk"]["flags"]}
    assert states["CREDENTIAL_PAGE"] == states["LOOKALIKE"] == "not_applicable"
    record = client.get(f"/api/indicators/{indicator}/record", headers=admin)
    assert record.status_code == 200
    assert client.post(f"/api/websites/{site}/notices", headers=admin).status_code == 201


def test_similar_complaints(client, admin, monkeypatch):
    from tests.test_api import upload

    upload(client, admin, [("C1", "double money scheme", ""), ("C2", "double money offer", "")])

    def similar(_text, candidates):
        return contract.SimilarResponse(
            matches=[contract.Match(id=candidates[0].id, similarity=0.9),
                     contract.Match(id="999999", similarity=1)])

    monkeypatch.setattr(ai_client, "similar", similar)
    first = client.get("/api/complaints?q=C1", headers=admin).json()["items"][0]["id"]
    found = client.get(f"/api/complaints/{first}/similar", headers=admin).json()
    assert [f["complaint_id"] for f in found] == ["C2"]
