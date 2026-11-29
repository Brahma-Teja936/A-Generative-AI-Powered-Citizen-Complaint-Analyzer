import io
import pytest
from bson import ObjectId
from backend.app.extensions import Database, hash_password
from backend.app.services.email_service import EmailService
from backend.app.services.notification_service import NotificationService


def test_notification_strict_isolation(client, mongo_db, client_user_token):
    token_a, uid_a = client_user_token
    uid_b = f"citizen_b_{ObjectId()}"
    res_b = mongo_db.users.insert_one({
        "name": "Citizen B",
        "email": f"{uid_b}@example.com",
        "username": uid_b,
        "password_hash": hash_password("Password@123"),
        "role": "CLIENT",
        "active": True
    })
    id_b = str(res_b.inserted_id)

    NotificationService.create_notification(
        user_id=id_b,
        role="CLIENT",
        title="Private Citizen B Alert",
        message="Secret message for B only"
    )
    NotificationService.create_notification(
        user_id=uid_a,
        role="CLIENT",
        title="Private Citizen A Alert",
        message="Message for A"
    )

    res = client.get('/api/client/notifications', headers={'Authorization': f'Bearer {token_a}'})
    assert res.status_code == 200
    titles = [n["title"] for n in res.json["notifications"]]
    assert "Private Citizen A Alert" in titles
    assert "Private Citizen B Alert" not in titles

    # Citizen A clearing their notifications must NOT delete Citizen B's notifications
    clear_res = client.delete('/api/client/notifications', headers={'Authorization': f'Bearer {token_a}'})
    assert clear_res.status_code == 200
    b_notifs = NotificationService.get_user_notifications(id_b, "CLIENT")
    assert any(n["title"] == "Private Citizen B Alert" for n in b_notifs)


def test_no_plaintext_or_hash_leaked_in_admin_and_dept_apis(client, mongo_db, super_admin_token):
    admin_token, _ = super_admin_token

    dept_res = client.post('/api/admin/departments', headers={'Authorization': f'Bearer {admin_token}'}, json={
        "department_name": f"Test Dept {ObjectId()}",
        "department_email": f"dept_{ObjectId()}@civicai.gov",
        "username": f"dept_{ObjectId()}",
        "password": "DeptSecretPassword@1"
    })
    assert dept_res.status_code == 201
    assert "password_hash" not in dept_res.json
    assert "latest_password_plain" not in dept_res.json

    list_dept = client.get('/api/admin/departments', headers={'Authorization': f'Bearer {admin_token}'})
    assert list_dept.status_code == 200
    for d in list_dept.json:
        assert "password_hash" not in d
        assert "latest_password_plain" not in d

    list_adm = client.get('/api/admin/admins', headers={'Authorization': f'Bearer {admin_token}'})
    assert list_adm.status_code == 200
    for a in list_adm.json:
        assert "password_hash" not in a
        assert "latest_password_plain" not in a


def test_jwt_fails_closed_when_db_disconnected(client, super_admin_token):
    token, _ = super_admin_token
    orig_db = Database.db
    try:
        Database.db = None
        res = client.get('/api/admin/dashboard', headers={'Authorization': f'Bearer {token}'})
        assert res.status_code == 503
    finally:
        Database.db = orig_db


def test_resolved_critical_excluded_and_safe_search_and_upload(client, mongo_db, super_admin_token, client_user_token):
    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    # Invalid file extension returns 400 (not 500)
    bad_upload = client.post(
        '/api/client/complaints',
        headers={'Authorization': f'Bearer {citizen_token}'},
        data={
            "title": "Bad file test",
            "description": "Pothole on main street with dangerous edge",
            "attachments": (io.BytesIO(b"#!/bin/sh"), "exploit.sh")
        }
    )
    assert bad_upload.status_code == 400

    # Regex special chars in search do not crash MongoDB
    search_res = client.get('/api/admin/complaints?search=[invalid(regex&page=0', headers={'Authorization': f'Bearer {admin_token}'})
    assert search_res.status_code == 200
    assert search_res.json["page"] == 1

    # Submit critical complaint, resolve it, and verify it leaves critical & emergency queues
    crit_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Live 11kV wire sparking on road",
        "description": "High voltage 11kV live electrical wire snapped and sparking on flooded road.",
        "latitude": 17.40,
        "longitude": 78.48
    })
    assert crit_res.status_code == 201
    cid = crit_res.json["complaint_id"]

    res_resolve = client.post(f'/api/admin/complaints/{cid}/resolve', headers={'Authorization': f'Bearer {admin_token}'}, json={
        "resolution_description": "Power line isolated and repaired."
    })
    assert res_resolve.status_code == 200

    crit_list = client.get('/api/admin/complaints/critical', headers={'Authorization': f'Bearer {admin_token}'})
    assert cid not in [c["complaint_id"] for c in crit_list.json["items"]]

    emg_list = client.get('/api/admin/emergency', headers={'Authorization': f'Bearer {admin_token}'})
    assert cid not in [c["complaint_id"] for c in emg_list.json["incidents"]]


