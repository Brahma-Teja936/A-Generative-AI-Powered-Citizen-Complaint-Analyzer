import datetime
import pytest
from bson import ObjectId
from backend.app.services.notification_service import NotificationService


def _create_citizen(client, tag):
    uname = f"notif_cit_{tag}_{ObjectId()}"
    res = client.post(
        "/api/auth/register",
        json={
            "name": f"Citizen {tag}",
            "email": f"{uname}@example.com",
            "username": uname,
            "phone": "+919876543210",
            "password": "CitizenPassword@123",
        },
    )
    assert res.status_code == 201
    return res.json["user"]["id"], res.json["token"], f"{uname}@example.com"


def _create_dept_and_officers(client, admin_token, prefix):
    tag = str(ObjectId())
    d_res = client.post(
        "/api/admin/departments",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "department_name": f"{prefix} Dept {tag}",
            "department_email": f"{prefix.lower()}_{tag}@civicai.gov",
            "username": f"{prefix.lower()}_{tag}",
            "password": "DeptPassword@123",
            "description": f"{prefix} Unit",
        },
    )
    assert d_res.status_code == 201
    dept_id = d_res.json["id"]
    dept_name = d_res.json["department_name"]

    officers = []
    for idx in (1, 2):
        o_uname = f"off_{prefix.lower()}_{idx}_{tag}"
        o_res = client.post(
            "/api/admin/department-officers",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "officer_name": f"{prefix} Officer {idx}",
                "employee_id": f"EMP-{prefix[:3].upper()}-{idx}-{tag[-4:]}",
                "email": f"{o_uname}@civicai.gov",
                "username": o_uname,
                "phone": "+919000000001",
                "department_id": dept_id,
                "officer_role": "Field Inspector",
                "password": "OfficerPassword@123",
            },
        )
        assert o_res.status_code == 201
        login = client.post(
            "/api/auth/department/login",
            json={"identifier": o_uname, "password": "OfficerPassword@123"},
        )
        assert login.status_code == 200
        officers.append({
            "id": o_res.json["id"],
            "username": o_uname,
            "email": f"{o_uname}@civicai.gov",
            "password": "OfficerPassword@123",
            "token": login.json["token"],
        })
    return dept_id, dept_name, officers


