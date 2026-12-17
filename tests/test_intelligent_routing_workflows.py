import datetime
import pytest
from backend.app.extensions import generate_jwt_token, hash_password


def _make_dept_token(dept_doc):
    return generate_jwt_token({
        "sub": str(dept_doc["_id"]),
        "role": "DEPARTMENT",
        "name": dept_doc["department_name"],
        "email": dept_doc["department_email"],
        "tv": int(dept_doc.get("token_version", 0)),
    })


def _mock_ai_result(
    *,
    primary_dept,
    secondary_dept="No Secondary Department",
    relationship="PRIMARY_ONLY",
    severity="CRITICAL",
    priority="CRITICAL",
    urgency="CRITICAL",
    primary_conf=0.92,
    secondary_conf=0.0,
    overall_conf=0.92,
    low_conf=False,
    original_lang="en",
    translated_en=None,
    trans_status="SUCCESS",
    trans_review=False,
    trans_conf=0.98,
    safety_risk=None,
):
    has_sec = bool(secondary_dept and secondary_dept != "No Secondary Department")
    def _runner(raw_text, complaint_id=None, location=None, title=""):
        return {
            "translation": {
                "original_text": raw_text,
                "original_language": original_lang,
                "translated_text_en": translated_en if translated_en is not None else raw_text,
                "translated_title_en": title,
                "translation_status": trans_status,
                "translation_source": "DIRECT" if original_lang == "en" else "GROQ_LLM",
                "translation_provider": "DIRECT" if original_lang == "en" else "Groq",
                "translation_timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "translation_confidence": trans_conf,
                "is_ai_generated": original_lang != "en",
                "review_required": trans_review,
            },
            "ai_report": {
                "complaint_category": "Municipal Operations",
                "subcategory": "Incident",
                "primary_department": primary_dept,
                "primary_department_confidence": primary_conf,
                "secondary_department": secondary_dept if has_sec else "No Secondary Department",
                "secondary_department_confidence": secondary_conf if has_sec else 0.0,
                "has_secondary_department": has_sec,
                "responsibility_relationship": relationship if has_sec else "PRIMARY_ONLY",
                "simultaneous_work_required": (relationship == "SHARED" and has_sec),
                "relationship_explanation": f"AI classified as {relationship}",
                "multiple_issues_detected": has_sec,
                "severity": severity,
                "priority": priority,
                "urgency": urgency,
                "safety_risk": safety_risk or ("CRITICAL" if severity == "CRITICAL" else "MEDIUM"),
                "ai_confidence": overall_conf,
                "per_target_confidence": {
                    "department": primary_conf,
                    "severity": overall_conf,
                    "priority": overall_conf,
                },
                "is_low_confidence": low_conf,
                "translation_review_required": trans_review,
                "translation_confidence": trans_conf,
                "is_critical_emergency": (severity == "CRITICAL" or urgency in {"CRITICAL", "IMMEDIATE"}),
                "raw_emergency_detected": (severity == "CRITICAL" or trans_review),
                "model_version": "xgboost-v1.0",
                "prediction_source": "TF-IDF + XGBoost + Groq",
            },
        }
    return _runner


