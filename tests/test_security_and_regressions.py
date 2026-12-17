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


def test_department_workstation_endpoints_and_settings(client, mongo_db, department_token, super_admin_token, client_user_token):
    dept_token, dept_id = department_token
    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    # Verify all 7 official departments are seeded without extra default departments
    from backend.init_superadmin import DEFAULT_DEPARTMENTS
    assert len(DEFAULT_DEPARTMENTS) == 7
    depts_res = client.get('/api/admin/departments', headers={'Authorization': f'Bearer {admin_token}'})
    assert depts_res.status_code == 200
    seeded_names = {d["department_name"] for d in depts_res.json}
    for official in DEFAULT_DEPARTMENTS:
        assert official["department_name"] in seeded_names

    # Submit and assign a geocoded complaint to dept_id
    sub_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Transformer oil leakage near school",
        "description": "Electrical transformer overheating and sparking near school road.",
        "latitude": 17.42,
        "longitude": 78.45,
        "area": "Banjara Hills"
    })
    assert sub_res.status_code == 201
    cid = sub_res.json["complaint_id"]

    assign_res = client.put(
        f'/api/admin/complaints/{cid}/assign',
        headers={'Authorization': f'Bearer {admin_token}'},
        json={"department_id": dept_id}
    )
    assert assign_res.status_code == 200

    # Save department operational settings and verify persistence
    put_set = client.put('/api/department/settings', headers={'Authorization': f'Bearer {dept_token}'}, json={
        "personnel_on_duty": 24,
        "vehicles_available": 6,
        "operational_units": 12,
        "facilities": ["Substation Alpha", "Grid Hub North"],
        "email_notifications": True
    })
    assert put_set.status_code == 200
    assert put_set.json["settings"]["personnel_on_duty"] == 24

    # Dashboard returns charts, map_points, recent_activities, and saved settings
    dash = client.get('/api/department/dashboard?days=7', headers={'Authorization': f'Bearer {dept_token}'})
    assert dash.status_code == 200
    assert "charts" in dash.json
    assert "daily_trend" in dash.json["charts"]
    assert any(pt["complaint_id"] == cid for pt in dash.json["map_points"])
    assert dash.json["operational_settings"]["vehicles_available"] == 6

    # Work orders & analytics endpoints work and stay isolated to this dept
    wo = client.get('/api/department/work-orders?status=ACTIVE', headers={'Authorization': f'Bearer {dept_token}'})
    assert wo.status_code == 200
    assert any(item["complaint_id"] == cid for item in wo.json["items"])

    an = client.get('/api/department/analytics?days=30', headers={'Authorization': f'Bearer {dept_token}'})
    assert an.status_code == 200
    assert len(an.json["charts"]["daily_trend"]) == 30


def test_automatic_status_notifications_workflow_and_edge_cases(
    client, mongo_db, department_token, super_admin_token, client_user_token
):
    from backend.app.extensions import generate_jwt_token

    dept_token, dept_id = department_token
    admin_token, _ = super_admin_token
    token_a, uid_a = client_user_token

    # Create User B to verify notification privacy isolation
    uid_b_uname = f"citizen_notif_b_{ObjectId()}"
    res_b = mongo_db.users.insert_one({
        "name": "Citizen B",
        "email": f"{uid_b_uname}@example.com",
        "username": uid_b_uname,
        "password_hash": hash_password("Password@123"),
        "role": "CLIENT",
        "active": True,
    })
    uid_b = str(res_b.inserted_id)
    token_b = generate_jwt_token({"sub": uid_b, "role": "CLIENT", "name": "Citizen B"})

    # 1. User A submits complaint
    sub_res = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {token_a}'}, json={
        "title": "Park bench and grass maintenance",
        "description": "Overgrown grass and broken benches in municipal community park."
    })
    assert sub_res.status_code == 201
    cid = sub_res.json["complaint_id"]

    # 2. Officer / Admin reviews and assigns to department (status -> ASSIGNED)
    assign_res = client.put(
        f'/api/admin/complaints/{cid}/assign',
        headers={'Authorization': f'Bearer {admin_token}'},
        json={"department_id": dept_id}
    )
    assert assign_res.status_code == 200

    # 3. Officer accepts (status -> ACCEPTED); duplicate accept must NOT duplicate notification
    acc1 = client.post(f'/api/department/complaints/{cid}/accept', headers={'Authorization': f'Bearer {dept_token}'})
    acc2 = client.post(f'/api/department/complaints/{cid}/accept', headers={'Authorization': f'Bearer {dept_token}'})
    assert acc1.status_code == 200 and acc2.status_code == 200

    # 4. Officer changes status to IN_PROGRESS with work progress remarks
    prog_res = client.post(
        f'/api/department/complaints/{cid}/progress',
        headers={'Authorization': f'Bearer {dept_token}'},
        data={"status": "IN_PROGRESS", "description": "Trimming overgrown grass and repairing benches."}
    )
    assert prog_res.status_code == 201

    # 5. Same-status meaningful progress remark triggers notification; duplicate remark does NOT
    prog_same = client.post(
        f'/api/department/complaints/{cid}/progress',
        headers={'Authorization': f'Bearer {dept_token}'},
        data={"status": "IN_PROGRESS", "description": "Watering arrangements restored and benches bolted."}
    )
    prog_dup = client.post(
        f'/api/department/complaints/{cid}/progress',
        headers={'Authorization': f'Bearer {dept_token}'},
        data={"status": "IN_PROGRESS", "description": "Watering arrangements restored and benches bolted."}
    )
    assert prog_same.status_code == 201 and prog_dup.status_code == 201

    # 6. Put ON_HOLD without remarks must fail; with explanation succeeds
    hold_fail = client.put(
        f'/api/department/complaints/{cid}/status',
        headers={'Authorization': f'Bearer {dept_token}'},
        json={"status": "ON_HOLD", "remarks": ""}
    )
    assert hold_fail.status_code == 400
    hold_ok = client.put(
        f'/api/department/complaints/{cid}/status',
        headers={'Authorization': f'Bearer {dept_token}'},
        json={"status": "ON_HOLD", "remarks": "Awaiting replacement timber slats."}
    )
    assert hold_ok.status_code == 200

    # 7. Resolve complaint -> then reopen (REOPENED) -> then resolve again
    res1 = client.post(
        f'/api/department/complaints/{cid}/resolve',
        headers={'Authorization': f'Bearer {dept_token}'},
        data={"resolution_description": "All park benches repaired and lawn trimmed."}
    )
    assert res1.status_code == 200

    reopen_res = client.put(
        f'/api/admin/complaints/{cid}/status',
        headers={'Authorization': f'Bearer {admin_token}'},
        json={"status": "REOPENED", "remarks": "Citizen requested extra lighting inspection."}
    )
    assert reopen_res.status_code == 200

    # Verify User A received rich structured status notifications without duplicates
    notifs_a = client.get('/api/client/notifications', headers={'Authorization': f'Bearer {token_a}'})
    assert notifs_a.status_code == 200
    cid_notifs = [n for n in notifs_a.json["notifications"] if n.get("complaint_id") == cid]
    transitions = [(n.get("previous_status"), n.get("new_status"), n.get("remarks")) for n in cid_notifs]
    assert any(t[0] == "SUBMITTED" and t[1] == "ASSIGNED" for t in transitions)
    assert any(t[0] == "ASSIGNED" and t[1] == "ACCEPTED" for t in transitions)
    assert any(t[0] == "ACCEPTED" and t[1] == "IN_PROGRESS" for t in transitions)
    assert len([t for t in transitions if t[2] == "Watering arrangements restored and benches bolted."]) == 1
    assert any(t[1] == "ON_HOLD" and "timber" in (t[2] or "") for t in transitions)
    assert any(t[1] == "RESOLVED" for t in transitions)
    assert any(t[0] == "RESOLVED" and t[1] == "REOPENED" for t in transitions)
    assert all(n.get("user_id") == uid_a for n in cid_notifs)
    assert all(n.get("link") == f"/client/complaints/{cid}" for n in cid_notifs)

    # Verify chronological status_history on complaint details
    detail_a = client.get(f'/api/client/complaints/{cid}', headers={'Authorization': f'Bearer {token_a}'})
    assert detail_a.status_code == 200
    hist = detail_a.json["complaint"].get("status_history", [])
    assert [h["new_status"] for h in hist] == [
        "SUBMITTED", "ASSIGNED", "ACCEPTED", "IN_PROGRESS", "IN_PROGRESS", "ON_HOLD", "RESOLVED", "REOPENED"
    ]
    assert len(detail_a.json.get("progress_history", [])) >= 3

    # Verify User B cannot view or mark read User A's notifications
    notifs_b = client.get('/api/client/notifications', headers={'Authorization': f'Bearer {token_b}'})
    assert notifs_b.status_code == 200
    assert not any(n.get("complaint_id") == cid for n in notifs_b.json["notifications"])

    target_nid = cid_notifs[0]["id"]
    unauth_mark = client.put(f'/api/client/notifications/{target_nid}/read', headers={'Authorization': f'Bearer {token_b}'})
    assert unauth_mark.status_code == 404

    # User A marks all notifications as read
    mark_all = client.put('/api/client/notifications/read-all', headers={'Authorization': f'Bearer {token_a}'})
    assert mark_all.status_code == 200
    notifs_after = client.get('/api/client/notifications?unread_only=true', headers={'Authorization': f'Bearer {token_a}'})
    assert notifs_after.json["unread_count"] == 0
    assert len(notifs_after.json["notifications"]) == 0


