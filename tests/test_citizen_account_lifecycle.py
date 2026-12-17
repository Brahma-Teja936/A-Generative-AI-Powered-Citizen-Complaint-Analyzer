import pytest
from bson import ObjectId
from backend.app.extensions import hash_password


def _register_citizen(client, tag):
    uname = f"cit_{tag}_{ObjectId()}"
    email = f"{uname}@example.com"
    password = "CitizenPassword@123"
    res = client.post(
        "/api/auth/register",
        json={
            "name": f"Citizen {tag}",
            "email": email,
            "username": uname,
            "phone": "+919876543210",
            "password": password,
        },
    )
    assert res.status_code == 201
    return {
        "id": res.json["user"]["id"],
        "email": email,
        "username": uname,
        "password": password,
        "token": res.json["token"],
    }


def _create_dept(client, admin_token, name_prefix):
    tag = str(ObjectId())
    res = client.post(
        "/api/admin/departments",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "department_name": f"{name_prefix} {tag}",
            "department_email": f"{name_prefix.lower()}_{tag}@civicai.gov",
            "username": f"{name_prefix.lower()}_{tag}",
            "password": "DeptPassword@123",
            "description": f"{name_prefix} Department",
        },
    )
    assert res.status_code == 201
    dept_id = res.json["id"]
    login_res = client.post(
        "/api/auth/department/login",
        json={"identifier": f"{name_prefix.lower()}_{tag}", "password": "DeptPassword@123"},
    )
    assert login_res.status_code == 200
    return dept_id, login_res.json["token"], res.json["department_name"]


def test_super_admin_deactivate_reactivate_and_soft_delete_citizen(client, mongo_db, super_admin_token):
    admin_token, admin_id = super_admin_token
    cit = _register_citizen(client, "admin_flow")
    old_token = cit["token"]

    # Active citizen appears in Registered Citizens Directory with ACTIVE status
    dir_res = client.get("/api/admin/users", headers={"Authorization": f"Bearer {admin_token}"})
    assert dir_res.status_code == 200
    row = next(u for u in dir_res.json if u["id"] == cit["id"])
    assert row["account_status"] == "ACTIVE"
    assert row["active"] is True

    # 1. Super Admin deactivates active citizen
    deact_res = client.put(
        f"/api/admin/users/{cit['id']}/deactivate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Policy hold verification"},
    )
    assert deact_res.status_code == 200
    assert deact_res.json["user"]["account_status"] == "INACTIVE"
    assert deact_res.json["user"]["active"] is False
    assert deact_res.json["user"]["deactivated_by"] == admin_id

    # 14. Active session / token immediately invalidated
    prof_blocked = client.get("/api/client/profile", headers={"Authorization": f"Bearer {old_token}"})
    assert prof_blocked.status_code in (401, 403)
    sess = mongo_db.user_sessions.find_one({"user_id": cit["id"]})
    assert sess is not None and sess["revoked"] is True

    # 2. Deactivated citizen cannot log in
    login_blocked = client.post(
        "/api/auth/login",
        json={"identifier": cit["email"], "password": cit["password"]},
    )
    assert login_blocked.status_code == 403

    # Repeated deactivation rejected cleanly
    re_deact = client.put(
        f"/api/admin/users/{cit['id']}/deactivate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True},
    )
    assert re_deact.status_code == 409

    # 3. Super Admin reactivates deactivated citizen
    react_res = client.put(
        f"/api/admin/users/{cit['id']}/activate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Verified identity"},
    )
    assert react_res.status_code == 200
    assert react_res.json["user"]["account_status"] == "ACTIVE"
    assert react_res.json["user"]["active"] is True
    assert react_res.json["user"]["reactivated_by"] == admin_id

    # Old pre-deactivation token must NOT work after reactivation
    old_after_react = client.get("/api/client/profile", headers={"Authorization": f"Bearer {old_token}"})
    assert old_after_react.status_code == 401

    # 4. Reactivated citizen can log in again with a fresh session
    relogin = client.post(
        "/api/auth/login",
        json={"identifier": cit["username"], "password": cit["password"]},
    )
    assert relogin.status_code == 200
    new_token = relogin.json["token"]
    assert client.get("/api/client/profile", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200

    # 5. Super Admin soft-deletes citizen
    del_res = client.delete(
        f"/api/admin/users/{cit['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Citizen requested administrative removal"},
    )
    assert del_res.status_code == 200
    assert del_res.json["user"]["account_status"] == "DELETED"
    assert del_res.json["user"]["active"] is False
    assert del_res.json["user"]["deleted_by"] == admin_id
    assert del_res.json["user"]["deletion_reason"] == "Citizen requested administrative removal"

    # Record remains in DB (soft delete, not physical delete)
    db_user = mongo_db.users.find_one({"_id": ObjectId(cit["id"])})
    assert db_user is not None
    assert db_user["account_status"] == "DELETED"
    assert db_user.get("deleted_at") is not None

    # 8. Deleted citizen cannot use old token, cannot log in, and cannot be reactivated
    assert client.get("/api/client/profile", headers={"Authorization": f"Bearer {new_token}"}).status_code in (401, 403)
    assert client.post("/api/auth/login", json={"identifier": cit["email"], "password": cit["password"]}).status_code == 403
    assert (
        client.put(
            f"/api/admin/users/{cit['id']}/activate",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"confirm": True},
        ).status_code
        == 409
    )