def test_failed_email_can_retry(mongo_db):
    cid = f"CMP-TEST-{ObjectId()}"
    mongo_db.email_logs.insert_one({
        "complaint_id": cid,
        "email_type": "RESOLUTION",
        "event_id": f"resolved_{cid}",
        "recipient": "user@example.com",
        "status": "FAILED",
        "retry_count": 0
    })

    retry_res = EmailService.send_resolution_email(
        complaint={"complaint_id": cid, "title": "Test"},
        client_email="user@example.com",
        resolution_desc="Fixed"
    )
    assert retry_res["status"] == "SENT"


def test_delete_complaint_permission_enforced(client, mongo_db, super_admin_token, client_user_token):
    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    uname = f"readonly_admin_{ObjectId()}"
    res_create = client.post('/api/admin/admins', headers={'Authorization': f'Bearer {admin_token}'}, json={
        "name": "Readonly Admin",
        "email": f"{uname}@civicai.gov",
        "username": uname,
        "password": "Password@123",
        "permissions": ["VIEW_COMPLAINTS"]
    })
    assert res_create.status_code == 201

    login_res = client.post('/api/auth/admin/login', json={"identifier": uname, "password": "Password@123"})
    assert login_res.status_code == 200
    ro_token = login_res.json["token"]

    cmp_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Streetlight broken",
        "description": "Streetlight has been dark for a week near main gate."
    })
    cid = cmp_res.json["complaint_id"]

    del_res = client.delete(f'/api/admin/complaints/{cid}', headers={'Authorization': f'Bearer {ro_token}'})
    assert del_res.status_code == 403


def test_department_insights_aggregation_and_isolation(client, mongo_db, super_admin_token, client_user_token):
    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    # Insert isolated training record that must NOT appear in department insights
    mongo_db.complaints.insert_one({
        "complaint_id": f"TRAIN-INSIGHTS-{ObjectId()}",
        "title": "Synthetic Training Leak Check",
        "department": "Roads & Infrastructure",
        "category": "Road Maintenance",
        "severity": "CRITICAL",
        "status": "SUBMITTED",
        "is_training_data": True,
        "record_type": "TRAINING"
    })

    sub_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Deep pothole on main road",
        "description": "Large dangerous pothole on main road causing traffic hazard near junction."
    })
    assert sub_res.status_code == 201
    cid = sub_res.json["complaint_id"]
    dept = sub_res.json["department"]

    res = client.get('/api/admin/department-insights', headers={'Authorization': f'Bearer {admin_token}'})
    assert res.status_code == 200
    body = res.json
    assert "departments" in body
    assert "severity_chart" in body
    assert "status_chart" in body
    assert "category_chart" in body

    all_ids = [c["complaint_id"] for d in body["departments"] for c in d["complaints"]]
    assert cid in all_ids
    assert not any(i.startswith("TRAIN-INSIGHTS-") for i in all_ids)

    dept_entry = next(d for d in body["departments"] if d["department"] == dept)
    assert dept_entry["total"] >= 1
    assert len(dept_entry["by_category"]) >= 1
    assert sum(s["value"] for s in dept_entry["by_severity"]) == dept_entry["total"]
    assert sum(s["value"] for s in dept_entry["by_status"]) == dept_entry["total"]