def test_strict_two_officer_department_isolation_and_rbac(
    client, mongo_db, super_admin_token, client_user_token
):
    from backend.app.extensions import generate_jwt_token

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    # Officer A: Fire & Emergency Services | Officer B: Electricity & Power
    fire_dept = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    elec_dept = mongo_db.departments.find_one({"department_name": "Electricity & Power"})
    assert fire_dept is not None and elec_dept is not None

    fire_id = str(fire_dept["_id"])
    elec_id = str(elec_dept["_id"])
    fire_token = generate_jwt_token({"sub": fire_id, "role": "DEPARTMENT", "name": "Fire & Emergency Services"})
    elec_token = generate_jwt_token({"sub": elec_id, "role": "DEPARTMENT", "name": "Electricity & Power"})

    # Submit Fire complaint with an attachment & Electricity complaint
    sub_fire = client.post(
        '/api/client/complaints',
        headers={'Authorization': f'Bearer {citizen_token}'},
        data={
            "title": "Commercial building fire rescue",
            "description": "Heavy smoke and fire emergency on third floor needing fire rescue.",
            "attachments": (io.BytesIO(b"fake-fire-image-bytes"), "fire_scene.jpg"),
        },
    )
    assert sub_fire.status_code == 201
    fire_cid = sub_fire.json["complaint_id"]
    fire_att = sub_fire.json["attachments"][0]

    sub_elec = client.post(
        '/api/client/complaints',
        headers={'Authorization': f'Bearer {citizen_token}'},
        json={
            "title": "Main transformer arcing",
            "description": "High voltage transformer sparks and power outage in neighborhood.",
        },
    )
    assert sub_elec.status_code == 201
    elec_cid = sub_elec.json["complaint_id"]

    # Assign each complaint to its respective department
    assert client.put(
        f'/api/admin/complaints/{fire_cid}/assign',
        headers={'Authorization': f'Bearer {admin_token}'},
        json={"department_id": fire_id},
    ).status_code == 200
    assert client.put(
        f'/api/admin/complaints/{elec_cid}/assign',
        headers={'Authorization': f'Bearer {admin_token}'},
        json={"department_id": elec_id},
    ).status_code == 200

    # Officer A sees ONLY Fire complaints across dashboard, complaints, all-complaints, work-orders, analytics
    for endpoint in ['/api/department/complaints', '/api/department/all-complaints', '/api/department/work-orders?status=ALL']:
        res_a = client.get(endpoint, headers={'Authorization': f'Bearer {fire_token}'})
        assert res_a.status_code == 200
        ids_a = {item["complaint_id"] for item in res_a.json["items"]}
        assert fire_cid in ids_a
        assert elec_cid not in ids_a

        res_b = client.get(endpoint, headers={'Authorization': f'Bearer {elec_token}'})
        assert res_b.status_code == 200
        ids_b = {item["complaint_id"] for item in res_b.json["items"]}
        assert elec_cid in ids_b
        assert fire_cid not in ids_b

    dash_a = client.get('/api/department/dashboard', headers={'Authorization': f'Bearer {fire_token}'})
    dash_b = client.get('/api/department/dashboard', headers={'Authorization': f'Bearer {elec_token}'})
    assert all(c["complaint_id"] != elec_cid for c in dash_a.json["recent_complaints"])
    assert all(c["complaint_id"] != fire_cid for c in dash_b.json["recent_complaints"])

    # Parameter tampering by Officer B targeting Fire department must return 403 Forbidden
    assert client.get(
        f'/api/department/complaints?department_id={fire_id}',
        headers={'Authorization': f'Bearer {elec_token}'},
    ).status_code == 403
    assert client.get(
        '/api/department/all-complaints?department=Fire+%26+Emergency+Services',
        headers={'Authorization': f'Bearer {elec_token}'},
    ).status_code == 403
    assert client.get(
        f'/api/department/dashboard?department_id={fire_id}',
        headers={'Authorization': f'Bearer {elec_token}'},
    ).status_code == 403

    # Direct URL / complaint_id access across departments must be denied
    assert client.get(f'/api/department/complaints/{fire_cid}', headers={'Authorization': f'Bearer {elec_token}'}).status_code == 404
    assert client.get(f'/api/department/all-complaints/{fire_cid}', headers={'Authorization': f'Bearer {elec_token}'}).status_code == 403
    assert client.put(
        f'/api/department/complaints/{fire_cid}/status',
        headers={'Authorization': f'Bearer {elec_token}'},
        json={"status": "IN_PROGRESS", "remarks": "Tamper test"},
    ).status_code == 403

    # Attachment authorization: unauthenticated -> 401, Officer B -> 403, Officer A -> 200, Super Admin -> 200
    assert client.get(f'/{fire_att}').status_code == 401
    assert client.get(f'/{fire_att}', headers={'Authorization': f'Bearer {elec_token}'}).status_code == 403
    assert client.get(f'/{fire_att}', headers={'Authorization': f'Bearer {fire_token}'}).status_code == 200
    assert client.get(f'/{fire_att}', headers={'Authorization': f'Bearer {admin_token}'}).status_code == 200

    # Super Admin retains full visibility across both departments
    admin_all = client.get('/api/admin/complaints?page_size=100', headers={'Authorization': f'Bearer {admin_token}'})
    assert admin_all.status_code == 200
    admin_ids = {item["complaint_id"] for item in admin_all.json["items"]}
    assert fire_cid in admin_ids and elec_cid in admin_ids