def test_1_critical_automatic_shared_and_partial_completion_and_isolation(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    import backend.app.services.complaint_service as cs_mod

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    fire = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    elec = mongo_db.departments.find_one({"department_name": "Electricity & Power"})
    roads = mongo_db.departments.find_one({"department_name": "Roads & Infrastructure"})
    fire_id, elec_id = str(fire["_id"]), str(elec["_id"])
    fire_tok, elec_tok, roads_tok = _make_dept_token(fire), _make_dept_token(elec), _make_dept_token(roads)

    # Test 1: Electrical fault causes building fire -> All 5 conditions satisfied -> Auto SHARED
    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        _mock_ai_result(
            primary_dept="Fire & Emergency Services",
            secondary_dept="Electricity & Power",
            relationship="SHARED",
            severity="CRITICAL",
            priority="CRITICAL",
            urgency="CRITICAL",
            primary_conf=0.93,
            secondary_conf=0.89,
            overall_conf=0.91,
        ),
    )

    sub = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "Transformer short circuit ignited apartment fire",
        "description": "High voltage short circuit sparked intense fire on ground floor.",
        "address": "Somajiguda Circle, Hyderabad",
    })
    assert sub.status_code == 201
    cid = sub.json["complaint_id"]
    assert sub.json["status"] == "ASSIGNED"
    assert sub.json["routing_strategy"] == "SHARED"
    assert sub.json["auto_routed"] is True
    assert set(sub.json["shared_department_ids"]) == {fire_id, elec_id}

    # Exactly two independent departmental tasks linked to same complaint_id
    tasks = list(mongo_db.department_tasks.find({"complaint_id": cid}))
    assert len(tasks) == 2
    assert {t["department_id"] for t in tasks} == {fire_id, elec_id}
    assert all(t["status"] == "AWAITING_ACKNOWLEDGEMENT" for t in tasks)

    # Both departments & Super Admin & citizen notified immediately; citizen never sees internal remarks
    assert any(n.get("complaint_id") == cid for n in client.get("/api/department/notifications", headers={"Authorization": f"Bearer {fire_tok}"}).json["notifications"])
    assert any(n.get("complaint_id") == cid for n in client.get("/api/department/notifications", headers={"Authorization": f"Bearer {elec_tok}"}).json["notifications"])
    assert any(n.get("complaint_id") == cid and "Shared" in (n.get("title") or "") for n in client.get("/api/admin/notifications", headers={"Authorization": f"Bearer {admin_token}"}).json["notifications"])
    assert any(n.get("complaint_id") == cid and "Emergency" in (n.get("title") or "") for n in client.get("/api/client/notifications", headers={"Authorization": f"Bearer {citizen_token}"}).json["notifications"])

    # Both departments see complaint in Shared Complaints & Critical Complaints; unrelated Roads dept (Test 11) blocked
    assert any(x["complaint_id"] == cid for x in client.get("/api/department/shared-complaints", headers={"Authorization": f"Bearer {fire_tok}"}).json["items"])
    assert any(x["complaint_id"] == cid for x in client.get("/api/department/shared-complaints", headers={"Authorization": f"Bearer {elec_tok}"}).json["items"])
    assert any(x["complaint_id"] == cid for x in client.get("/api/department/critical-complaints", headers={"Authorization": f"Bearer {elec_tok}"}).json["items"])
    assert client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {roads_tok}"}).status_code == 404
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {roads_tok}"}).status_code == 403

    # Test 12: Concurrent update optimistic locking & independent task isolation
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {fire_tok}"}).status_code == 200
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {elec_tok}"}).status_code == 200

    stale_fire_prog = client.post(f"/api/department/complaints/{cid}/tasks/progress", headers={"Authorization": f"Bearer {fire_tok}"}, json={
        "status": "IN_PROGRESS",
        "description": "Firefighters deploying foam suppression.",
        "version": 1,  # Stale version after acknowledge incremented version to 2
    })
    assert stale_fire_prog.status_code == 409

    ok_fire_prog = client.post(f"/api/department/complaints/{cid}/tasks/progress", headers={"Authorization": f"Bearer {fire_tok}"}, json={
        "status": "IN_PROGRESS",
        "description": "Private Fire team note: stairwell ventilated.",
        "version": 2,
    })
    assert ok_fire_prog.status_code == 200

    # Test 11: Electricity views shared detail -> sees own full task, sees ONLY partner high-level status (no private Fire remarks!)
    elec_view = client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {elec_tok}"}).json["complaint"]
    partner_task = next(t for t in elec_view["tasks"] if not t["is_own_task"])
    assert partner_task["department_name"] == "Fire & Emergency Services"
    assert partner_task["status"] == "IN_PROGRESS"
    assert "work_remarks" not in partner_task
    assert "Private Fire team note" not in str(partner_task)

    # Test 10: Partial completion -> Fire completes ONLY its own task; overall complaint MUST stay unresolved!
    comp_fire = client.post(f"/api/department/complaints/{cid}/tasks/complete", headers={"Authorization": f"Bearer {fire_tok}"}, json={
        "work_summary": "Flames extinguished and structural hot spots cooled.",
    })
    assert comp_fire.status_code == 200
    assert comp_fire.json["task"]["status"] == "COMPLETED"
    assert comp_fire.json["all_tasks_completed"] is False
    assert comp_fire.json["complaint"]["status"] == "IN_PROGRESS"

    # Super Admin CANNOT resolve shared complaint while Electricity task is incomplete
    premature_resolve = client.post(f"/api/admin/complaints/{cid}/final-review", headers={"Authorization": f"Bearer {admin_token}"}, json={"approve": True})
    assert premature_resolve.status_code == 400

    # Electricity completes its independent task -> triggers combined completion alert & AWAITING_SUPER_ADMIN_REVIEW
    comp_elec = client.post(f"/api/department/complaints/{cid}/tasks/complete", headers={"Authorization": f"Bearer {elec_tok}"}, json={
        "work_summary": "11kV transformer isolated and damaged feeder cable replaced.",
    })
    assert comp_elec.status_code == 200
    assert comp_elec.json["all_tasks_completed"] is True
    assert comp_elec.json["complaint"]["status"] == "AWAITING_SUPER_ADMIN_REVIEW"

    # Final Super Admin verification marks overall complaint RESOLVED
    final_res = client.post(f"/api/admin/complaints/{cid}/final-review", headers={"Authorization": f"Bearer {admin_token}"}, json={
        "approve": True,
        "resolution_description": "Fire suppression and electrical feeder restoration verified.",
    })
    assert final_res.status_code == 200
    assert final_res.json["status"] == "RESOLVED"


