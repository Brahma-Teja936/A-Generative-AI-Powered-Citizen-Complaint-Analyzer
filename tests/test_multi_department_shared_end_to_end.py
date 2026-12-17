import io
import pytest
from backend.app.extensions import generate_jwt_token


def _make_dept_token(dept_doc):
    return generate_jwt_token({
        "sub": str(dept_doc["_id"]),
        "role": "DEPARTMENT",
        "name": dept_doc["department_name"],
        "email": dept_doc["department_email"],
        "tv": int(dept_doc.get("token_version", 0)),
    })


def test_a_real_ai_automatic_critical_shared_residential_fire(
    client, mongo_db, super_admin_token, client_user_token
):
    """
    Test A – Automatic Critical Shared Assignment (Real AI Pipeline, No Mock):
    Residential building fire spreading rapidly with trapped people and surrounding residents in danger.
    """
    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    fire = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    police = mongo_db.departments.find_one({"department_name": "Public Safety & Police"})
    roads = mongo_db.departments.find_one({"department_name": "Roads & Infrastructure"})
    fire_id, police_id = str(fire["_id"]), str(police["_id"])
    fire_tok, police_tok, roads_tok = _make_dept_token(fire), _make_dept_token(police), _make_dept_token(roads)

    res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Residential building fire emergency",
            "description": (
                "A residential building has caught fire. The fire is spreading rapidly, "
                "people may be trapped inside, and surrounding residents are in danger."
            ),
            "address": "Himayatnagar Street 4, Hyderabad",
            "idempotency_key": "test-a-fire-idem-001",
        },
    )
    assert res.status_code == 201
    data = res.json
    cid = data["complaint_id"]

    # Verify AI classification fields
    ai = data["ai_prediction"]
    assert ai["complaint_category"] == "Fire Emergency & Public Safety"
    assert ai["primary_department"] == "Fire & Emergency Services"
    assert ai["secondary_department"] == "Public Safety & Police"
    assert ai["urgency"] == "CRITICAL"
    assert ai["severity"] == "HIGH"
    assert ai["responsibility_type"] == "SHARED"
    assert ai["recommended_assignment_strategy"] == "AUTOMATIC_SHARED"
    assert ai["primary_department_confidence"] >= 0.65
    assert ai["secondary_department_confidence"] >= 0.70
    assert ai["primary_department_responsibility"]
    assert ai["secondary_department_responsibility"]

    # Verify Automatic Shared Assignment without waiting for Super Admin
    assert data["status"] == "ASSIGNED"
    assert data["auto_routed"] is True
    assert data["routing_strategy"] == "SHARED"
    assert data["assignment_strategy"] == "AUTOMATIC_SHARED"
    assert data["routing_mode"] == "AI_AUTOMATIC_SHARED"
    assert set(data["shared_department_ids"]) == {fire_id, police_id}
    assert len(data["independent_task_ids"]) == 2
    assert len(data["ai_classification_history"]) == 1

    # Verify idempotency retry does NOT create duplicate complaint or tasks
    retry = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Residential building fire emergency",
            "description": "A residential building has caught fire.",
            "idempotency_key": "test-a-fire-idem-001",
        },
    )
    assert retry.status_code == 201
    assert retry.json["complaint_id"] == cid
    assert mongo_db.department_tasks.count_documents({"complaint_id": cid}) == 2

    # Verify email logs were created for BOTH departments (not blocked by shared event_id collision)
    dept_emails = list(mongo_db.email_logs.find({"complaint_id": cid, "email_type": "DEPARTMENT_NOTIFICATION"}))
    assert {e["recipient"] for e in dept_emails} == {fire["department_email"], police["department_email"]}

    # Verify immediate notifications to both departments, Super Admin, and Citizen
    fire_notifs = client.get("/api/department/notifications", headers={"Authorization": f"Bearer {fire_tok}"}).json["notifications"]
    police_notifs = client.get("/api/department/notifications", headers={"Authorization": f"Bearer {police_tok}"}).json["notifications"]
    assert any(n.get("complaint_id") == cid and "Public Safety & Police" in (n.get("message") or "") for n in fire_notifs)
    assert any(n.get("complaint_id") == cid and "Fire & Emergency Services" in (n.get("message") or "") for n in police_notifs)
    assert any(n.get("complaint_id") == cid and "Shared" in (n.get("title") or "") for n in client.get("/api/admin/notifications", headers={"Authorization": f"Bearer {admin_token}"}).json["notifications"])
    assert any(n.get("complaint_id") == cid and "emergency response has started" in (n.get("message") or "").lower() for n in client.get("/api/client/notifications", headers={"Authorization": f"Bearer {citizen_token}"}).json["notifications"])

    # Both departments see complaint in Shared Complaints & Critical Complaints with assignment_type_label
    fire_shared = client.get("/api/department/shared-complaints", headers={"Authorization": f"Bearer {fire_tok}"}).json["items"]
    police_shared = client.get("/api/department/shared-complaints", headers={"Authorization": f"Bearer {police_tok}"}).json["items"]
    fire_item = next(x for x in fire_shared if x["complaint_id"] == cid)
    police_item = next(x for x in police_shared if x["complaint_id"] == cid)
    assert fire_item["assignment_type_label"] == "Automatic Shared"
    assert police_item["assignment_type_label"] == "Automatic Shared"
    assert any(x["complaint_id"] == cid for x in client.get("/api/department/critical-complaints", headers={"Authorization": f"Bearer {police_tok}"}).json["items"])

    # Unrelated department cannot view or modify
    assert client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {roads_tok}"}).status_code == 404

    # Both departments acknowledge independently -> citizen notified on BOTH acknowledgements
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {fire_tok}"}).status_code == 200
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {police_tok}"}).status_code == 200
    citizen_notifs = [n for n in client.get("/api/client/notifications", headers={"Authorization": f"Bearer {citizen_token}"}).json["notifications"] if n.get("complaint_id") == cid]
    assert any("Fire & Emergency Services" in (n.get("message") or "") for n in citizen_notifs)
    assert any("Public Safety & Police" in (n.get("message") or "") for n in citizen_notifs)

    # Fire posts progress with private evidence -> Police MUST NOT see Fire's progress remarks or attachment!
    prog_res = client.post(
        f"/api/department/complaints/{cid}/progress",
        headers={"Authorization": f"Bearer {fire_tok}"},
        data={
            "status": "IN_PROGRESS",
            "description": "Private Fire team operational remark: thermal scan inside stairwell.",
            "evidence": (io.BytesIO(b"private-fire-evidence"), "fire_thermal.jpg"),
        },
    )
    assert prog_res.status_code == 201
    fire_ev_path = prog_res.json["evidence"][0]

    police_detail = client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {police_tok}"}).json
    assert all("Private Fire team operational remark" not in (p.get("description") or "") for p in police_detail["progress_history"])
    assert client.get(f"/{fire_ev_path}", headers={"Authorization": f"Bearer {police_tok}"}).status_code == 403
    assert client.get(f"/{fire_ev_path}", headers={"Authorization": f"Bearer {fire_tok}"}).status_code == 200

    # Department CANNOT directly mark shared complaint RESOLVED
    assert client.put(
        f"/api/department/complaints/{cid}/status",
        headers={"Authorization": f"Bearer {fire_tok}"},
        json={"status": "RESOLVED", "remarks": "Attempt direct resolve"},
    ).status_code == 403

    # Fire completes its task -> overall complaint stays unresolved, citizen notified Police still pending
    comp_fire = client.post(
        f"/api/department/complaints/{cid}/tasks/complete",
        headers={"Authorization": f"Bearer {fire_tok}"},
        json={"work_summary": "Fire extinguished and trapped residents rescued."},
    )
    assert comp_fire.status_code == 200
    assert comp_fire.json["all_tasks_completed"] is False
    assert comp_fire.json["complaint"]["status"] == "IN_PROGRESS"

    # Police completes its task -> moves to AWAITING_SUPER_ADMIN_REVIEW (not RESOLVED yet)
    comp_police = client.post(
        f"/api/department/complaints/{cid}/tasks/complete",
        headers={"Authorization": f"Bearer {police_tok}"},
        json={"work_summary": "Perimeter secured, evacuation assisted, and traffic normalized."},
    )
    assert comp_police.status_code == 200
    assert comp_police.json["all_tasks_completed"] is True
    assert comp_police.json["complaint"]["status"] == "AWAITING_SUPER_ADMIN_REVIEW"

    # Final Super Admin approval resolves complaint & sends final resolution email/notification
    final_res = client.post(
        f"/api/admin/complaints/{cid}/final-review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"approve": True, "resolution_description": "Fire suppression and public safety operations verified."},
    )
    assert final_res.status_code == 200
    assert final_res.json["status"] == "RESOLVED"