def test_critical_and_very_high_urgency_automatic_department_routing(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    from backend.app.extensions import generate_jwt_token
    import backend.app.services.complaint_service as cs_mod

    admin_token, admin_id = super_admin_token
    citizen_token, citizen_id = client_user_token

    fire_dept = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    elec_dept = mongo_db.departments.find_one({"department_name": "Electricity & Power"})
    police_dept = mongo_db.departments.find_one({"department_name": "Public Safety & Police"})
    roads_dept = mongo_db.departments.find_one({"department_name": "Roads & Infrastructure"})
    assert fire_dept and elec_dept and police_dept and roads_dept

    fire_id = str(fire_dept["_id"])
    elec_id = str(elec_dept["_id"])
    police_id = str(police_dept["_id"])
    roads_id = str(roads_dept["_id"])

    fire_token = generate_jwt_token({"sub": fire_id, "role": "DEPARTMENT", "name": "Fire & Emergency Services"})
    elec_token = generate_jwt_token({"sub": elec_id, "role": "DEPARTMENT", "name": "Electricity & Power"})
    police_token = generate_jwt_token({"sub": police_id, "role": "DEPARTMENT", "name": "Public Safety & Police"})
    roads_token = generate_jwt_token({"sub": roads_id, "role": "DEPARTMENT", "name": "Roads & Infrastructure"})

    def _fake_pipeline(dept, urgency, priority, severity, conf=0.91, low_conf=False):
        def _run(raw_text, complaint_id=None, location=None, title=""):
            return {
                "translation": {
                    "original_text": raw_text,
                    "original_language": "en",
                    "translated_text_en": raw_text,
                    "translated_title_en": title,
                    "translation_status": "SUCCESS",
                    "translation_source": "DIRECT",
                },
                "ai_report": {
                    "complaint_category": "Civic Emergency",
                    "subcategory": "Hazard",
                    "primary_department": dept,
                    "severity": severity,
                    "priority": priority,
                    "urgency": urgency,
                    "ai_confidence": conf,
                    "per_target_confidence": {"department": conf, "severity": conf, "priority": conf},
                    "is_low_confidence": low_conf,
                    "is_critical_emergency": severity == "CRITICAL",
                    "model_version": "xgboost-v1.0",
                    "prediction_source": "TF-IDF + XGBoost",
                },
            }
        return _run

    # 1. Critical fire emergency -> Auto-assigned to Fire & Emergency Services immediately
    monkeypatch.setattr(cs_mod, "run_ai_complaint_pipeline", _fake_pipeline("Fire & Emergency Services", "CRITICAL", "CRITICAL", "CRITICAL", 0.92))
    res_fire = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Gas cylinder explosion and fire",
        "description": "Fire engulfing ground floor shop near market.",
        "address": "Banjara Hills Road 12",
    })
    assert res_fire.status_code == 201
    fire_cid = res_fire.json["complaint_id"]
    assert res_fire.json["status"] == "ASSIGNED"
    assert res_fire.json["auto_routed"] is True
    assert res_fire.json["assigned_department_id"] == fire_id
    assert res_fire.json["department"] == "Fire & Emergency Services"
    assert res_fire.json["routing_mode"] == "AI_AUTOMATIC"
    assert len(res_fire.json["assignment_history"]) == 1
    assert res_fire.json["assignment_history"][0]["assignment_type"] == "AI_AUTOMATIC"

    # Immediately visible on Fire dashboard & complaints list without waiting for Super Admin
    fire_cmps = client.get('/api/department/complaints', headers={'Authorization': f'Bearer {fire_token}'})
    assert fire_cmps.status_code == 200
    assert any(c["complaint_id"] == fire_cid for c in fire_cmps.json["items"])

    # Notifications generated for Fire officer, Super Admin, and Creator
    fire_notifs = client.get('/api/department/notifications', headers={'Authorization': f'Bearer {fire_token}'})
    assert any(n.get("complaint_id") == fire_cid for n in fire_notifs.json["notifications"])
    admin_notifs = client.get('/api/admin/notifications', headers={'Authorization': f'Bearer {admin_token}'})
    assert any(n.get("complaint_id") == fire_cid and "Auto-Routed" in (n.get("title") or "") for n in admin_notifs.json["notifications"])
    client_notifs = client.get('/api/client/notifications', headers={'Authorization': f'Bearer {citizen_token}'})
    assert any(n.get("complaint_id") == fire_cid and "Fire & Emergency Services" in (n.get("message") or "") for n in client_notifs.json["notifications"])

    # 2. Very High electricity hazard -> Auto-assigned to Electricity & Power immediately
    monkeypatch.setattr(cs_mod, "run_ai_complaint_pipeline", _fake_pipeline("Electricity & Power", "VERY HIGH", "VERY HIGH", "HIGH", 0.88))
    res_elec = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "High tension wire snapped on busy street",
        "description": "Sparking overhead conductor hanging dangerously low.",
        "address": "Ameerpet X Roads",
    })
    assert res_elec.status_code == 201
    elec_cid = res_elec.json["complaint_id"]
    assert res_elec.json["status"] == "ASSIGNED"
    assert res_elec.json["auto_routed"] is True
    assert res_elec.json["assigned_department_id"] == elec_id
    assert res_elec.json["auto_routed_urgency_tier"] == "VERY_HIGH"

    # 3. Critical public safety complaint -> Auto-assigned to Public Safety & Police immediately
    monkeypatch.setattr(cs_mod, "run_ai_complaint_pipeline", _fake_pipeline("Public Safety & Police", "IMMEDIATE", "CRITICAL", "CRITICAL", 0.90))
    res_police = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Violent mob blocking emergency hospital gate",
        "description": "Immediate police intervention needed for ambulance access.",
    })
    assert res_police.status_code == 201
    police_cid = res_police.json["complaint_id"]
    assert res_police.json["status"] == "ASSIGNED"
    assert res_police.json["assigned_department_id"] == police_id

    # 4. Super Admin can view & assess without delaying or blocking department action
    admin_list = client.get('/api/admin/complaints?page_size=50', headers={'Authorization': f'Bearer {admin_token}'})
    admin_ids = {c["complaint_id"] for c in admin_list.json["items"]}
    assert {fire_cid, elec_cid, police_cid}.issubset(admin_ids)

    # Fire officer starts work immediately (ACCEPTED -> IN_PROGRESS) before/during Super Admin assessment
    assert client.post(f'/api/department/complaints/{fire_cid}/accept', headers={'Authorization': f'Bearer {fire_token}'}).status_code == 200
    assess_res = client.put(f'/api/admin/complaints/{fire_cid}/decision', headers={'Authorization': f'Bearer {admin_token}'}, json={
        "accepted_ai": True,
        "department": "Fire & Emergency Services",
        "severity": "CRITICAL",
        "priority": "CRITICAL",
        "urgency": "CRITICAL",
        "admin_notes": "Verified fire auto-dispatch.",
    })
    assert assess_res.status_code == 200
    assert assess_res.json["status"] == "ACCEPTED"
    assert assess_res.json["admin_assessment_status"] == "CONFIRMED"

    # 5. Super Admin reassigns an incorrectly predicted complaint -> New department notified, old loses access, audit preserved
    re_res = client.put(f'/api/admin/complaints/{elec_cid}/assign', headers={'Authorization': f'Bearer {admin_token}'}, json={
        "department_id": roads_id,
        "reason": "Fallen pole damaged road median requiring civil road barrier crew first.",
    })
    assert re_res.status_code == 200
    assert re_res.json["assigned_department_id"] == roads_id
    assert re_res.json["department"] == "Roads & Infrastructure"
    assert re_res.json["predicted_department"] == "Electricity & Power"
    assert len(re_res.json["assignment_history"]) == 2
    assert re_res.json["assignment_history"][1]["assignment_type"] == "SUPER_ADMIN_REASSIGNMENT"
    assert re_res.json["assignment_history"][1]["admin_id"] == admin_id
    assert "road median" in re_res.json["assignment_history"][1]["reason"]

    roads_notifs = client.get('/api/department/notifications', headers={'Authorization': f'Bearer {roads_token}'})
    assert any(n.get("complaint_id") == elec_cid for n in roads_notifs.json["notifications"])
    assert client.get(f'/api/department/complaints/{elec_cid}', headers={'Authorization': f'Bearer {elec_token}'}).status_code == 404
    assert client.get(f'/api/department/complaints/{elec_cid}', headers={'Authorization': f'Bearer {roads_token}'}).status_code == 200

    # 6. Medium urgency complaint -> Follows existing manual Super Admin assignment workflow
    monkeypatch.setattr(cs_mod, "run_ai_complaint_pipeline", _fake_pipeline("Roads & Infrastructure", "MEDIUM", "MEDIUM", "MEDIUM", 0.94))
    res_med = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Minor pothole on residential lane",
        "description": "Small pothole near corner house.",
    })
    assert res_med.status_code == 201
    assert res_med.json["status"] == "SUBMITTED"
    assert res_med.json["assigned_department_id"] is None
    assert res_med.json["auto_routed"] is False
    assert res_med.json["routing_mode"] == "SUPER_ADMIN_REVIEW"

    # 7. Critical urgency but low AI confidence / invalid department -> Goes to dedicated Emergency Review queue instead of misrouting
    monkeypatch.setattr(cs_mod, "run_ai_complaint_pipeline", _fake_pipeline("Fire & Emergency Services", "CRITICAL", "CRITICAL", "CRITICAL", 0.42, low_conf=True))
    res_lowconf = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Ambiguous urgent alert",
        "description": "Something dangerous happened near junction.",
    })
    assert res_lowconf.status_code == 201
    assert res_lowconf.json["status"] == "EMERGENCY_REVIEW"
    assert res_lowconf.json["emergency_review_required"] is True
    assert res_lowconf.json["assigned_department_id"] is None
    assert res_lowconf.json["auto_routed"] is False

    monkeypatch.setattr(cs_mod, "run_ai_complaint_pipeline", _fake_pipeline("NonExistent Department", "CRITICAL", "CRITICAL", "CRITICAL", 0.95, low_conf=False))
    res_invalid = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "Unknown department critical case",
        "description": "Critical issue with unrecognized department label.",
    })
    assert res_invalid.status_code == 201
    assert res_invalid.json["status"] == "EMERGENCY_REVIEW"
    assert res_invalid.json["emergency_review_required"] is True
    assert res_invalid.json["assigned_department_id"] is None
    assert res_invalid.json["auto_routed"] is False