def test_citizen_self_deactivate_and_self_delete_with_security_checks(client, mongo_db, super_admin_token):
    admin_token, _ = super_admin_token
    cit_a = _register_citizen(client, "self_deact")
    cit_b = _register_citizen(client, "self_del")

    # Wrong password rejected
    bad_pw = client.post(
        "/api/client/account/deactivate",
        headers={"Authorization": f"Bearer {cit_a['token']}"},
        json={"password": "WrongPassword!", "confirm": True},
    )
    assert bad_pw.status_code == 401

    # Missing confirmation rejected
    no_confirm = client.post(
        "/api/client/account/deactivate",
        headers={"Authorization": f"Bearer {cit_a['token']}"},
        json={"password": cit_a["password"], "confirm": False},
    )
    assert no_confirm.status_code == 400

    # 9. IDOR: Citizen A cannot target Citizen B's ID
    idor_deact = client.post(
        "/api/client/account/deactivate",
        headers={"Authorization": f"Bearer {cit_a['token']}"},
        json={"password": cit_a["password"], "confirm": True, "user_id": cit_b["id"]},
    )
    assert idor_deact.status_code == 403

    # 6. Citizen A deactivates own account
    ok_deact = client.post(
        "/api/client/account/deactivate",
        headers={"Authorization": f"Bearer {cit_a['token']}"},
        json={"password": cit_a["password"], "confirm": True, "reason": "Taking a break"},
    )
    assert ok_deact.status_code == 200
    assert ok_deact.json["user"]["account_status"] == "INACTIVE"
    assert client.get("/api/client/profile", headers={"Authorization": f"Bearer {cit_a['token']}"}).status_code in (401, 403)
    assert client.post("/api/auth/login", json={"identifier": cit_a["email"], "password": cit_a["password"]}).status_code == 403

    # Citizen B delete: wrong password and wrong confirmation text rejected
    assert (
        client.post(
            "/api/client/account/delete",
            headers={"Authorization": f"Bearer {cit_b['token']}"},
            json={"password": "Wrong!", "confirm": True, "confirmation_text": "DELETE"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/client/account/delete",
            headers={"Authorization": f"Bearer {cit_b['token']}"},
            json={"password": cit_b["password"], "confirm": True, "confirmation_text": "NOPE"},
        ).status_code
        == 400
    )

    # 7. Citizen B self-deletes own account
    ok_del = client.post(
        "/api/client/account/delete",
        headers={"Authorization": f"Bearer {cit_b['token']}"},
        json={
            "password": cit_b["password"],
            "confirm": True,
            "confirmation_text": "DELETE",
            "reason": "Moving out of city",
        },
    )
    assert ok_del.status_code == 200
    assert ok_del.json["user"]["account_status"] == "DELETED"

    # Revoked token cannot access client endpoints or submit complaints
    assert client.get("/api/client/dashboard", headers={"Authorization": f"Bearer {cit_b['token']}"}).status_code in (401, 403)
    assert (
        client.post(
            "/api/client/complaints",
            headers={"Authorization": f"Bearer {cit_b['token']}"},
            json={"title": "After delete", "description": "Should fail"},
        ).status_code
        in (401, 403)
    )
    assert client.post("/api/auth/login", json={"identifier": cit_b["email"], "password": cit_b["password"]}).status_code == 403


def test_rbac_blocks_citizen_and_sub_admin_from_super_admin_user_management(client, super_admin_token):
    admin_token, _ = super_admin_token
    cit = _register_citizen(client, "rbac_target")
    cit_other = _register_citizen(client, "rbac_actor")

    # Create sub-admin WITH MANAGE_USERS permission (must still be blocked from Super Admin-only lifecycle mutations)
    sub_uname = f"sub_mgr_{ObjectId()}"
    sub_res = client.post(
        "/api/admin/admins",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "name": "User Viewer Admin",
            "email": f"{sub_uname}@civicai.gov",
            "username": sub_uname,
            "password": "AdminPassword@123",
            "permissions": ["MANAGE_USERS", "VIEW_AUDIT_LOGS"],
        },
    )
    assert sub_res.status_code == 201
    sub_login = client.post("/api/auth/admin/login", json={"identifier": sub_uname, "password": "AdminPassword@123"})
    assert sub_login.status_code == 200
    sub_token = sub_login.json["token"]

    # Sub-admin can view directory
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {sub_token}"}).status_code == 200

    # 10. Citizens and non-Super Admins cannot deactivate, reactivate, or delete citizens
    for tok in (cit_other["token"], sub_token):
        assert client.put(f"/api/admin/users/{cit['id']}/deactivate", headers={"Authorization": f"Bearer {tok}"}).status_code == 403
        assert client.put(f"/api/admin/users/{cit['id']}/activate", headers={"Authorization": f"Bearer {tok}"}).status_code == 403
        assert client.delete(f"/api/admin/users/{cit['id']}", headers={"Authorization": f"Bearer {tok}"}).status_code == 403