def test_b_real_ai_critical_primary_only_isolated_fire(client, mongo_db, client_user_token):
    """
    Test B – Critical Primary-Only Complaint (Real AI Pipeline):
    Isolated fire where only Fire & Emergency Services has an independent operational role.
    """
    citizen_token, _ = client_user_token
    fire = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    fire_id = str(fire["_id"])

    res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Isolated dry brush fire",
            "description": (
                "A fire has occurred in an isolated area, and only Fire & Emergency Services "
                "has an independently necessary operational responsibility."
            ),
        },
    )
    assert res.status_code == 201
    data = res.json
    assert data["ai_prediction"]["primary_department"] == "Fire & Emergency Services"
    assert data["ai_prediction"]["secondary_department"] == "No Secondary Department"
    assert data["ai_prediction"]["responsibility_type"] == "PRIMARY_ONLY"
    assert data["routing_strategy"] == "PRIMARY_ONLY"
    assert data["assigned_department_id"] == fire_id
    assert data["shared_department_ids"] == []
    assert mongo_db.department_tasks.count_documents({"complaint_id": data["complaint_id"]}) == 1


def test_c_real_ai_normal_shared_super_admin_manual(
    client, mongo_db, super_admin_token, client_user_token
):
    """
    Test C – Normal Shared Complaint (Real AI Pipeline + Super Admin Manual Shared Assignment):
    Road excavation damaged an underground electrical cable without immediate emergency.
    """
    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    roads = mongo_db.departments.find_one({"department_name": "Roads & Infrastructure"})
    elec = mongo_db.departments.find_one({"department_name": "Electricity & Power"})
    roads_id, elec_id = str(roads["_id"]), str(elec["_id"])
    roads_tok, elec_tok = _make_dept_token(roads), _make_dept_token(elec)

    res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Road excavation damaged underground cable",
            "description": (
                "Road excavation has damaged an underground electrical cable. Roads & Infrastructure "
                "must address the excavation, while Electricity & Power must repair the damaged cable. "
                "Both departments have necessary responsibilities, but there is no immediate emergency."
            ),
        },
    )
    assert res.status_code == 201
    data = res.json
    cid = data["complaint_id"]

    # AI identifies both departments and SHARED responsibility, but waits for Super Admin manual approval
    assert {data["ai_prediction"]["primary_department"], data["ai_prediction"]["secondary_department"]} == {
        "Roads & Infrastructure",
        "Electricity & Power",
    }
    assert data["ai_prediction"]["responsibility_type"] == "SHARED"
    assert data["status"] == "SUBMITTED"
    assert data["auto_routed"] is False
    assert data["assignment_strategy"] == "PENDING_SUPER_ADMIN_REVIEW"
    assert mongo_db.department_tasks.count_documents({"complaint_id": cid}) == 0

    # Super Admin manually selects Shared Assignment -> both departments receive independent tasks & emails
    manual = client.post(
        f"/api/admin/complaints/{cid}/assign-shared",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "primary_department_id": roads_id,
            "secondary_department_id": elec_id,
            "reason": "Super Admin approved joint civil and electrical work.",
        },
    )
    assert manual.status_code == 200
    assert manual.json["status"] == "ASSIGNED"
    assert manual.json["routing_strategy"] == "SHARED"
    assert manual.json["assignment_strategy"] == "SUPER_ADMIN_SHARED"
    assert set(manual.json["shared_department_ids"]) == {roads_id, elec_id}
    assert len(manual.json["ai_classification_history"]) == 1

    # Verify both departments received email notifications
    dept_emails = list(mongo_db.email_logs.find({"complaint_id": cid, "email_type": "DEPARTMENT_NOTIFICATION"}))
    assert {e["recipient"] for e in dept_emails} == {roads["department_email"], elec["department_email"]}

    # Verify dashboard shows Super Admin Shared label
    roads_shared = client.get("/api/department/shared-complaints", headers={"Authorization": f"Bearer {roads_tok}"}).json["items"]
    item = next(x for x in roads_shared if x["complaint_id"] == cid)
    assert item["assignment_type_label"] == "Super Admin Shared"
    assert client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {elec_tok}"}).status_code == 200