def test_2_critical_sequential_workflow_and_safeguards(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    import backend.app.services.complaint_service as cs_mod

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    water = mongo_db.departments.find_one({"department_name": "Water Supply & Sewerage"})
    roads = mongo_db.departments.find_one({"department_name": "Roads & Infrastructure"})
    water_id, roads_id = str(water["_id"]), str(roads["_id"])
    water_tok, roads_tok = _make_dept_token(water), _make_dept_token(roads)

    # Burst pipeline damages road -> Critical SEQUENTIAL (Water first, Roads deferred)
    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        _mock_ai_result(
            primary_dept="Water Supply & Sewerage",
            secondary_dept="Roads & Infrastructure",
            relationship="SEQUENTIAL",
            severity="CRITICAL",
            priority="CRITICAL",
            urgency="CRITICAL",
            primary_conf=0.92,
            secondary_conf=0.86,
            overall_conf=0.90,
        ),
    )

    sub = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "Main water pipeline burst caved in arterial road",
        "description": "High pressure drinking water main burst flooding road and eroding asphalt.",
        "address": "Madhapur Main Road",
    })
    assert sub.status_code == 201
    cid = sub.json["complaint_id"]
    assert sub.json["routing_strategy"] == "SEQUENTIAL"
    assert sub.json["status"] == "ASSIGNED"
    assert sub.json["assigned_department_id"] == water_id

    # Secondary department (Roads) MUST remain inactive and unauthorized until transferred
    assert client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {roads_tok}"}).status_code == 404
    assert len(client.get("/api/department/shared-complaints", headers={"Authorization": f"Bearer {roads_tok}"}).json["items"]) == 0

    # Primary acknowledges & submits "Complete Primary Department Work & Notify Super Admin"
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {water_tok}"}).status_code == 200
    prim_comp = client.post(f"/api/department/complaints/{cid}/complete-primary", headers={"Authorization": f"Bearer {water_tok}"}, json={
        "work_summary": "Main valve shut off and burst steel coupling welded and pressure tested.",
        "remarks": "Excavated pit ready for road surface restoration.",
    })
    assert prim_comp.status_code == 200
    assert prim_comp.json["complaint"]["status"] == "AWAITING_SUPER_ADMIN_REVIEW"
    assert prim_comp.json["complaint"]["sequential_stage"] == "PRIMARY_COMPLETED_AWAITING_ADMIN"

    # Option 1: Super Admin transfers to Secondary department -> enforces Critical Handover safeguard!
    xfer = client.post(f"/api/admin/complaints/{cid}/sequential-decision", headers={"Authorization": f"Bearer {admin_token}"}, json={
        "action": "TRANSFER_TO_SECONDARY",
        "secondary_department_id": roads_id,
        "reason": "Pipeline repair verified; transfer road surfacing stage to Roads & Infrastructure.",
    })
    assert xfer.status_code == 200
    assert xfer.json["status"] == "AWAITING_SECONDARY_DEPARTMENT"
    assert xfer.json["handover_status"] == "Transfer Pending Acknowledgement"
    # Critical safeguard: Water MUST retain active responsibility until Roads explicitly acknowledges!
    assert xfer.json["assigned_department_id"] == water_id

    # Viewing by Roads does NOT transfer responsibility
    view_roads = client.get(f"/api/department/complaints/{cid}", headers={"Authorization": f"Bearer {roads_tok}"})
    assert view_roads.status_code == 200
    assert view_roads.json["complaint"]["assigned_department_id"] == water_id

    # Roads explicitly acknowledges -> responsibility transfers cleanly to Roads
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {roads_tok}"}).status_code == 200
    after_ack = mongo_db.complaints.find_one({"complaint_id": cid})
    assert after_ack["assigned_department_id"] == roads_id
    assert after_ack["handover_status"] == "Transfer Completed"

    # Roads completes Stage 2 -> AWAITING_SUPER_ADMIN_REVIEW -> Final Resolution
    sec_comp = client.post(f"/api/department/complaints/{cid}/tasks/complete", headers={"Authorization": f"Bearer {roads_tok}"}, json={
        "work_summary": "Sub-base compacted and asphalt wearing coat restored.",
    })
    assert sec_comp.status_code == 200
    assert sec_comp.json["complaint"]["status"] == "AWAITING_SUPER_ADMIN_REVIEW"

    final_res = client.post(f"/api/admin/complaints/{cid}/final-review", headers={"Authorization": f"Bearer {admin_token}"}, json={"approve": True})
    assert final_res.status_code == 200
    assert final_res.json["status"] == "RESOLVED"


