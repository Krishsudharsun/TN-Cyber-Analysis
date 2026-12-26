import io
import json
import time

from openpyxl import Workbook

from app.services import ai_worker

MAPPING = json.dumps(
    {"complaint_id": "ID", "additional_info": "Info", "date": "", "suspect_details": ["Suspect"]}
)


def upload(client, headers, rows, name="a.csv"):
    body = "ID,Info,Suspect\n" + "".join(f'"{a}","{b}","{c}"\n' for a, b, c in rows)
    return client.post(
        "/api/uploads",
        headers=headers,
        files={"file": (name, body.encode())},
        data={"mapping": MAPPING},
    )


def test_wrong_password_refused(client):
    response = client.post("/api/login", json={"username": "admin", "password": "nope"})
    assert response.status_code == 401
    assert client.get("/api/dashboard").status_code == 401


def test_analyst_cannot_change_lists_or_users(client, admin):
    user = {"username": "officer", "password": "officer-pass", "role": "analyst"}
    assert client.post("/api/users", headers=admin, json=user).status_code == 201
    token = client.post("/api/login", json=user).json()["token"]
    analyst = {"Authorization": f"Bearer {token}"}
    entry = {"list_name": "blacklist", "type": "domain", "value": "x.com"}
    assert client.post("/api/lists", headers=analyst, json=entry).status_code == 403
    assert client.get("/api/users", headers=analyst).status_code == 403


def test_repeated_domain_is_one_record_with_both_complaints(client, admin):
    result = upload(
        client,
        admin,
        [
            ("C1", "Cheated on hxxp://bad-site[.]xyz", ""),
            ("C2", "Visited www.BAD-SITE.xyz", ""),
            ("C1", "duplicate", ""),
            ("", "no id", ""),
            ("C3", "", ""),
        ],
    ).json()
    assert (result["loaded"], result["skipped"], result["failed"]) == (2, 1, 2)
    items = client.get("/api/indicators?type=domain", headers=admin).json()["items"]
    assert len(items) == 1
    assert items[0]["complaints"] == 2
    assert items[0]["status"] == "Previously Reported"


def test_blacklist_covers_subdomains(client, admin):
    entry = {"list_name": "blacklist", "type": "domain", "value": "hxxp://Evil[.]top"}
    assert client.post("/api/lists", headers=admin, json=entry).status_code == 201
    upload(client, admin, [("C1", "went to pay.evil.top", "")])
    items = client.get("/api/indicators?type=domain", headers=admin).json()["items"]
    assert items[0]["status"] == "Blacklisted"


def test_ai_off_keeps_working_and_can_rerun(client, admin):
    assert upload(client, admin, [("C1", "site bad.com", "")]).status_code == 201
    ai_worker.wait_idle()
    item = client.get("/api/complaints", headers=admin).json()["items"][0]
    assert item["ai_status"] == "unavailable"
    assert client.post("/api/ai/rerun", headers=admin).json()["queued"] == 1


def test_bad_files_show_clear_errors(client, admin):
    for name, data in [("a.txt", b"hi"), ("a.xlsx", b"not a zip"), ("a.csv", b"")]:
        response = client.post(
            "/api/uploads/preview", headers=admin, files={"file": (name, data)}
        )
        assert response.status_code == 422, name
        assert response.json()["detail"]


def test_xlsx_and_saved_mapping(client, admin):
    book = Workbook()
    book.active.append(["ID", "Info"])
    book.active.append([10001, "Paid scam@ybl"])
    buffer = io.BytesIO()
    book.save(buffer)
    response = client.post(
        "/api/uploads",
        headers=admin,
        files={"file": ("d.xlsx", buffer.getvalue())},
        data={
            "mapping": json.dumps({"complaint_id": "ID", "additional_info": "Info"}),
            "save_as": "NCRP daily",
        },
    )
    assert response.json()["loaded"] == 1
    assert client.get("/api/mappings", headers=admin).json()[0]["name"] == "NCRP daily"


def test_thousand_rows_under_sixty_seconds(client, admin, monkeypatch):
    monkeypatch.setattr("app.config.AI_ENABLED", False)
    rows = [(f"C{i}", f"Paid user{i}@ybl on site{i % 100}.com call 9{i:09d}", "") for i in range(1000)]
    start = time.monotonic()
    assert upload(client, admin, rows).json()["loaded"] == 1000
    assert client.get("/api/dashboard", headers=admin).status_code == 200
    assert time.monotonic() - start < 60