def test_d_real_ai_sequential_pipeline_leak_and_road(
    client, mongo_db, super_admin_token, client_user_token
):
    """
    Test D – Sequential Complaint (Real AI Pipeline):
    Water pipeline leak damaged a road; Water must repair before Roads restores road.
    """
    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    water = mongo_db.departments.find_one({"department_name": "Water Supply & Sewerage"})
    roads = mongo_db.departments.find_one({"department_name": "Roads & Infrastructure"})
    water_id, roads_id = str(water["_id"]), str(roads["_id"])
    water_tok, roads_tok = _make_dept_token(water), _make_dept_token(roads)

    res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Water pipeline leak damaged road",
            "description": (
                "A major water pipeline leak has damaged a road. Water Supply & Sewerage must stop "
                "and repair the leak before Roads & Infrastructure restores the damaged road."
            ),
        },
    )
    assert res.status_code == 201
    data = res.json
    cid = data["complaint_id"]

    assert data["ai_prediction"]["primary_department"] == "Water Supply & Sewerage"
    assert data["ai_prediction"]["secondary_department"] == "Roads & Infrastructure"
    assert data["ai_prediction"]["responsibility_type"] == "SEQUENTIAL"
    assert data["status"] == "SUBMITTED"

    # Super Admin assigns Sequential -> Stage 1 Water active, Roads blocked until transfer & ack
    seq = client.post(
        f"/api/admin/complaints/{cid}/assign-sequential",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "primary_department_id": water_id,
            "secondary_department_id": roads_id,
            "reason": "Water pipeline isolation before road surfacing.",
        },
    )
    assert seq.status_code == 200
    assert seq.json["routing_strategy"] == "SEQUENTIAL"
    assert client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {roads_tok}"}).status_code == 404

    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {water_tok}"}).status_code == 200
    assert client.post(
        f"/api/department/complaints/{cid}/complete-primary",
        headers={"Authorization": f"Bearer {water_tok}"},
        json={"work_summary": "Water leak stopped and main pipeline sealed."},
    ).status_code == 200

    # Transfer to secondary -> Water retains responsibility until Roads explicitly acknowledges
    xfer = client.post(
        f"/api/admin/complaints/{cid}/sequential-decision",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"action": "TRANSFER_TO_SECONDARY", "secondary_department_id": roads_id},
    )
    assert xfer.status_code == 200
    assert xfer.json["assigned_department_id"] == water_id
    assert xfer.json["handover_status"] == "Transfer Pending Acknowledgement"

    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {roads_tok}"}).status_code == 200
    after_ack = mongo_db.complaints.find_one({"complaint_id": cid})
    assert after_ack["assigned_department_id"] == roads_id
    assert after_ack["handover_status"] == "Transfer Completed"