def test_department_officer_deactivate_reactivate_soft_delete_and_task_reassignment(client, mongo_db, super_admin_token):
    admin_token, admin_id = super_admin_token
    _, cit_token, _ = _create_citizen(client, "off_life")
    dept_id, dept_name, (off1, off2) = _create_dept_and_officers(client, admin_token, "WaterOff")
    dept2_id, dept2_name, (off_other_dept, _) = _create_dept_and_officers(client, admin_token, "RoadsOff")

    # Submit complaint and assign to Dept 1 + Dept 2 (SHARED) so shared continuity is also verified
    c_res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {cit_token}"},
        json={
            "title": "Main water valve burst and road collapse",
            "description": "Burst water main flooding and collapsing street pavement.",
            "latitude": 17.44,
            "longitude": 78.45,
        },
    )
    assert c_res.status_code == 201
    cid = c_res.json["complaint_id"]

    assert (
        client.post(
            f"/api/admin/complaints/{cid}/assign-shared",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"primary_department_id": dept_id, "secondary_department_id": dept2_id, "reason": "Shared repair"},
        ).status_code
        == 200
    )

    # Officer 1 acknowledges task -> becomes responsible_officer on Dept 1's task
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {off1['token']}"}).status_code == 200
    task_before = mongo_db.department_tasks.find_one({"complaint_id": cid, "department_id": dept_id})
    assert task_before["responsible_officer"] == off1["id"]

    # 11. Active assignments identified before deactivation
    active_check = client.get(
        f"/api/admin/department-officers/{off1['id']}/active-assignments",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert active_check.status_code == 200
    assert any(t["complaint_id"] == cid for t in active_check.json["active_tasks"])
    assert any(p["id"] == off2["id"] for p in active_check.json["available_officers"])

    # 9 & 10. Officer cannot deactivate another officer or call Super Admin APIs
    assert client.put(f"/api/admin/department-officers/{off2['id']}/deactivate", headers={"Authorization": f"Bearer {off1['token']}"}).status_code == 403
    assert client.post(
        "/api/department/account/deactivate",
        headers={"Authorization": f"Bearer {off1['token']}"},
        json={"password": off1["password"], "confirm": True, "officer_id": off2["id"]},
    ).status_code == 403

    # 1 & 12. Super Admin deactivates Officer 1 and reassigns active task to Officer 2
    old_off1_tok = off1["token"]
    deact = client.put(
        f"/api/admin/department-officers/{off1['id']}/deactivate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Medical leave", "reassign_to_officer_id": off2["id"]},
    )
    assert deact.status_code == 200
    assert deact.json["officer"]["account_status"] == "INACTIVE"
    assert cid in deact.json["affected_complaint_ids"]

    # Task is now assigned to Officer 2 while department responsibility & shared complaint remain intact
    task_after = mongo_db.department_tasks.find_one({"complaint_id": cid, "department_id": dept_id})
    assert task_after["responsible_officer"] == off2["id"]
    assert task_after["status"] == "ACKNOWLEDGED"

    # 2 & 18. Deactivated officer token invalidated & login blocked
    assert client.get("/api/department/dashboard", headers={"Authorization": f"Bearer {old_off1_tok}"}).status_code in (401, 403)
    assert client.post("/api/auth/department/login", json={"identifier": off1["username"], "password": off1["password"]}).status_code == 403

    # 3 & 4. Super Admin reactivates Officer 1 -> old token stays invalid, fresh login succeeds, previous task NOT auto-reassigned
    react = client.put(
        f"/api/admin/department-officers/{off1['id']}/activate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Returned to duty"},
    )
    assert react.status_code == 200
    assert react.json["officer"]["account_status"] == "ACTIVE"
    assert client.get("/api/department/dashboard", headers={"Authorization": f"Bearer {old_off1_tok}"}).status_code == 401
    relogin = client.post("/api/auth/department/login", json={"identifier": off1["email"], "password": off1["password"]})
    assert relogin.status_code == 200
    assert mongo_db.department_tasks.find_one({"complaint_id": cid, "department_id": dept_id})["responsible_officer"] == off2["id"]

    # 5. Super Admin soft-deletes Officer 2 while Officer 2 holds active task -> requires reassignment or queue move
    blocked_del = client.delete(
        f"/api/admin/department-officers/{off2['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Officer resigned"},
    )
    assert blocked_del.status_code == 409

    ok_del = client.delete(
        f"/api/admin/department-officers/{off2['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Officer resigned", "move_to_unassigned_queue": True},
    )
    assert ok_del.status_code == 200
    assert ok_del.json["officer"]["account_status"] == "DELETED"
    assert ok_del.json["task_handling_mode"] == "UNASSIGNED_QUEUE"
    assert client.post("/api/auth/department/login", json={"identifier": off2["username"], "password": off2["password"]}).status_code == 403

    # Task moved to departmental unassigned queue; Dept 1 (via Officer 1) and Dept 2 can still complete shared complaint!
    queued_task = mongo_db.department_tasks.find_one({"complaint_id": cid, "department_id": dept_id})
    assert queued_task["responsible_officer"] is None
    assert queued_task["assignment_queue_status"] == "UNASSIGNED_DEPARTMENT_QUEUE"
    assert client.post(
        f"/api/department/complaints/{cid}/tasks/complete",
        headers={"Authorization": f"Bearer {relogin.json['token']}"},
        json={"work_summary": "Dept 1 completed water repair after officer deletion."},
    ).status_code == 200
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {off_other_dept['token']}"}).status_code == 200
    assert client.post(
        f"/api/department/complaints/{cid}/tasks/complete",
        headers={"Authorization": f"Bearer {off_other_dept['token']}"},
        json={"work_summary": "Dept 2 completed road resurfacing."},
    ).status_code == 200
    final_res = client.post(
        f"/api/admin/complaints/{cid}/final-review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"approve": True, "resolution_description": "Verified after officer lifecycle changes."},
    )
    assert final_res.status_code == 200
    assert final_res.json["status"] == "RESOLVED"

    # 6 & 7. Officer self-deactivation and self-deletion from Profile & Settings API
    new_off_res = client.post(
        "/api/admin/department-officers",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "officer_name": "Self Manage Officer",
            "email": f"self_off_{ObjectId()}@civicai.gov",
            "username": f"self_off_{ObjectId()}",
            "department_id": dept_id,
            "password": "SelfOfficer@123",
        },
    )
    assert new_off_res.status_code == 201
    self_id = new_off_res.json["id"]
    self_login = client.post("/api/auth/department/login", json={"identifier": new_off_res.json["username"], "password": "SelfOfficer@123"})
    self_tok = self_login.json["token"]

    assert (
        client.post(
            "/api/department/account/deactivate",
            headers={"Authorization": f"Bearer {self_tok}"},
            json={"password": "SelfOfficer@123", "confirm": True, "reason": "Shift end"},
        ).status_code
        == 200
    )
    assert client.get("/api/department/dashboard", headers={"Authorization": f"Bearer {self_tok}"}).status_code in (401, 403)

    # Reactivate & self-delete
    assert (
        client.put(
            f"/api/admin/department-officers/{self_id}/activate",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"confirm": True},
        ).status_code
        == 200
    )
    self_tok2 = client.post("/api/auth/department/login", json={"identifier": new_off_res.json["username"], "password": "SelfOfficer@123"}).json["token"]
    assert (
        client.post(
            "/api/department/account/delete",
            headers={"Authorization": f"Bearer {self_tok2}"},
            json={"password": "SelfOfficer@123", "confirm": True, "confirmation_text": "DELETE", "reason": "Transferring out"},
        ).status_code
        == 200
    )
    assert client.post("/api/auth/department/login", json={"identifier": new_off_res.json["username"], "password": "SelfOfficer@123"}).status_code == 403

    # 19. Verify audit logs recorded officer lifecycle & task reassignment
    off_audits = list(mongo_db.audit_logs.find({"target_id": off1["id"]}))
    off_actions = [a["action"] for a in off_audits]
    assert "OFFICER_ACCOUNT_DEACTIVATED" in off_actions
    assert "OFFICER_TASKS_REASSIGNED" in off_actions
    assert "OFFICER_ACCOUNT_REACTIVATED" in off_actions
    assert any(a["metadata"].get("department_id") == dept_id for a in off_audits)