def test_3_4_5_normal_shared_and_high_low_primary_only(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    import backend.app.services.complaint_service as cs_mod

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    roads = mongo_db.departments.find_one({"department_name": "Roads & Infrastructure"})
    elec = mongo_db.departments.find_one({"department_name": "Electricity & Power"})
    parks = mongo_db.departments.find_one({"department_name": "Town Planning & Parks"})
    roads_id, elec_id, parks_id = str(roads["_id"]), str(elec["_id"]), str(parks["_id"])
    roads_tok, elec_tok, parks_tok = _make_dept_token(roads), _make_dept_token(elec), _make_dept_token(parks)

    # Test 3: Low Shared (Road excavation + electrical cable without immediate danger)
    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        _mock_ai_result(
            primary_dept="Roads & Infrastructure",
            secondary_dept="Electricity & Power",
            relationship="SHARED",
            severity="LOW",
            priority="LOW",
            urgency="WITHIN 7 DAYS",
            primary_conf=0.88,
            secondary_conf=0.85,
            overall_conf=0.87,
        ),
    )
    s_low = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "Road excavation exposed underground electrical conduit",
        "description": "Routine trenching exposed insulated power cable without active sparking.",
    })
    assert s_low.status_code == 201
    cid3 = s_low.json["complaint_id"]
    # Low shared MUST NOT auto-assign; waits in Pending Assignment for Super Admin review
    assert s_low.json["status"] == "SUBMITTED"
    assert s_low.json["auto_routed"] is False

    # Super Admin approves "Assign to Both Departments (Shared Complaint)"
    asg_shared = client.post(f"/api/admin/complaints/{cid3}/assign-shared", headers={"Authorization": f"Bearer {admin_token}"}, json={
        "primary_department_id": roads_id,
        "secondary_department_id": elec_id,
        "reason": "Joint civil & electrical inspection required.",
    })
    assert asg_shared.status_code == 200
    assert asg_shared.json["routing_strategy"] == "SHARED"
    assert set(asg_shared.json["shared_department_ids"]) == {roads_id, elec_id}

    assert client.post(f"/api/department/complaints/{cid3}/tasks/complete", headers={"Authorization": f"Bearer {roads_tok}"}, json={"work_summary": "Backfill stabilized."}).json["all_tasks_completed"] is False
    assert client.post(f"/api/department/complaints/{cid3}/tasks/complete", headers={"Authorization": f"Bearer {elec_tok}"}, json={"work_summary": "Conduit sleeve sealed."}).json["all_tasks_completed"] is True
    assert client.post(f"/api/admin/complaints/{cid3}/final-review", headers={"Authorization": f"Bearer {admin_token}"}, json={"approve": True}).json["status"] == "RESOLVED"

    # Test 4: High Urgency Primary Only (Major road pothole, No Secondary Department)
    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        _mock_ai_result(
            primary_dept="Roads & Infrastructure",
            secondary_dept="No Secondary Department",
            relationship="PRIMARY_ONLY",
            severity="HIGH",
            priority="HIGH",
            urgency="WITHIN 24 HOURS",
            primary_conf=0.91,
        ),
    )
    s_high = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "Deep pothole obstructing peak traffic",
        "description": "Large pothole near Begumpet flyover causing vehicle damage.",
    })
    assert s_high.status_code == 201
    cid4 = s_high.json["complaint_id"]
    assert s_high.json["status"] == "SUBMITTED"
    assert s_high.json["ai_prediction"]["secondary_department"] == "No Secondary Department"
    assert s_high.json["routing_strategy"] == "PRIMARY_ONLY"

    assert client.put(f"/api/admin/complaints/{cid4}/assign", headers={"Authorization": f"Bearer {admin_token}"}, json={"department_id": roads_id}).status_code == 200
    assert client.post(f"/api/department/complaints/{cid4}/tasks/complete", headers={"Authorization": f"Bearer {roads_tok}"}, json={"work_summary": "Hot-mix asphalt patch laid and rolled."}).status_code == 200
    assert client.post(f"/api/admin/complaints/{cid4}/final-review", headers={"Authorization": f"Bearer {admin_token}"}, json={"approve": True}).json["status"] == "RESOLVED"

    # Test 5: Low Urgency Primary Only (Park maintenance)
    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        _mock_ai_result(
            primary_dept="Town Planning & Parks",
            secondary_dept="No Secondary Department",
            relationship="PRIMARY_ONLY",
            severity="LOW",
            priority="LOW",
            urgency="ROUTINE",
            primary_conf=0.90,
        ),
    )
    s_park = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "Overgrown grass in neighborhood park",
        "description": "Lawn needs trimming and bench repair in KBR outer walkway.",
    })
    assert s_park.status_code == 201
    cid5 = s_park.json["complaint_id"]
    assert s_park.json["status"] == "SUBMITTED"
    assert s_park.json["ai_prediction"]["secondary_department"] == "No Secondary Department"

    assert client.put(f"/api/admin/complaints/{cid5}/assign", headers={"Authorization": f"Bearer {admin_token}"}, json={"department_id": parks_id}).status_code == 200
    assert client.post(f"/api/department/complaints/{cid5}/tasks/complete", headers={"Authorization": f"Bearer {parks_tok}"}, json={"work_summary": "Park lawn trimmed and benches repainted."}).status_code == 200
    assert client.post(f"/api/admin/complaints/{cid5}/final-review", headers={"Authorization": f"Bearer {admin_token}"}, json={"approve": True}).json["status"] == "RESOLVED"