def test_e_real_ai_no_secondary_park_maintenance(client, client_user_token):
    """
    Test E – No Secondary Department (Real AI Pipeline):
    Overgrown grass in a public park -> Town Planning & Parks, No Secondary Department, PRIMARY_ONLY.
    """
    citizen_token, _ = client_user_token
    res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Public park grass maintenance",
            "description": "The grass in a public park has grown excessively and requires maintenance.",
        },
    )
    assert res.status_code == 201
    data = res.json
    assert data["ai_prediction"]["primary_department"] == "Town Planning & Parks"
    assert data["ai_prediction"]["secondary_department"] == "No Secondary Department"
    assert data["ai_prediction"]["has_secondary_department"] is False
    assert data["ai_prediction"]["responsibility_type"] == "PRIMARY_ONLY"
    assert data["routing_strategy"] == "PRIMARY_ONLY"
    assert data["status"] == "SUBMITTED"
    assert data["auto_routed"] is False


def test_f_uncertain_ai_classification_emergency_fallback(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    """
    Test F – Uncertain AI Classification & Uncertain Secondary Department Fallback:
    1. Real ambiguous emergency triggers Emergency Review without blind assignment.
    2. Emergency where primary is confident but secondary is below confidence threshold
       initiates primary emergency response without blindly assigning a second department.
    """
    import backend.app.services.complaint_service as cs_mod

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    # F1: Real ambiguous emergency -> EMERGENCY_REVIEW, no blind task assignment
    res1 = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Uncertain critical incident",
            "description": "Something dangerous happened near junction, emergency help needed.",
        },
    )
    assert res1.status_code == 201
    d1 = res1.json
    assert d1["status"] == "EMERGENCY_REVIEW"
    assert d1["emergency_review_required"] is True
    assert d1["auto_routed"] is False
    assert mongo_db.department_tasks.count_documents({"complaint_id": d1["complaint_id"]}) == 0

    # F2: Confident primary + uncertain secondary (confidence 0.48 < 0.70) -> primary dispatched, NO blind 2nd dept
    fire = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    fire_id = str(fire["_id"])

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
                "translation_confidence": 0.99,
                "review_required": False,
            },
            "ai_report": {
                "complaint_category": "Fire & Disaster",
                "subcategory": "Building Fire",
                "primary_department": "Fire & Emergency Services",
                "primary_department_confidence": 0.93,
                "primary_department_responsibility": "Contain active fire.",
                "secondary_department": "Public Safety & Police",
                "secondary_department_confidence": 0.48,
                "secondary_department_responsibility": "Uncertain crowd need.",
                "has_secondary_department": True,
                "responsibility_type": "SHARED",
                "responsibility_relationship": "SHARED",
                "simultaneous_work_required": True,
                "severity": "HIGH",
                "priority": "CRITICAL",
                "urgency": "CRITICAL",
                "safety_risk": "CRITICAL",
                "ai_confidence": 0.90,
                "per_target_confidence": {"department": 0.93, "severity": 0.90, "priority": 0.90},
                "is_low_confidence": False,
                "is_critical_emergency": True,
                "model_version": "xgboost-v1.0",
                "prediction_source": "test",
            },
        },
    )

    res2 = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {citizen_token}"},
        json={
            "title": "Fire with uncertain secondary need",
            "description": "Fire reported near storage shed; unclear if surrounding crowd exists.",
        },
    )
    assert res2.status_code == 201
    d2 = res2.json
    cid2 = d2["complaint_id"]
    assert d2["status"] == "ASSIGNED"
    assert d2["assigned_department_id"] == fire_id
    assert d2["shared_department_ids"] == []
    assert d2["routing_strategy"] == "PRIMARY_ONLY"
    assert d2["assignment_strategy"] == "EMERGENCY_PRIMARY_FALLBACK"
    assert d2["emergency_review_required"] is True
    assert mongo_db.department_tasks.count_documents({"complaint_id": cid2}) == 1
    assert any(
        n.get("complaint_id") == cid2 and "EMERGENCY REVIEW" in (n.get("title") or "")
        for n in client.get("/api/admin/notifications", headers={"Authorization": f"Bearer {admin_token}"}).json["notifications"]
    )