def test_complaints_shared_and_sequential_workflows_preserved_after_citizen_deletion(client, mongo_db, super_admin_token):
    admin_token, _ = super_admin_token
    cit = _register_citizen(client, "preserve_cmp")
    dept1_id, dept1_tok, dept1_name = _create_dept(client, admin_token, "WaterPreserve")
    dept2_id, dept2_tok, dept2_name = _create_dept(client, admin_token, "RoadPreserve")

    # Submit multilingual / regular complaint 1 (for SHARED workflow)
    c1_res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {cit['token']}"},
        json={
            "title": "Water pipe burst and road cave-in",
            "description": "Main water line burst flooding and damaging the asphalt road.",
            "latitude": 17.41,
            "longitude": 78.49,
        },
    )
    assert c1_res.status_code == 201
    cid_shared = c1_res.json["complaint_id"]

    # Submit complaint 2 (for SEQUENTIAL workflow)
    c2_res = client.post(
        "/api/client/complaints",
        headers={"Authorization": f"Bearer {cit['token']}"},
        json={
            "title": "Drainage overflow damaging street",
            "description": "Blocked stormwater drain overflowing onto street.",
            "latitude": 17.42,
            "longitude": 78.50,
        },
    )
    assert c2_res.status_code == 201
    cid_seq = c2_res.json["complaint_id"]

    # Assign SHARED and SEQUENTIAL workflows before citizen deletion
    sh_assign = client.post(
        f"/api/admin/complaints/{cid_shared}/assign-shared",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"primary_department_id": dept1_id, "secondary_department_id": dept2_id, "reason": "Joint utility repair"},
    )
    assert sh_assign.status_code == 200

    seq_assign = client.post(
        f"/api/admin/complaints/{cid_seq}/assign-sequential",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"primary_department_id": dept1_id, "secondary_department_id": dept2_id, "reason": "Pipe first then road"},
    )
    assert seq_assign.status_code == 200

    # Citizen soft-deletes their account
    del_res = client.post(
        "/api/client/account/delete",
        headers={"Authorization": f"Bearer {cit['token']}"},
        json={"password": cit["password"], "confirm": True, "confirmation_text": "DELETE"},
    )
    assert del_res.status_code == 200

    # 11. Super Admin retains full access to preserved complaints & original citizen reference
    adm_c1 = client.get(f"/api/admin/complaints/{cid_shared}", headers={"Authorization": f"Bearer {admin_token}"})
    assert adm_c1.status_code == 200
    assert adm_c1.json["submitted_by"] == cit["id"]
    assert adm_c1.json["original_text"] == "Main water line burst flooding and damaging the asphalt road."
    assert adm_c1.json.get("translated_text_en")

    # 12 & 13. Both shared departments retain access and complete tasks without interruption
    d1_view = client.get(f"/api/department/complaints/{cid_shared}", headers={"Authorization": f"Bearer {dept1_tok}"})
    d2_view = client.get(f"/api/department/complaints/{cid_shared}", headers={"Authorization": f"Bearer {dept2_tok}"})
    assert d1_view.status_code == 200
    assert d2_view.status_code == 200

    for d_tok in (dept1_tok, dept2_tok):
        assert client.post(
            f"/api/department/complaints/{cid_shared}/tasks/acknowledge",
            headers={"Authorization": f"Bearer {d_tok}"},
        ).status_code == 200
        comp_res = client.post(
            f"/api/department/complaints/{cid_shared}/tasks/complete",
            headers={"Authorization": f"Bearer {d_tok}"},
            json={
                "work_summary": "Completed assigned restoration after citizen deletion.",
                "remarks": "Repaired utility infrastructure and verified",
            },
        )
        assert comp_res.status_code == 200

    final_shared = client.post(
        f"/api/admin/complaints/{cid_shared}/final-review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"approve": True, "resolution_description": "Joint repair verified."},
    )
    assert final_shared.status_code == 200
    assert final_shared.json["status"] == "RESOLVED"

    # Sequential workflow continues cleanly: dept1 completes -> admin transfers to dept2 -> dept2 completes
    assert client.post(
        f"/api/department/complaints/{cid_seq}/tasks/acknowledge",
        headers={"Authorization": f"Bearer {dept1_tok}"},
    ).status_code == 200
    seq_d1 = client.post(
        f"/api/department/complaints/{cid_seq}/tasks/complete",
        headers={"Authorization": f"Bearer {dept1_tok}"},
        json={
            "work_summary": "Primary drainage cleared.",
            "remarks": "Cleared drain line; ready for road resurfacing",
        },
    )
    assert seq_d1.status_code == 200

    seq_xfer = client.post(
        f"/api/admin/complaints/{cid_seq}/sequential-decision",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"action": "TRANSFER_TO_SECONDARY", "reason": "Proceed to road repair"},
    )
    assert seq_xfer.status_code == 200

    assert client.post(
        f"/api/department/complaints/{cid_seq}/tasks/acknowledge",
        headers={"Authorization": f"Bearer {dept2_tok}"},
    ).status_code == 200
    seq_d2 = client.post(
        f"/api/department/complaints/{cid_seq}/tasks/complete",
        headers={"Authorization": f"Bearer {dept2_tok}"},
        json={
            "work_summary": "Road surface restored.",
            "remarks": "Resurfaced asphalt and verified",
        },
    )
    assert seq_d2.status_code == 200

    final_seq = client.post(
        f"/api/admin/complaints/{cid_seq}/final-review",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"approve": True, "resolution_description": "Sequential workflow completed."},
    )
    assert final_seq.status_code == 200
    assert final_seq.json["status"] == "RESOLVED"