def test_6_critical_low_confidence_and_translation_uncertainty_fallback(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    import backend.app.services.complaint_service as cs_mod

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token
    fire = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    fire_tok = _make_dept_token(fire)

    # Test 6: Telugu critical complaint with uncertain translation + low confidence
    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        _mock_ai_result(
            primary_dept="Fire & Emergency Services",
            secondary_dept="Electricity & Power",
            relationship="SHARED",
            severity="CRITICAL",
            priority="CRITICAL",
            urgency="CRITICAL",
            primary_conf=0.52,
            secondary_conf=0.45,
            overall_conf=0.48,
            low_conf=True,
            original_lang="te",
            translated_en="Uncertain electrical fire text",
            trans_status="PARTIAL",
            trans_review=True,
            trans_conf=0.50,
        ),
    )

    telugu_orig = "కరెంట్ వైర్ తెగి మంటలు చెలరేగాయి ప్రజలు చిక్కుకుపోయారు."
    sub = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "విద్యుత్ ప్రమాదం",
        "description": telugu_orig,
    })
    assert sub.status_code == 201
    cid = sub.json["complaint_id"]
    assert sub.json["original_text"] == telugu_orig
    assert sub.json["routing_strategy"] != "AI_AUTOMATIC_SHARED"
    assert sub.json["auto_routed"] is False
    assert sub.json["status"] == "EMERGENCY_REVIEW"
    assert sub.json["emergency_review_required"] is True
    assert mongo_db.department_tasks.count_documents({"complaint_id": cid}) == 0

    # Dedicated Emergency Review queue includes it while ordinary Pending Assignment excludes it
    er_list = client.get("/api/admin/complaints/emergency-review", headers={"Authorization": f"Bearer {admin_token}"})
    assert er_list.status_code == 200
    assert any(c["complaint_id"] == cid for c in er_list.json["items"])

    pend_list = client.get("/api/admin/complaints?queue=PENDING_ASSIGNMENT", headers={"Authorization": f"Bearer {admin_token}"})
    assert all(c["complaint_id"] != cid for c in pend_list.json["items"])

    # Super Admin & Fire standby received immediate emergency review alert
    assert any(n.get("complaint_id") == cid and "EMERGENCY REVIEW" in (n.get("title") or "") for n in client.get("/api/admin/notifications", headers={"Authorization": f"Bearer {admin_token}"}).json["notifications"])
    assert any(n.get("complaint_id") == cid for n in client.get("/api/department/notifications", headers={"Authorization": f"Bearer {fire_tok}"}).json["notifications"])