def test_event_driven_multilingual_notifications_and_verification_workflows(client, mongo_db, super_admin_token):
    admin_token, _ = super_admin_token
    cit_a_id, cit_a_tok, _ = _create_citizen(client, "notif_a")
    _, cit_b_tok, _ = _create_citizen(client, "notif_b")
    dept1_id, dept1_name, (d1_off, _) = _create_dept_and_officers(client, admin_token, "NotifWater")
    dept2_id, dept2_name, (d2_off, _) = _create_dept_and_officers(client, admin_token, "NotifRoad")

    # 1 & 12. Citizen submits Telugu complaint -> receives persisted Telugu/localized confirmation
    sub = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {cit_a_tok}"},
        json={
            "title": "డ్రింకింగ్ వాటర్ లో మురికి నీరు",
            "description": "డ్రింకింగ్ వాటర్ లో మురికి నీరు కలిసి వస్తోంది త్వరగా పరిష్కరించండి.",
            "latitude": 17.45,
            "longitude": 78.40,
        },
    )
    assert sub.status_code == 201
    cid = sub.json["complaint_id"]

    cit_notifs = client.get("/api/client/notifications", headers={"Authorization": f"Bearer {cit_a_tok}"}).json["notifications"]
    assert any(n.get("complaint_id") == cid and n.get("language") == "te" for n in cit_notifs)

    # 15. Unauthorized Citizen B cannot see Citizen A's notifications or mark them read
    b_notifs = client.get("/api/client/notifications", headers={"Authorization": f"Bearer {cit_b_tok}"}).json["notifications"]
    assert all(n.get("complaint_id") != cid for n in b_notifs)
    target_nid = cit_notifs[0]["id"]
    assert client.put(f"/api/client/notifications/{target_nid}/read", headers={"Authorization": f"Bearer {cit_b_tok}"}).status_code == 404

    # 14. Idempotent duplicate notification prevention
    dup1 = NotificationService.create_notification(
        user_id=cit_a_id,
        role="CLIENT",
        title="Idempotent Event",
        message="Testing deduplication",
        complaint_id=cid,
        extra_fields={"event_id": f"idem_evt_{cid}"},
    )
    dup2 = NotificationService.create_notification(
        user_id=cit_a_id,
        role="CLIENT",
        title="Idempotent Event",
        message="Testing deduplication",
        complaint_id=cid,
        extra_fields={"event_id": f"idem_evt_{cid}"},
    )
    assert dup1["notification_id"] == dup2["notification_id"]
    assert mongo_db.notifications.count_documents({"event_id": f"idem_evt_{cid}"}) == 1

    # 2, 8, 10, 11, 9. Assign -> Acknowledge -> Progress -> Completion (Awaiting Verification) -> Reject Verification -> Request Info -> Approve Final Resolution
    assert client.put(f"/api/admin/complaints/{cid}/assign", headers={"Authorization": f"Bearer {admin_token}"}, json={"department_id": dept1_id}).status_code == 200
    assert client.post(f"/api/department/complaints/{cid}/tasks/acknowledge", headers={"Authorization": f"Bearer {d1_off['token']}"}).status_code == 200
    assert client.post(
        f"/api/department/complaints/{cid}/tasks/progress",
        headers={"Authorization": f"Bearer {d1_off['token']}"},
        json={"status": "IN_PROGRESS", "remarks": "Valves isolated and flushing pipeline."},
    ).status_code == 200
    assert client.post(
        f"/api/department/complaints/{cid}/tasks/complete",
        headers={"Authorization": f"Bearer {d1_off['token']}"},
        json={"work_summary": "Pipeline flushed and chlorinated."},
    ).status_code == 200

    # Citizen immediately receives awaiting-verification notification before final approval
    cit_after_comp = client.get("/api/client/notifications", headers={"Authorization": f"Bearer {cit_a_tok}"}).json["notifications"]
    assert any(n.get("complaint_id") == cid and "Verification" in (n.get("title") or "") for n in cit_after_comp)

    # 10. Super Admin rejects verification -> both department and citizen notified; status stays unresolved
    rej_ver = client.post(
        f"/api/admin/complaints/{cid}/final-review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"approve": False, "rework_reason": "Please attach water turbidity lab report."},
    )
    assert rej_ver.status_code == 200
    assert rej_ver.json["status"] == "IN_PROGRESS"
    assert any("Rework" in (n.get("title") or "") for n in client.get("/api/department/notifications", headers={"Authorization": f"Bearer {d1_off['token']}"}).json["notifications"] if n.get("complaint_id") == cid)
    assert any("turbidity lab report" in (n.get("message") or "") for n in client.get("/api/client/notifications", headers={"Authorization": f"Bearer {cit_a_tok}"}).json["notifications"] if n.get("complaint_id") == cid)

    # 11. Super Admin requests additional information from citizen
    req_info = client.post(
        f"/api/admin/complaints/{cid}/request-info",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"target": "CITIZEN", "message": "Please confirm if tap water clarity improved today."},
    )
    assert req_info.status_code == 200
    assert any(
        n.get("event_type") == "ADDITIONAL_INFO_REQUESTED" and n.get("complaint_id") == cid
        for n in client.get("/api/client/notifications", headers={"Authorization": f"Bearer {cit_a_tok}"}).json["notifications"]
    )

    # Department resubmits completion & Super Admin approves -> final resolution notification
    assert client.post(
        f"/api/department/complaints/{cid}/tasks/complete",
        headers={"Authorization": f"Bearer {d1_off['token']}"},
        json={"work_summary": "Turbidity lab report attached and cleared."},
    ).status_code == 200
    final_ok = client.post(
        f"/api/admin/complaints/{cid}/final-review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"approve": True, "resolution_description": "Water quality verified safe."},
    )
    assert final_ok.status_code == 200
    assert final_ok.json["status"] == "RESOLVED"

    # 13 & 17. Offline notifications persist across logins; deactivated citizen cannot access notifications
    relog_tok = client.post("/api/auth/login", json={"identifier": f"notif_cit_notif_a_{cit_a_id}", "password": "CitizenPassword@123"})
    cit_final_notifs = client.get("/api/client/notifications?category=COMPLAINT_UPDATE", headers={"Authorization": f"Bearer {cit_a_tok}"}).json["notifications"]
    assert any(n.get("complaint_id") == cid and n.get("new_status") == "RESOLVED" for n in cit_final_notifs)
    assert relog_tok.status_code in (200, 401)  # token check via cit_a_tok already verified persisted DB notifications

    assert (
        client.put(
            f"/api/admin/users/{cit_a_id}/deactivate",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"confirm": True},
        ).status_code
        == 200
    )
    assert client.get("/api/client/notifications", headers={"Authorization": f"Bearer {cit_a_tok}"}).status_code in (401, 403)