def test_critical_handover_responsibility_retention_and_safe_transfer(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    import datetime
    from backend.app.extensions import generate_jwt_token
    import backend.app.services.complaint_service as cs_mod
    from backend.app.services.handover_service import HandoverService

    admin_token, admin_id = super_admin_token
    citizen_token, _ = client_user_token

    fire_dept = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    elec_dept = mongo_db.departments.find_one({"department_name": "Electricity & Power"})
    police_dept = mongo_db.departments.find_one({"department_name": "Public Safety & Police"})
    assert fire_dept and elec_dept and police_dept

    fire_id = str(fire_dept["_id"])
    elec_id = str(elec_dept["_id"])
    police_id = str(police_dept["_id"])

    fire_token = generate_jwt_token({"sub": fire_id, "role": "DEPARTMENT", "name": "Fire & Emergency Services"})
    elec_token = generate_jwt_token({"sub": elec_id, "role": "DEPARTMENT", "name": "Electricity & Power"})
    police_token = generate_jwt_token({"sub": police_id, "role": "DEPARTMENT", "name": "Public Safety & Police"})

    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        lambda raw_text, complaint_id=None, location=None, title="": {
            "translation": {
                "original_text": raw_text,
                "original_language": "en",
                "translated_text_en": raw_text,
                "translated_title_en": title,
                "translation_status": "SUCCESS",
                "translation_source": "DIRECT",
            },
            "ai_report": {
                "complaint_category": "Power Infrastructure",
                "subcategory": "Transformer Fire",
                "primary_department": "Fire & Emergency Services",
                "severity": "CRITICAL",
                "priority": "CRITICAL",
                "urgency": "CRITICAL",
                "ai_confidence": 0.91,
                "per_target_confidence": {"department": 0.91, "severity": 0.91, "priority": 0.91},
                "is_low_confidence": False,
                "is_critical_emergency": True,
                "model_version": "xgboost-v1.0",
                "prediction_source": "TF-IDF + XGBoost",
            },
        },
    )

    # 1. Critical complaint submitted -> initially assigned to Fire & Emergency Services
    sub = client.post('/api/client/complaints', headers={'Authorization': f'Bearer {citizen_token}'}, json={
        "title": "High-voltage feeder short circuit arcing",
        "description": "Feeder box sparking and blackout on main avenue.",
        "address": "Secunderabad Station Road",
    })
    assert sub.status_code == 201
    cid = sub.json["complaint_id"]
    assert sub.json["assigned_department_id"] == fire_id

    # Fire officer immediately re-routes to Electricity & Power without waiting for Super Admin approval
    ho_res = client.post(f'/api/department/complaints/{cid}/reroute', headers={'Authorization': f'Bearer {fire_token}'}, json={
        "target_department_id": elec_id,
        "reason": "Electrical substation isolation required before fire containment.",
    })
    assert ho_res.status_code == 200
    assert ho_res.json["handover_status"] == "Transfer Pending Acknowledgement"
    assert ho_res.json["urgency"] == "CRITICAL"

    # 2 & 6 & 7. Before acknowledgement: Fire MUST retain active responsibility, complaint is NEVER unassigned,
    # Electricity can view pending handover details but CANNOT accept/progress/resolve before acknowledging,
    # duplicate active transfer is blocked (409), and 3rd dept (Police) cannot acknowledge (403).
    assert ho_res.json["assigned_department_id"] == fire_id
    assert ho_res.json["department"] == "Fire & Emergency Services"

    # Duplicate active handover must be rejected
    dup_ho = client.post(f'/api/department/complaints/{cid}/reroute', headers={'Authorization': f'Bearer {fire_token}'}, json={
        "target_department_id": police_id,
        "reason": "Conflicting transfer attempt",
    })
    assert dup_ho.status_code == 409

    # Receiving dept sees notification & pending detail view, but viewing does NOT transfer responsibility
    elec_notifs = client.get('/api/department/notifications', headers={'Authorization': f'Bearer {elec_token}'})
    assert any(n.get("complaint_id") == cid and "Handover" in (n.get("title") or "") for n in elec_notifs.json["notifications"])
    elec_detail = client.get(f'/api/department/complaints/{cid}', headers={'Authorization': f'Bearer {elec_token}'})
    assert elec_detail.status_code == 200
    assert elec_detail.json["complaint"]["handover_viewer_role"] == "RECEIVING_PENDING"
    assert elec_detail.json["complaint"]["assigned_department_id"] == fire_id

    # Receiving dept cannot execute normal work order actions until explicitly acknowledging
    assert client.post(f'/api/department/complaints/{cid}/accept', headers={'Authorization': f'Bearer {elec_token}'}).status_code == 403
    assert client.put(
        f'/api/department/complaints/{cid}/status',
        headers={'Authorization': f'Bearer {elec_token}'},
        json={"status": "IN_PROGRESS", "remarks": "Premature action"},
    ).status_code == 403

    # Unauthorized 3rd department cannot acknowledge or reject
    assert client.post(f'/api/department/complaints/{cid}/handover/acknowledge', headers={'Authorization': f'Bearer {police_token}'}).status_code == 403

    # Fire still has full emergency authority & active workload visibility while pending
    fire_list = client.get('/api/department/complaints', headers={'Authorization': f'Bearer {fire_token}'})
    assert any(c["complaint_id"] == cid for c in fire_list.json["items"])
    assert client.post(
        f'/api/department/complaints/{cid}/progress',
        headers={'Authorization': f'Bearer {fire_token}'},
        data={"status": "IN_PROGRESS", "description": "Perimeter cordoned by Fire team while awaiting Electricity crew."},
    ).status_code == 201

    # 5. Acknowledgement deadline expires -> automatically escalates to Acknowledgement Overdue,
    # Super Admin + Fire receive alerts, and Fire STILL retains responsibility!
    mongo_db.complaints.update_one(
        {"complaint_id": cid},
        {"$set": {"pending_handover.deadline_at": datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)}},
    )
    escalated = HandoverService.check_and_escalate_overdue_handovers()
    assert cid in escalated
    after_overdue = mongo_db.complaints.find_one({"complaint_id": cid})
    assert after_overdue["handover_status"] == "Acknowledgement Overdue"
    assert after_overdue["assigned_department_id"] == fire_id

    admin_notifs = client.get('/api/admin/notifications', headers={'Authorization': f'Bearer {admin_token}'})
    assert any(n.get("complaint_id") == cid and "Acknowledgement Overdue" in (n.get("title") or "") for n in admin_notifs.json["notifications"])

    # 4. Electricity selects Unable to Accept (reject) -> rejection reason required, Fire STILL retains responsibility,
    # Super Admin alerted with Reassignment Required
    bad_reject = client.post(f'/api/department/complaints/{cid}/handover/reject', headers={'Authorization': f'Bearer {elec_token}'}, json={"reason": ""})
    assert bad_reject.status_code == 400

    rej_res = client.post(f'/api/department/complaints/{cid}/handover/reject', headers={'Authorization': f'Bearer {elec_token}'}, json={
        "reason": "Private industrial sub-station feeder; civil traffic cordon needed first.",
    })
    assert rej_res.status_code == 200
    assert rej_res.json["handover_status"] == "Reassignment Required"
    assert rej_res.json["assigned_department_id"] == fire_id
    assert rej_res.json["department"] == "Fire & Emergency Services"

    admin_notifs2 = client.get('/api/admin/notifications', headers={'Authorization': f'Bearer {admin_token}'})
    assert any(n.get("complaint_id") == cid and "Rejected" in (n.get("title") or "") for n in admin_notifs2.json["notifications"])

    # 3. Fire initiates new handover to Police (or Electricity after clearance) and Police explicitly Acknowledges & Accepts ->
    # Responsibility transfers cleanly, Fire removed from active queue (retains read-only history via /all-complaints/<id>)
    ho2 = client.post(f'/api/department/complaints/{cid}/reroute', headers={'Authorization': f'Bearer {fire_token}'}, json={
        "target_department_id": police_id,
        "reason": "Traffic cordon and hazardous substation perimeter control required by Police.",
    })
    assert ho2.status_code == 200
    assert ho2.json["handover_status"] == "Transfer Pending Acknowledgement"
    assert ho2.json["assigned_department_id"] == fire_id

    ack_res = client.post(f'/api/department/complaints/{cid}/handover/acknowledge', headers={'Authorization': f'Bearer {police_token}'})
    assert ack_res.status_code == 200
    assert ack_res.json["handover_status"] == "Transfer Completed"
    assert ack_res.json["assigned_department_id"] == police_id
    assert ack_res.json["department"] == "Public Safety & Police"

    # Duplicate acknowledge on already-completed handover must conflict cleanly (409 or 400)
    dup_ack = client.post(f'/api/department/complaints/{cid}/handover/acknowledge', headers={'Authorization': f'Bearer {police_token}'})
    assert dup_ack.status_code in (400, 409)

    # Fire no longer has active responsibility, but retains historical read-only access
    fire_list_after = client.get('/api/department/complaints', headers={'Authorization': f'Bearer {fire_token}'})
    assert all(c["complaint_id"] != cid for c in fire_list_after.json["items"])
    assert client.post(f'/api/department/complaints/{cid}/accept', headers={'Authorization': f'Bearer {fire_token}'}).status_code == 403
    assert client.get(f'/api/department/all-complaints/{cid}', headers={'Authorization': f'Bearer {fire_token}'}).status_code == 200

    # Police now owns active complaint and can accept/resolve it
    assert client.post(f'/api/department/complaints/{cid}/accept', headers={'Authorization': f'Bearer {police_token}'}).status_code == 200

    # 8. Verify complete append-only audit trail in handover_history and audit_logs
    events = [h["event"] for h in ack_res.json["handover_history"]]
    assert events == [
        "REROUTE_INITIATED",
        "ACKNOWLEDGEMENT_OVERDUE_ESCALATED",
        "HANDOVER_REJECTED",
        "REASSIGNMENT_REQUIRED",
        "REROUTE_INITIATED",
        "HANDOVER_ACKNOWLEDGED",
        "TRANSFER_COMPLETED",
    ]
    audit_actions = [a["action"] for a in mongo_db.audit_logs.find({"target_id": cid})]
    assert "CRITICAL_HANDOVER_INITIATED" in audit_actions
    assert "CRITICAL_HANDOVER_ESCALATED" in audit_actions
    assert "CRITICAL_HANDOVER_REJECTED" in audit_actions
    assert "CRITICAL_HANDOVER_COMPLETED" in audit_actions