def test_multilingual_translation_telugu_hindi_english_and_backfill(client, mongo_db, super_admin_token, client_user_token):
    from backend.app.ai.translator import has_non_latin_script

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    # 1. Telugu title + Telugu description
    te_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "రోడ్డుపై పెద్ద గుంతలు",
        "description": "డ్రింకింగ్ వాటర్ లో మురికి నీరు కలిసి వస్తోంది ప్రజలు రోగాల బారిన పడుతున్నారు త్వరగా పరిష్కరించండి."
    })
    assert te_res.status_code == 201
    te_data = te_res.json
    assert te_data["original_language"] == "te"
    assert te_data["translation_status"] == "SUCCESS"
    assert not has_non_latin_script(te_data["translated_text_en"])
    assert not has_non_latin_script(te_data["translated_title_en"])
    assert "drinking water" in te_data["translated_text_en"].lower() or "water" in te_data["translated_text_en"].lower()

    # 2. Hindi description
    hi_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Dirty water in tap",
        "description": "नल से गंदा बदबूदार पानी आ रहा है और लोग बीमार पड़ रहे है।"
    })
    assert hi_res.status_code == 201
    hi_data = hi_res.json
    assert hi_data["original_language"] == "hi"
    assert hi_data["translation_status"] == "SUCCESS"
    assert not has_non_latin_script(hi_data["translated_text_en"])
    assert "water" in hi_data["translated_text_en"].lower()

    # 3. English complaint
    en_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Broken streetlight",
        "description": "Streetlight on main road has not been working for 5 days."
    })
    assert en_res.status_code == 201
    assert en_res.json["original_language"] == "en"
    assert en_res.json["translation_source"] == "DIRECT"

    # 4. Existing untranslated DB record auto-translated when SuperAdmin views or triggers /translate
    legacy_cid = f"CMP-LEGACY-{ObjectId()}"
    raw_te = "రోడ్డుపై పెద్ద గుంతలు పడ్డాయి వాహనాలు తిరగడం కష్టంగా ఉంది"
    mongo_db.complaints.insert_one({
        "complaint_id": legacy_cid,
        "record_type": "LIVE",
        "is_training_data": False,
        "submitted_by": "citizen_legacy",
        "title": "రోడ్డుపై గుంతలు",
        "original_text": raw_te,
        "original_language": "te",
        "translated_text_en": raw_te,
        "translation_status": "UNAVAILABLE",
        "translation_source": "NONE",
        "status": "SUBMITTED"
    })

    detail_res = client.get(f'/api/admin/complaints/{legacy_cid}', headers={'Authorization': f'Bearer {admin_token}'})
    assert detail_res.status_code == 200
    assert detail_res.json["translation_status"] == "SUCCESS"
    assert not has_non_latin_script(detail_res.json["translated_text_en"])
    assert not has_non_latin_script(detail_res.json["translated_title_en"])

    retrans_res = client.post(f'/api/admin/complaints/{legacy_cid}/translate', headers={'Authorization': f'Bearer {admin_token}'})
    assert retrans_res.status_code == 200
    assert retrans_res.json["translation_status"] == "SUCCESS"
    assert not has_non_latin_script(retrans_res.json["translated_text_en"])

    # 5. Assign Telugu complaint to department and verify department receives English translation
    dept_id_doc = mongo_db.departments.find_one({"active": True})
    dept_id = str(dept_id_doc["_id"])
    from backend.app.extensions import generate_jwt_token
    dept_token = generate_jwt_token({"sub": dept_id, "role": "DEPARTMENT", "name": dept_id_doc["department_name"]})

    assign_res = client.put(
        f'/api/admin/complaints/{legacy_cid}/assign',
        headers={'Authorization': f'Bearer {admin_token}'},
        json={"department_id": dept_id}
    )
    assert assign_res.status_code == 200

    dept_notifs = client.get('/api/department/notifications', headers={'Authorization': f'Bearer {dept_token}'})
    assert dept_notifs.status_code == 200
    assigned_notif = next((n for n in dept_notifs.json["notifications"] if n.get("complaint_id") == legacy_cid), None)
    assert assigned_notif is not None
    assert not has_non_latin_script(assigned_notif["message"])

    dept_dash = client.get('/api/department/dashboard', headers={'Authorization': f'Bearer {dept_token}'})
    assert dept_dash.status_code == 200
    dash_item = next(c for c in dept_dash.json["recent_complaints"] if c["complaint_id"] == legacy_cid)
    assert not has_non_latin_script(dash_item["translated_text_en"])
    assert not has_non_latin_script(dash_item["translated_title_en"])

    dept_detail = client.get(f'/api/department/complaints/{legacy_cid}', headers={'Authorization': f'Bearer {dept_token}'})
    assert dept_detail.status_code == 200
    assert not has_non_latin_script(dept_detail.json["complaint"]["translated_text_en"])