def test_7_8_9_overdue_escalation_rejection_and_partial_shared_failure(
    client, mongo_db, super_admin_token, client_user_token, monkeypatch
):
    import backend.app.services.complaint_service as cs_mod
    from backend.app.services.task_service import DepartmentTaskService

    admin_token, _ = super_admin_token
    citizen_token, _ = client_user_token

    fire = mongo_db.departments.find_one({"department_name": "Fire & Emergency Services"})
    elec = mongo_db.departments.find_one({"department_name": "Electricity & Power"})
    police = mongo_db.departments.find_one({"department_name": "Public Safety & Police"})
    fire_id, elec_id, police_id = str(fire["_id"]), str(elec["_id"]), str(police["_id"])
    fire_tok, elec_tok = _make_dept_token(fire), _make_dept_token(elec)

    # Test 7 & 8: Critical Auto-Shared where Electricity ignores deadline -> escalated, Fire continues unaffected,
    # then Electricity rejects with reason -> Fire continues & Super Admin alerted.
    monkeypatch.setattr(
        cs_mod,
        "run_ai_complaint_pipeline",
        _mock_ai_result(
            primary_dept="Fire & Emergency Services",
            secondary_dept="Electricity & Power",
            relationship="SHARED",
            severity="CRITICAL",
            priority="CRITICAL",
            urgency="CRITICAL",
            primary_conf=0.92,
            secondary_conf=0.88,
            overall_conf=0.90,
        ),
    )
    sub = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "Substation explosion & fire",
        "description": "Fire near power panel requires joint crew.",
    })
    assert sub.status_code == 201
    cid = sub.json["complaint_id"]

    # Fire acknowledges and starts active work
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {fire_tok}"}).status_code == 200
    assert client.post(f"/api/department/complaints/{cid}/tasks/progress", headers={"Authorization": f"Bearer {fire_tok}"}, json={"status": "IN_PROGRESS", "description": "Firefighting active."}).status_code == 200

    # Electricity misses deadline -> Task overdue escalates
    mongo_db.department_tasks.update_one(
        {"complaint_id": cid, "department_id": elec_id},
        {"$set": {"deadline_at": datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=10)}},
    )
    escalated = DepartmentTaskService.check_and_escalate_overdue_tasks()
    assert len(escalated) >= 1
    assert mongo_db.department_tasks.find_one({"complaint_id": cid, "department_id": elec_id})["overdue_escalated"] is True
    # Fire continues emergency work without interruption
    assert mongo_db.department_tasks.find_one({"complaint_id": cid, "department_id": fire_id})["status"] == "IN_PROGRESS"

    # Test 8: Electricity rejects assignment -> requires >=5 char reason
    assert client.post(f"/api/department/complaints/{cid}/tasks/reject", headers={"Authorization": f"Bearer {elec_tok}"}, json={"reason": "no"}).status_code == 400
    rej = client.post(f"/api/department/complaints/{cid}/tasks/reject", headers={"Authorization": f"Bearer {elec_tok}"}, json={
        "reason": "Panel belongs to private industrial grid; safety coordination needed.",
        "unable": True,
    })
    assert rej.status_code == 200
    assert rej.json["task"]["status"] == "UNABLE_TO_COMPLETE"
    assert rej.json["other_shared_tasks_active"] == 1

    # Super Admin alerted & can reassign to Police/Fire
    assert any(n.get("complaint_id") == cid and "Unable" in (n.get("title") or "") for n in client.get("/api/admin/notifications", headers={"Authorization": f"Bearer {admin_token}"}).json["notifications"])

    # Test 9: Partial Shared Assignment Failure (simulate secondary task insert failure)
    orig_ensure = DepartmentTaskService.ensure_task_for_assignment

    def _fail_secondary(**kwargs):
        if kwargs.get("department_id") == elec_id:
            raise RuntimeError("Simulated MongoDB write failure on secondary task")
        return orig_ensure(**kwargs)

    monkeypatch.setattr(DepartmentTaskService, "ensure_task_for_assignment", staticmethod(_fail_secondary))
    part_res = client.post("/api/client/complaints", headers={"Authorization": f"Bearer {citizen_token}"}, json={
        "title": "Electrical cable fire Emergency Test 9",
        "description": "High voltage cable fire during partial failure simulation.",
    })
    assert part_res.status_code == 201
    cid9 = part_res.json["complaint_id"]
    assert part_res.json["routing_partial_failure"] is True
    assert part_res.json["emergency_response_continuity"] is True
    # No silent partial ASSIGNED status: moved to EMERGENCY_REVIEW & primary task preserved without duplicates
    assert part_res.json["status"] == "EMERGENCY_REVIEW"
    assert mongo_db.department_tasks.count_documents({"complaint_id": cid9}) == 1
    assert any(n.get("complaint_id") == cid9 and "Partial Shared" in (n.get("title") or "") for n in client.get("/api/admin/notifications", headers={"Authorization": f"Bearer {admin_token}"}).json["notifications"])

    # Suppress unused variable warnings cleanly
    assert police_id