def test_department_password_recovery_workflow_and_security(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    import re
    from backend.app.services.email_service import EmailService
    from backend.app.extensions import verify_password, generate_jwt_token, hash_password

    sa_token, sa_id = super_admin_token
    citizen_token, _ = client_user_token

    # Create a standard ADMIN account to verify SUPER_ADMIN-only recovery isolation
    reg_admin_res = mongo_db.users.insert_one({
        "name": "Regular Admin",
        "email": "reg_admin_recovery_test@civicai.gov",
        "username": "reg_admin_recovery_test",
        "role": "ADMIN",
        "permissions": ["MANAGE_COMPLAINTS", "VIEW_ANALYTICS"],
        "password_hash": hash_password("AdminPass123"),
        "active": True,
    })
    reg_admin_token = generate_jwt_token({
        "sub": str(reg_admin_res.inserted_id),
        "role": "ADMIN",
        "email": "reg_admin_recovery_test@civicai.gov",
    })

    sent_emails = []
    fail_next_temp_email = {"flag": False}

    def _fake_send_email(complaint_id, email_type, event_id, recipient, subject, body_text, html_content=None):
        if email_type == "RECOVERY_TEMP_PASSWORD" and fail_next_temp_email["flag"]:
            fail_next_temp_email["flag"] = False
            return {"status": "FAILED", "recipient": recipient, "error": "Simulated SMTP outage"}
        sent_emails.append({
            "complaint_id": complaint_id,
            "email_type": email_type,
            "event_id": event_id,
            "recipient": recipient,
            "subject": subject,
            "body_text": body_text,
        })
        return {"status": "SENT", "recipient": recipient}

    monkeypatch.setattr(EmailService, "send_idempotent_email", staticmethod(_fake_send_email))

    # Clear any prior rate limit entries for clean run
    mongo_db.recovery_rate_limits.delete_many({})
    mongo_db.password_recovery_requests.delete_many({})

    # 1. Public unknown email returns same generic 202 (no account enumeration)
    unk_res = client.post("/api/auth/department/forgot-password", json={
        "email": "nonexistent@civicai.gov",
        "message": "Forgot password for unknown test department.",
    })
    assert unk_res.status_code == 202
    generic_msg = unk_res.json["message"]
    assert mongo_db.password_recovery_requests.count_documents({}) == 0

    # Test ALL 7 departments exist and pick Water Supply & Sewerage for deep security flow
    seven_departments = [
        "Fire & Emergency Services",
        "Electricity & Power",
        "Public Safety & Police",
        "Roads & Infrastructure",
        "Water Supply & Sewerage",
        "Public Health & Sanitation",
        "Town Planning & Parks",
    ]

    for dept_name in seven_departments:
        dept = mongo_db.departments.find_one({"department_name": dept_name})
        assert dept is not None, f"Missing department {dept_name}"

        # Clear rate limit per department loop so loop tests all 7 departments cleanly
        mongo_db.recovery_rate_limits.delete_many({})

        # Capture pre-reset active department session token
        from backend.app.extensions import generate_jwt_token
        pre_reset_token = generate_jwt_token({
            "sub": str(dept["_id"]),
            "role": "DEPARTMENT",
            "name": dept["department_name"],
            "email": dept["department_email"],
            "tv": int(dept.get("token_version", 0)),
        })
        assert client.get(
            "/api/department/dashboard",
            headers={"Authorization": f"Bearer {pre_reset_token}"},
        ).status_code == 200

        # Submit forgot-password request
        sub_res = client.post("/api/auth/department/forgot-password", json={
            "email": dept["department_email"],
            "message": f"Department officer shift change for {dept_name} needs reset.",
        })
        assert sub_res.status_code == 202
        assert sub_res.json["message"] == generic_msg

        # Non-SuperAdmin roles MUST be blocked from recovery admin endpoints
        assert client.get("/api/admin/password-recovery", headers={"Authorization": f"Bearer {reg_admin_token}"}).status_code == 403
        assert client.get("/api/admin/password-recovery", headers={"Authorization": f"Bearer {citizen_token}"}).status_code == 403
        assert client.get("/api/admin/password-recovery", headers={"Authorization": f"Bearer {pre_reset_token}"}).status_code == 403

        # Super Admin views request list & Super Admin received notification
        list_res = client.get("/api/admin/password-recovery?status=Pending+Verification", headers={"Authorization": f"Bearer {sa_token}"})
        assert list_res.status_code == 200
        matching = [r for r in list_res.json["requests"] if r["department_email"] == dept["department_email"]]
        assert len(matching) == 1
        req_id = matching[0]["request_id"]

        sa_notifs = client.get("/api/admin/notifications", headers={"Authorization": f"Bearer {sa_token}"})
        assert any(n.get("request_id") == req_id for n in sa_notifs.json["notifications"])

        # Unverified request CANNOT trigger reset
        unverified_reset = client.post(
            f"/api/admin/password-recovery/{req_id}/reset-password",
            headers={"Authorization": f"Bearer {sa_token}"},
        )
        assert unverified_reset.status_code == 403

        # Step A: Start Review & dispatch 8-char verification code strictly to DB email
        rev_res = client.post(
            f"/api/admin/password-recovery/{req_id}/review",
            headers={"Authorization": f"Bearer {sa_token}"},
        )
        assert rev_res.status_code == 200
        assert rev_res.json["request"]["status"] == "Under Review"
        code_emails = [
            e for e in sent_emails
            if e["complaint_id"] == req_id and e["email_type"] == "RECOVERY_VERIFICATION_CODE"
        ]
        assert len(code_emails) == 1
        assert code_emails[0]["recipient"] == dept["department_email"]
        m_code = re.search(r"Verification Code:\s*([A-Z0-9]{8})", code_emails[0]["body_text"])
        assert m_code is not None
        verif_code = m_code.group(1)

        # Ensure plaintext verification code is NOT stored in DB doc or API response
        raw_req_doc = mongo_db.password_recovery_requests.find_one({"request_id": req_id})
        assert verif_code not in str(raw_req_doc)
        assert verif_code not in str(rev_res.json)

        # Wrong code / username fails verification
        bad_verif = client.post(
            f"/api/admin/password-recovery/{req_id}/verify",
            headers={"Authorization": f"Bearer {sa_token}"},
            json={
                "verified_email": dept["department_email"],
                "verified_username": dept["username"],
                "verification_code": "WRONGCOD",
            },
        )
        assert bad_verif.status_code == 400

        # Valid multi-factor verification succeeds
        ok_verif = client.post(
            f"/api/admin/password-recovery/{req_id}/verify",
            headers={"Authorization": f"Bearer {sa_token}"},
            json={
                "verified_email": dept["department_email"],
                "verified_username": dept["username"],
                "verification_code": verif_code,
                "verification_notes": "Confirmed via registered hotline & email code.",
            },
        )
        assert ok_verif.status_code == 200
        assert ok_verif.json["request"]["status"] == "Verified"

        # Simulate SMTP failure once on the first department to verify Retry Email flow
        if dept_name == "Fire & Emergency Services":
            fail_next_temp_email["flag"] = True

        reset_res = client.post(
            f"/api/admin/password-recovery/{req_id}/reset-password",
            headers={"Authorization": f"Bearer {sa_token}"},
        )
        assert reset_res.status_code == 200
        assert reset_res.json["request"]["status"] == "Password Reset Completed"

        if dept_name == "Fire & Emergency Services":
            assert reset_res.json["email_delivery_status"] == "FAILED"
            retry_res = client.post(
                f"/api/admin/password-recovery/{req_id}/retry-email",
                headers={"Authorization": f"Bearer {sa_token}"},
            )
            assert retry_res.status_code == 200
            assert retry_res.json["email_delivery_status"] == "SENT"
            # Duplicate retry after SENT must be rejected
            assert client.post(
                f"/api/admin/password-recovery/{req_id}/retry-email",
                headers={"Authorization": f"Bearer {sa_token}"},
            ).status_code == 409

        # Duplicate reset after completion must be rejected
        assert client.post(
            f"/api/admin/password-recovery/{req_id}/reset-password",
            headers={"Authorization": f"Bearer {sa_token}"},
        ).status_code == 403

        # Extract latest temporary password delivered strictly to registered email
        temp_emails = [
            e for e in sent_emails
            if e["complaint_id"] == req_id and e["email_type"] == "RECOVERY_TEMP_PASSWORD"
        ]
        assert len(temp_emails) >= 1
        last_temp_email = temp_emails[-1]
        assert last_temp_email["recipient"] == dept["department_email"]
        m_pw = re.search(r"Temporary Password:\s*(\S+)", last_temp_email["body_text"])
        assert m_pw is not None
        temp_pw = m_pw.group(1)

        # Plaintext temp password must NOT appear in DB, audit logs, or API responses
        updated_dept = mongo_db.departments.find_one({"_id": dept["_id"]})
        assert "latest_password_plain" not in updated_dept
        assert temp_pw not in str(updated_dept)
        assert temp_pw not in str(reset_res.json)
        assert verify_password(temp_pw, updated_dept["password_hash"])

        # Old pre-reset JWT session MUST be invalidated immediately (401)
        assert client.get(
            "/api/department/dashboard",
            headers={"Authorization": f"Bearer {pre_reset_token}"},
        ).status_code == 401

        # Old department password MUST fail login
        assert client.post("/api/auth/department/login", json={
            "identifier": dept["department_email"],
            "password": f"WrongOld_{dept['username']}",
        }).status_code == 401

        # Department logs in with temporary password -> must_change_password=True
        login_res = client.post("/api/auth/department/login", json={
            "identifier": dept["department_email"],
            "password": temp_pw,
        })
        assert login_res.status_code == 200
        assert login_res.json["user"]["must_change_password"] is True
        temp_jwt = login_res.json["token"]

        # Dashboard and department operations MUST remain blocked (403) until permanent change
        assert client.get("/api/department/dashboard", headers={"Authorization": f"Bearer {temp_jwt}"}).status_code == 403
        assert client.get("/api/department/complaints", headers={"Authorization": f"Bearer {temp_jwt}"}).status_code == 403

        # Cannot reuse temp password or use weak password
        assert client.post("/api/auth/change-password", headers={"Authorization": f"Bearer {temp_jwt}"}, json={
            "current_password": temp_pw,
            "new_password": temp_pw,
        }).status_code == 400
        assert client.post("/api/auth/change-password", headers={"Authorization": f"Bearer {temp_jwt}"}, json={
            "current_password": temp_pw,
            "new_password": "weak",
        }).status_code == 400

        # Change to strong permanent password -> clears must_change_password, issues fresh JWT
        perm_pw = f"CivicPerm#{dept['username']}2026"
        chg_res = client.post("/api/auth/change-password", headers={"Authorization": f"Bearer {temp_jwt}"}, json={
            "current_password": temp_pw,
            "new_password": perm_pw,
        })
        assert chg_res.status_code == 200
        assert chg_res.json["user"]["must_change_password"] is False
        perm_jwt = chg_res.json["token"]

        # Temp JWT invalidated by token_version bump; temp password no longer logs in
        assert client.get("/api/department/dashboard", headers={"Authorization": f"Bearer {temp_jwt}"}).status_code == 401
        assert client.post("/api/auth/department/login", json={
            "identifier": dept["department_email"],
            "password": temp_pw,
        }).status_code == 401

        # New permanent JWT accesses department dashboard cleanly; new permanent password logs in cleanly
        assert client.get("/api/department/dashboard", headers={"Authorization": f"Bearer {perm_jwt}"}).status_code == 200
        perm_login = client.post("/api/auth/department/login", json={
            "identifier": dept["department_email"],
            "password": perm_pw,
        })
        assert perm_login.status_code == 200
        assert perm_login.json["user"]["must_change_password"] is False

        # Audit trail check on request
        detail_after = client.get(f"/api/admin/password-recovery/{req_id}", headers={"Authorization": f"Bearer {sa_token}"})
        assert detail_after.status_code == 200
        events = [e["event"] for e in detail_after.json["request"]["audit_trail"]]
        assert "REQUEST_SUBMITTED" in events
        assert "UNDER_REVIEW_CODE_ISSUED" in events
        assert "VERIFICATION_FAILED" in events
        assert "VERIFICATION_SUCCEEDED" in events
        assert "PASSWORD_RESET_COMPLETED" in events
        assert "DEPARTMENT_PASSWORD_CHANGE_COMPLETED" in events
        assert detail_after.json["request"]["password_changed_at"] is not None

    # Rejected request scenario + rate limit test
    fire_dept = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    mongo_db.recovery_rate_limits.delete_many({})
    rej_sub = client.post("/api/auth/department/forgot-password", json={
        "email": fire_dept["department_email"],
        "message": "Suspicious duplicate reset test submission.",
    })
    assert rej_sub.status_code == 202
    fire_reqs = client.get("/api/admin/password-recovery?status=Pending+Verification", headers={"Authorization": f"Bearer {sa_token}"}).json["requests"]
    rej_req_id = next(r["request_id"] for r in fire_reqs if r["department_email"] == fire_dept["department_email"])

    # Reject requires reason >= 5 chars
    assert client.post(f"/api/admin/password-recovery/{rej_req_id}/reject", headers={"Authorization": f"Bearer {sa_token}"}, json={"reason": "no"}).status_code == 400
    rej_ok = client.post(
        f"/api/admin/password-recovery/{rej_req_id}/reject",
        headers={"Authorization": f"Bearer {sa_token}"},
        json={"reason": "Unrecognized request outside scheduled shift handover."},
    )
    assert rej_ok.status_code == 200
    assert rej_ok.json["request"]["status"] == "Rejected"
    # Rejected request cannot reset password
    assert client.post(f"/api/admin/password-recovery/{rej_req_id}/reset-password", headers={"Authorization": f"Bearer {sa_token}"}).status_code == 403

    # Rate limit enforcement (RECOVERY_RATE_LIMIT_MAX = 5)
    mongo_db.recovery_rate_limits.delete_many({})
    for _ in range(5):
        r = client.post("/api/auth/department/forgot-password", json={
            "email": "ratelimit@civicai.gov",
            "message": "Testing rate limiting enforcement on forgot password.",
        })
        assert r.status_code == 202
    limited = client.post("/api/auth/department/forgot-password", json={
        "email": "ratelimit@civicai.gov",
        "message": "Sixth attempt should be rate limited.",
    })
    assert limited.status_code == 429