def test_audit_logs_capture_all_lifecycle_and_unauthorized_events(client, mongo_db, super_admin_token):
    admin_token, admin_id = super_admin_token
    cit = _register_citizen(client, "audit_check")
    cit_other = _register_citizen(client, "audit_other")

    client.put(
        f"/api/admin/users/{cit['id']}/deactivate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Audit deactivate"},
    )
    client.put(
        f"/api/admin/users/{cit['id']}/activate",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Audit reactivate"},
    )
    client.put(
        f"/api/admin/users/{cit['id']}/deactivate",
        headers={"Authorization": f"Bearer {cit_other['token']}"},
        json={"confirm": True},
    )
    client.delete(
        f"/api/admin/users/{cit['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"confirm": True, "reason": "Audit delete"},
    )

    # 15. Verify audit logs via API & DB
    logs_res = client.get("/api/admin/audit-logs?page=1&page_size=50", headers={"Authorization": f"Bearer {admin_token}"})
    assert logs_res.status_code == 200

    target_logs = list(mongo_db.audit_logs.find({"target_id": cit["id"]}))
    actions = [l["action"] for l in target_logs]
    assert "CITIZEN_ACCOUNT_DEACTIVATED" in actions
    assert "CITIZEN_ACCOUNT_REACTIVATED" in actions
    assert "CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT" in actions
    assert "CITIZEN_ACCOUNT_DELETED" in actions

    deact_log = next(l for l in target_logs if l["action"] == "CITIZEN_ACCOUNT_DEACTIVATED")
    assert deact_log["metadata"]["citizen_id"] == cit["id"]
    assert deact_log["metadata"]["actor_id"] == admin_id
    assert deact_log["metadata"]["actor_role"] == "SUPER_ADMIN"
    assert deact_log["metadata"]["previous_account_status"] == "ACTIVE"
    assert deact_log["metadata"]["new_account_status"] == "INACTIVE"
    assert deact_log["metadata"]["reason"] == "Audit deactivate"
    assert deact_log.get("timestamp") is not None
