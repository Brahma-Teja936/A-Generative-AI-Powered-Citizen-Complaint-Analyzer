import os
import re
import json
import datetime
from flask import Blueprint, request, jsonify, g
from bson import ObjectId
from backend.app.extensions import Database, serialize_doc, hash_password
from backend.app.middleware.auth import jwt_required, roles_required, permissions_required, ALL_ADMIN_PERMISSIONS
from backend.app.services.account_service import AccountService, serialize_safe_user
from backend.app.services.department_officer_service import DepartmentOfficerService
from backend.app.services.complaint_service import ComplaintService
from backend.app.services.department_service import DepartmentService
from backend.app.services.analytics_service import AnalyticsService
from backend.app.services.notification_service import NotificationService
from backend.app.services.handover_service import HandoverService
from backend.app.services.recovery_service import RecoveryService
from backend.app.services.task_service import DepartmentTaskService
from backend.app.utils.audit import log_audit
from backend.app.utils.helpers import parse_pagination
from backend.config import Config

admin_bp = Blueprint("admin", __name__)

# --- DASHBOARD & ANALYTICS ---

@admin_bp.route("/dashboard", methods=["GET"])
@roles_required("ADMIN", "SUPER_ADMIN")
def get_dashboard():
    summary = AnalyticsService.get_dashboard_summary()
    breakdowns = AnalyticsService.get_breakdowns()
    return jsonify({
        "summary": summary,
        "breakdowns": breakdowns
    }), 200

@admin_bp.route("/analytics", methods=["GET"])
@permissions_required("VIEW_ANALYTICS")
def get_analytics():
    summary = AnalyticsService.get_dashboard_summary()
    breakdowns = AnalyticsService.get_breakdowns()
    return jsonify({
        "summary": summary,
        "breakdowns": breakdowns
    }), 200

@admin_bp.route("/department-insights", methods=["GET"])
@permissions_required("VIEW_ANALYTICS")
def get_department_insights():
    insights = AnalyticsService.get_department_insights()
    return jsonify(insights), 200

# --- COMPLAINTS MANAGEMENT ---

@admin_bp.route("/complaints", methods=["GET"])
@permissions_required("VIEW_COMPLAINTS")
def list_complaints():
    HandoverService.check_and_escalate_overdue_handovers()
    DepartmentTaskService.check_and_escalate_overdue_tasks()
    page, page_size = parse_pagination(request.args, default_page=1, default_size=20)
    status = request.args.get("status")
    severity = request.args.get("severity")
    priority = request.args.get("priority")
    urgency = request.args.get("urgency")
    department = request.args.get("department")
    queue = (request.args.get("queue") or "").strip().upper()
    routing_strategy = (request.args.get("routing_strategy") or "").strip().upper()
    search = (request.args.get("search") or "").strip()

    query = {}
    if status and status != "ALL":
        query["status"] = status
    if severity and severity != "ALL":
        query["severity"] = severity
    if priority and priority != "ALL":
        query["priority"] = priority
    if urgency and urgency != "ALL":
        query["urgency"] = urgency
    if department and department != "ALL":
        query["department"] = {"$regex": re.escape(department), "$options": "i"}
    if routing_strategy and routing_strategy != "ALL":
        query["routing_strategy"] = routing_strategy
    if queue == "PENDING_ASSIGNMENT":
        query["status"] = {"$in": ["SUBMITTED", "UNDER_REVIEW"]}
        query["emergency_review_required"] = {"$ne": True}
    elif queue == "SHARED":
        query["routing_strategy"] = "SHARED"
    elif queue == "EMERGENCY_REVIEW":
        query["emergency_review_required"] = True
    elif queue == "AWAITING_REVIEW":
        query["status"] = "AWAITING_SUPER_ADMIN_REVIEW"
    elif queue == "TRANSFERS":
        query["$or"] = [
            {"handover_status": {"$in": ["Transfer Pending Acknowledgement", "Acknowledgement Overdue", "Reassignment Required", "Acceptance Rejected"]}},
            {"reroute_request_status": "PENDING_ADMIN_APPROVAL"},
        ]
    if search:
        safe_search = re.escape(search)
        query["$or"] = [
            {"complaint_id": {"$regex": safe_search, "$options": "i"}},
            {"title": {"$regex": safe_search, "$options": "i"}},
            {"original_text": {"$regex": safe_search, "$options": "i"}},
            {"translated_text_en": {"$regex": safe_search, "$options": "i"}},
            {"location.address": {"$regex": safe_search, "$options": "i"}}
        ]

    result = ComplaintService.get_complaints(query, page, page_size)
    return jsonify(result), 200


@admin_bp.route("/complaints/emergency-review", methods=["GET"])
@permissions_required("VIEW_CRITICAL")
def list_emergency_review_queue():
    """Dedicated Emergency Review queue separate from ordinary Pending Assignment."""
    HandoverService.check_and_escalate_overdue_handovers()
    DepartmentTaskService.check_and_escalate_overdue_tasks()
    page, page_size = parse_pagination(request.args, default_page=1, default_size=50)
    query = {
        "status": {"$nin": ["RESOLVED", "CLOSED"]},
        "$or": [
            {"status": "EMERGENCY_REVIEW"},
            {"emergency_review_required": True},
        ],
    }
    result = ComplaintService.get_complaints(query, page, page_size, sort_by="created_at")
    return jsonify(result), 200

@admin_bp.route("/complaints/<complaint_id>", methods=["GET"])
@permissions_required("VIEW_COMPLAINTS")
def get_complaint(complaint_id):
    complaint = ComplaintService.get_complaint_by_id(complaint_id, viewer_role="ADMIN")
    if not complaint:
        return jsonify({"error": "Complaint not found"}), 404
    return jsonify(complaint), 200

@admin_bp.route("/complaints/<complaint_id>/translate", methods=["POST"])
@permissions_required("VIEW_COMPLAINTS")
def translate_complaint_endpoint(complaint_id):
    try:
        updated = ComplaintService.retranslate_complaint(complaint_id)
        return jsonify(updated), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/complaints/<complaint_id>/decision", methods=["PUT"])
@permissions_required("REVIEW_AI")
def review_decision(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    try:
        updated = ComplaintService.admin_review_decision(
            complaint_id=complaint_id,
            decision_data=data,
            admin_id=str(admin.get("id"))
        )
        return jsonify(updated), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/complaints/<complaint_id>/assign", methods=["PUT"])
@permissions_required("ASSIGN_DEPARTMENT")
def assign_department(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    dept_id = data.get("department_id")
    reason = data.get("reason") or data.get("reassignment_reason") or ""
    if not dept_id:
        return jsonify({"error": "department_id is required"}), 400

    try:
        updated = ComplaintService.assign_department(
            complaint_id=complaint_id,
            department_id=dept_id,
            admin_id=str(admin.get("id")),
            reason=reason,
        )
        return jsonify(updated), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@admin_bp.route("/complaints/<complaint_id>/assign-shared", methods=["POST", "PUT"])
@permissions_required("ASSIGN_DEPARTMENT")
def assign_shared_departments_endpoint(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    p_id = data.get("primary_department_id")
    s_id = data.get("secondary_department_id")
    reason = data.get("reason", "")
    if not p_id or not s_id:
        return jsonify({"error": "primary_department_id and secondary_department_id are required."}), 400
    try:
        updated = ComplaintService.assign_shared_departments(
            complaint_id=complaint_id,
            primary_dept_id=p_id,
            secondary_dept_id=s_id,
            admin_id=str(admin.get("id")),
            reason=reason,
        )
        return jsonify(updated), 200
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 409


@admin_bp.route("/complaints/<complaint_id>/assign-sequential", methods=["POST", "PUT"])
@permissions_required("ASSIGN_DEPARTMENT")
def assign_sequential_departments_endpoint(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    p_id = data.get("primary_department_id")
    s_id = data.get("secondary_department_id")
    reason = data.get("reason", "")
    if not p_id or not s_id:
        return jsonify({"error": "primary_department_id and secondary_department_id are required."}), 400
    try:
        updated = ComplaintService.assign_sequential_departments(
            complaint_id=complaint_id,
            primary_dept_id=p_id,
            secondary_dept_id=s_id,
            admin_id=str(admin.get("id")),
            reason=reason,
        )
        return jsonify(updated), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@admin_bp.route("/complaints/<complaint_id>/sequential-decision", methods=["POST"])
@permissions_required("ASSIGN_DEPARTMENT")
def sequential_decision_endpoint(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    reason = data.get("reason", "")
    sec_id = data.get("secondary_department_id")
    try:
        updated = ComplaintService.process_sequential_decision(
            complaint_id=complaint_id,
            action=action,
            admin_id=str(admin.get("id")),
            reason=reason,
            secondary_dept_id=sec_id,
        )
        return jsonify(updated), 200
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 409


@admin_bp.route("/complaints/<complaint_id>/final-review", methods=["POST"])
@permissions_required("RESOLVE_COMPLAINT")
def final_review_endpoint(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    approve = data.get("approve", True)
    res_desc = data.get("resolution_description", "")
    rework_reason = data.get("rework_reason", "")
    try:
        updated = ComplaintService.admin_final_resolve(
            complaint_id=complaint_id,
            admin_id=str(admin.get("id")),
            resolution_description=res_desc,
            approve=bool(approve),
            rework_reason=rework_reason,
        )
        return jsonify(updated), 200
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 409


@admin_bp.route("/complaints/<complaint_id>/reroute-decision", methods=["POST"])
@permissions_required("ASSIGN_DEPARTMENT")
def reroute_decision_endpoint(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    approve = bool(data.get("approve", True))
    reason = (data.get("reason") or "").strip()
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    cmp_doc = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
    if not cmp_doc or not cmp_doc.get("pending_reroute_request"):
        return jsonify({"error": "No pending reroute request found."}), 404
    req_doc = cmp_doc["pending_reroute_request"]
    now = datetime.datetime.now(datetime.timezone.utc)
    if approve:
        updated = ComplaintService.assign_department(
            complaint_id=complaint_id,
            department_id=req_doc["suggested_department_id"],
            admin_id=str(admin.get("id")),
            reason=reason or f"Approved department reroute request: {req_doc.get('reason')}",
        )
        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {"$set": {"reroute_request_status": "APPROVED", "pending_reroute_request": None}},
        )
        return jsonify(updated), 200
    db.complaints.update_one(
        {"complaint_id": complaint_id},
        {
            "$set": {
                "reroute_request_status": "REJECTED",
                "pending_reroute_request": None,
                "status": "ASSIGNED",
                "updated_at": now,
            },
            "$push": {
                "timeline": {
                    "event": "REROUTE_REQUEST_REJECTED",
                    "timestamp": now,
                    "actor": str(admin.get("id")),
                    "notes": reason or "Super Admin rejected reroute request; original department retains assignment.",
                }
            },
        },
    )
    NotificationService.create_notification(
        user_id=req_doc["from_department_id"],
        role="DEPARTMENT",
        title=f"Reroute Request Rejected: {complaint_id}",
        message=f"Super Admin declined your reroute request for {complaint_id}. Reason: {reason or 'Retain current assignment.'}",
        notification_type="WARNING",
        link=f"/department/complaints/{complaint_id}",
        complaint_id=complaint_id,
    )
    return jsonify(serialize_doc(db.complaints.find_one({"complaint_id": complaint_id}))), 200

@admin_bp.route("/complaints/<complaint_id>/progress", methods=["POST"])
@permissions_required("MANAGE_PROGRESS")
def add_complaint_progress(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    desc = data.get("description", "").strip()
    status = data.get("status", "IN_PROGRESS")

    try:
        entry = ComplaintService.add_progress(
            complaint_id=complaint_id,
            dept_id=str(admin.get("id")),
            description=desc,
            new_status=status
        )
        return jsonify(entry), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/complaints/<complaint_id>/resolve", methods=["POST"])
@permissions_required("RESOLVE_COMPLAINT")
def resolve_complaint_endpoint(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    resolution_desc = data.get("resolution_description", "").strip()

    try:
        resolved = ComplaintService.resolve_complaint(
            complaint_id=complaint_id,
            resolver_id=str(admin.get("id")),
            resolution_desc=resolution_desc,
            evidence=data.get("evidence", [])
        )
        return jsonify(resolved), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@admin_bp.route("/complaints/<complaint_id>/status", methods=["PUT"])
@permissions_required("MANAGE_PROGRESS")
def update_complaint_status_admin(complaint_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    remarks = data.get("remarks", "")
    if not new_status:
        return jsonify({"error": "status is required"}), 400

    try:
        res = ComplaintService.update_complaint_status(
            complaint_id=complaint_id,
            new_status=new_status,
            actor_id=str(admin.get("id")),
            actor_role=admin.get("role", "ADMIN"),
            department_name=data.get("department"),
            remarks=remarks,
        )
        return jsonify(res), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/complaints/critical", methods=["GET"])
@permissions_required("VIEW_CRITICAL")
def get_critical_complaints():
    HandoverService.check_and_escalate_overdue_handovers()
    page, page_size = parse_pagination(request.args, default_page=1, default_size=50)
    query = {
        "status": {"$nin": ["RESOLVED", "CLOSED"]},
        "$or": [
            {"severity": "CRITICAL"},
            {"ai_prediction.safety_risk": "CRITICAL"},
            {"emergency_status": {"$nin": [None, "EMERGENCY_RESOLVED"]}}
        ]
    }
    result = ComplaintService.get_complaints(query, page, page_size, sort_by="created_at")
    return jsonify(result), 200

@admin_bp.route("/complaints/urgent", methods=["GET"])
@permissions_required("VIEW_URGENT")
def get_urgent_complaints():
    page, page_size = parse_pagination(request.args, default_page=1, default_size=50)
    query = {
        "status": {"$nin": ["RESOLVED", "CLOSED"]},
        "urgency": {"$in": ["IMMEDIATE", "WITHIN 24 HOURS"]}
    }
    result = ComplaintService.get_complaints(query, page, page_size, sort_by="created_at")
    return jsonify(result), 200

# --- DEPARTMENT MANAGEMENT ---

@admin_bp.route("/departments", methods=["GET"])
@roles_required("ADMIN", "SUPER_ADMIN")
def list_departments():
    admin = getattr(g, "current_user", {})
    is_super = admin.get("role") == "SUPER_ADMIN"
    depts = DepartmentService.get_all_departments(is_super_admin=is_super)
    return jsonify(depts), 200

@admin_bp.route("/departments", methods=["POST"])
@permissions_required("MANAGE_DEPARTMENTS")
def create_department_endpoint():
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    try:
        new_dept = DepartmentService.create_department(
            name=data.get("department_name", ""),
            email=data.get("department_email", ""),
            username=data.get("username", ""),
            password=data.get("password", ""),
            description=data.get("description", ""),
            admin_id=str(admin.get("id"))
        )
        return jsonify(new_dept), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/departments/<dept_id>", methods=["PUT"])
@permissions_required("MANAGE_DEPARTMENTS")
def update_department_endpoint(dept_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    try:
        updated = DepartmentService.update_department(dept_id, data, admin_id=str(admin.get("id")))
        return jsonify(updated), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/departments/<dept_id>/activate", methods=["PUT"])
@permissions_required("MANAGE_DEPARTMENTS")
def activate_department(dept_id):
    admin = getattr(g, "current_user", {})
    try:
        updated = DepartmentService.update_department(dept_id, {"active": True}, admin_id=str(admin.get("id")))
        return jsonify(updated), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/departments/<dept_id>/deactivate", methods=["PUT"])
@permissions_required("MANAGE_DEPARTMENTS")
def deactivate_department(dept_id):
    admin = getattr(g, "current_user", {})
    try:
        updated = DepartmentService.update_department(dept_id, {"active": False}, admin_id=str(admin.get("id")))
        return jsonify(updated), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@admin_bp.route("/departments/<dept_id>/reset-password", methods=["POST"])
@permissions_required("MANAGE_DEPARTMENTS")
def reset_department_password(dept_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    new_pw = data.get("password")
    if not new_pw or len(new_pw) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400
    try:
        DepartmentService.reset_password(dept_id, new_pw, admin_id=str(admin.get("id")))
        return jsonify({"message": "Password reset successfully", "temporary_password": new_pw}), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


# --- DEPARTMENT OFFICER (USER) MANAGEMENT ---

@admin_bp.route("/department-officers", methods=["GET"])
@permissions_required("MANAGE_DEPARTMENTS")
def list_department_officers():
    dept_id = (request.args.get("department_id") or "").strip() or None
    return jsonify(DepartmentOfficerService.list_officers(department_id=dept_id)), 200


@admin_bp.route("/department-officers", methods=["POST"])
@jwt_required
def create_department_officer():
    actor = getattr(g, "current_user", {})
    actor_role = actor.get("role")
    data = request.get_json(silent=True) or {}
    if actor_role != "SUPER_ADMIN":
        DepartmentOfficerService.record_audit(
            action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            officer_id=None,
            department_id=data.get("department_id"),
            actor_id=str(actor.get("id")),
            actor_role=actor_role or "UNKNOWN",
            ip_address=request.remote_addr,
            details={"attempted_action": "CREATE_OFFICER"},
        )
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can create department officer accounts."}), 403

    res, code = DepartmentOfficerService.create_officer(
        officer_name=data.get("officer_name") or data.get("name") or "",
        email=data.get("email") or "",
        username=data.get("username") or "",
        password=data.get("password") or "",
        department_id=data.get("department_id") or "",
        officer_role=data.get("officer_role") or "Department Officer",
        employee_id=data.get("employee_id") or "",
        phone=data.get("phone") or "",
        admin_id=str(actor.get("id")),
    )
    return jsonify(res), code


@admin_bp.route("/department-officers/<officer_id>/active-assignments", methods=["GET"])
@jwt_required
def get_officer_active_assignments(officer_id):
    actor = getattr(g, "current_user", {})
    if actor.get("role") != "SUPER_ADMIN":
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can inspect officer assignments."}), 403
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    off_oid = ObjectId(officer_id) if ObjectId.is_valid(officer_id) else officer_id
    officer = db.department_officers.find_one({"_id": off_oid})
    if not officer:
        return jsonify({"error": "Department officer not found."}), 404
    data = DepartmentOfficerService.get_active_assignments(str(officer["_id"]), str(officer.get("department_id")))
    return jsonify(data), 200


@admin_bp.route("/department-officers/<officer_id>/deactivate", methods=["PUT"])
@jwt_required
def deactivate_department_officer_endpoint(officer_id):
    actor = getattr(g, "current_user", {})
    actor_role = actor.get("role")
    data = request.get_json(silent=True) or {}
    if actor_role != "SUPER_ADMIN":
        DepartmentOfficerService.record_audit(
            action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            officer_id=officer_id,
            department_id=None,
            actor_id=str(actor.get("id")),
            actor_role=actor_role or "UNKNOWN",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "ADMIN_DEACTIVATE_OFFICER"},
        )
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can deactivate department officers."}), 403

    if data.get("confirm") is False:
        return jsonify({"error": "Explicit confirmation is required."}), 400

    res, code = DepartmentOfficerService.deactivate_officer(
        target_officer_id=officer_id,
        actor_id=str(actor.get("id")),
        actor_role="SUPER_ADMIN",
        reason=data.get("reason", ""),
        require_password=False,
        reassign_to_officer_id=data.get("reassign_to_officer_id") or None,
        ip_address=request.remote_addr,
    )
    return jsonify(res), code


@admin_bp.route("/department-officers/<officer_id>/activate", methods=["PUT"])
@jwt_required
def activate_department_officer_endpoint(officer_id):
    actor = getattr(g, "current_user", {})
    actor_role = actor.get("role")
    data = request.get_json(silent=True) or {}
    if actor_role != "SUPER_ADMIN":
        DepartmentOfficerService.record_audit(
            action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            officer_id=officer_id,
            department_id=None,
            actor_id=str(actor.get("id")),
            actor_role=actor_role or "UNKNOWN",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "ADMIN_REACTIVATE_OFFICER"},
        )
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can reactivate department officers."}), 403

    if data.get("confirm") is False:
        return jsonify({"error": "Explicit confirmation is required."}), 400

    res, code = DepartmentOfficerService.reactivate_officer(
        target_officer_id=officer_id,
        actor_id=str(actor.get("id")),
        actor_role="SUPER_ADMIN",
        reason=data.get("reason", ""),
        ip_address=request.remote_addr,
    )
    return jsonify(res), code


@admin_bp.route("/department-officers/<officer_id>", methods=["DELETE"])
@jwt_required
def delete_department_officer_endpoint(officer_id):
    actor = getattr(g, "current_user", {})
    actor_role = actor.get("role")
    data = request.get_json(silent=True) or {}
    if actor_role != "SUPER_ADMIN":
        DepartmentOfficerService.record_audit(
            action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            officer_id=officer_id,
            department_id=None,
            actor_id=str(actor.get("id")),
            actor_role=actor_role or "UNKNOWN",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "ADMIN_DELETE_OFFICER"},
        )
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can delete department officers."}), 403

    if data.get("confirm") is False:
        return jsonify({"error": "Explicit confirmation is required."}), 400

    res, code = DepartmentOfficerService.delete_officer(
        target_officer_id=officer_id,
        actor_id=str(actor.get("id")),
        actor_role="SUPER_ADMIN",
        reason=data.get("reason", ""),
        require_password=False,
        reassign_to_officer_id=data.get("reassign_to_officer_id") or None,
        move_to_unassigned_queue=bool(data.get("move_to_unassigned_queue", False)),
        ip_address=request.remote_addr,
    )
    return jsonify(res), code


@admin_bp.route("/department-officers/<officer_id>/reassign-tasks", methods=["POST"])
@jwt_required
def reassign_officer_tasks_endpoint(officer_id):
    actor = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    res, code = DepartmentOfficerService.reassign_officer_tasks(
        from_officer_id=officer_id,
        to_officer_id=data.get("to_officer_id") or data.get("reassign_to_officer_id") or "",
        actor_id=str(actor.get("id")),
        actor_role=actor.get("role") or "UNKNOWN",
        task_ids=data.get("task_ids"),
        reason=data.get("reason", ""),
    )
    return jsonify(res), code

# --- ADMIN MANAGEMENT (SUPER_ADMIN ONLY) ---

@admin_bp.route("/admins", methods=["GET"])
@roles_required("SUPER_ADMIN")
def list_admins():
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    admins = list(db.users.find({"role": "ADMIN"}).sort("created_at", -1))
    safe = []
    for a in admins:
        doc = serialize_doc(a)
        doc.pop("password_hash", None)
        doc.pop("latest_password_plain", None)
        safe.append(doc)
    return jsonify(safe), 200

@admin_bp.route("/admins", methods=["POST"])
@roles_required("SUPER_ADMIN")
def create_admin():
    """
    SUPER_ADMIN creates a new ADMIN account.
    Normal admins are prevented by role decorator.
    """
    super_admin = getattr(g, "current_user", {})
    data = request.get_json() or {}

    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    username = data.get("username", "").strip().lower()
    phone = data.get("phone", "").strip()
    password = data.get("password", "")
    permissions = [p for p in data.get("permissions", []) if p in ALL_ADMIN_PERMISSIONS]

    if not name or not email or not username or not password:
        return jsonify({"error": "Name, email, username, and password are required"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long"}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    if db.users.find_one({"$or": [{"email": email}, {"username": username}]}):
        return jsonify({"error": "Administrator with this email or username already exists"}), 409

    now = datetime.datetime.now(datetime.timezone.utc)
    new_admin = {
        "name": name,
        "email": email,
        "username": username,
        "phone": phone,
        "password_hash": hash_password(password),
        "last_password_change": now,
        "password_updated_by": f"SUPER_ADMIN:{super_admin.get('email')}",
        "role": "ADMIN", # Strictly ADMIN (cannot create SUPER_ADMIN)
        "permissions": permissions,
        "active": True,
        "created_by": str(super_admin.get("id")),
        "created_at": now,
        "updated_at": now,
        "last_login": None
    }

    res = db.users.insert_one(new_admin)
    new_admin["_id"] = res.inserted_id

    log_audit(
        action="ADMIN_CREATED",
        admin_id=str(super_admin.get("id")),
        target_id=str(res.inserted_id),
        new_value={"name": name, "email": email, "username": username, "permissions": permissions}
    )

    safe = serialize_doc(new_admin)
    safe.pop("password_hash", None)
    safe["temporary_password"] = password
    return jsonify(safe), 201

@admin_bp.route("/admins/<admin_id>/reset-password", methods=["POST"])
@roles_required("SUPER_ADMIN")
def reset_admin_password(admin_id):
    """
    SUPER_ADMIN resets a sub-administrator's password directly.
    """
    super_admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    new_pw = data.get("password")
    if not new_pw or len(new_pw) < 6:
        return jsonify({"error": "Password must be at least 6 characters long"}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    obj_id = ObjectId(admin_id) if ObjectId.is_valid(admin_id) else admin_id
    now = datetime.datetime.now(datetime.timezone.utc)

    res = db.users.update_one(
        {"_id": obj_id, "role": "ADMIN"},
        {"$set": {
            "password_hash": hash_password(new_pw),
            "last_password_change": now,
            "password_updated_by": f"SUPER_ADMIN:{super_admin.get('email')}",
            "updated_at": now
        },
        "$unset": {"latest_password_plain": ""}}
    )
    if res.matched_count == 0:
        return jsonify({"error": "Administrator not found"}), 404

    log_audit(
        action="ADMIN_PASSWORD_RESET",
        admin_id=str(super_admin.get("id")),
        target_id=admin_id
    )

    return jsonify({"message": "Administrator password reset successfully.", "temporary_password": new_pw}), 200

@admin_bp.route("/complaints/<complaint_id>", methods=["DELETE"])
@permissions_required("DELETE_COMPLAINT")
def delete_admin_complaint(complaint_id):
    """
    ADMIN (with DELETE_COMPLAINT) or SUPER_ADMIN deletes any complaint and cascades associated records.
    """
    admin = getattr(g, "current_user", {})
    success = ComplaintService.delete_complaint(
        complaint_id=complaint_id,
        user_id=str(admin.get("id")),
        user_role=admin.get("role")
    )
    if not success:
        return jsonify({"error": "Complaint not found or could not be deleted"}), 404
    return jsonify({"message": f"Complaint {complaint_id} deleted successfully."}), 200

@admin_bp.route("/admins/<admin_id>/activate", methods=["PUT"])
@roles_required("SUPER_ADMIN")
def activate_admin(admin_id):
    super_admin = getattr(g, "current_user", {})
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    obj_id = ObjectId(admin_id) if ObjectId.is_valid(admin_id) else admin_id
    res = db.users.update_one({"_id": obj_id, "role": "ADMIN"}, {"$set": {"active": True, "updated_at": datetime.datetime.now(datetime.timezone.utc)}})
    if res.matched_count == 0:
        return jsonify({"error": "Administrator not found"}), 404
    log_audit(action="ADMIN_ACTIVATED", admin_id=str(super_admin.get("id")), target_id=admin_id)
    return jsonify({"message": "Administrator activated"}), 200

@admin_bp.route("/admins/<admin_id>/deactivate", methods=["PUT"])
@roles_required("SUPER_ADMIN")
def deactivate_admin(admin_id):
    super_admin = getattr(g, "current_user", {})
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    obj_id = ObjectId(admin_id) if ObjectId.is_valid(admin_id) else admin_id
    res = db.users.update_one({"_id": obj_id, "role": "ADMIN"}, {"$set": {"active": False, "updated_at": datetime.datetime.now(datetime.timezone.utc)}})
    if res.matched_count == 0:
        return jsonify({"error": "Administrator not found"}), 404
    log_audit(action="ADMIN_DEACTIVATED", admin_id=str(super_admin.get("id")), target_id=admin_id)
    return jsonify({"message": "Administrator deactivated"}), 200

@admin_bp.route("/admins/<admin_id>/permissions", methods=["PUT"])
@roles_required("SUPER_ADMIN")
def update_admin_permissions(admin_id):
    super_admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    raw_perms = data.get("permissions", [])
    if not isinstance(raw_perms, list):
        return jsonify({"error": "permissions must be a list"}), 400
    permissions = [p for p in raw_perms if p in ALL_ADMIN_PERMISSIONS]

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    obj_id = ObjectId(admin_id) if ObjectId.is_valid(admin_id) else admin_id
    res = db.users.update_one(
        {"_id": obj_id, "role": "ADMIN"},
        {"$set": {"permissions": permissions, "updated_at": datetime.datetime.now(datetime.timezone.utc)}}
    )
    if res.matched_count == 0:
        return jsonify({"error": "Administrator not found"}), 404
    log_audit(
        action="ADMIN_PERMISSION_CHANGED",
        admin_id=str(super_admin.get("id")),
        target_id=admin_id,
        new_value={"permissions": permissions}
    )
    return jsonify({"message": "Permissions updated", "permissions": permissions}), 200

# --- AUDIT LOGS & ML MONITORING ---

@admin_bp.route("/audit-logs", methods=["GET"])
@permissions_required("VIEW_AUDIT_LOGS")
def get_audit_logs():
    page, page_size = parse_pagination(request.args, default_page=1, default_size=50)
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    skip = (page - 1) * page_size
    total = db.audit_logs.count_documents({})
    logs = list(db.audit_logs.find({}).sort("timestamp", -1).skip(skip).limit(page_size))
    return jsonify({
        "items": serialize_doc(logs),
        "total": total,
        "page": page,
        "pages": (total + page_size - 1) // page_size
    }), 200

@admin_bp.route("/ml-metrics", methods=["GET"])
@roles_required("ADMIN", "SUPER_ADMIN")
def get_ml_metrics():
    metrics_path = os.path.join(Config.MODELS_DIR, "model_metrics.json")
    if os.path.exists(metrics_path):
        with open(metrics_path, "r", encoding="utf-8") as f:
            metrics = json.load(f)
            return jsonify({"metrics": metrics, "loaded": True}), 200
    return jsonify({"metrics": {}, "loaded": False, "message": "Models not yet generated"}), 200

# --- USER MANAGEMENT ---

@admin_bp.route("/users", methods=["GET"])
@permissions_required("MANAGE_USERS")
def list_users():
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    users = list(db.users.find({"role": "CLIENT"}).sort("created_at", -1))
    return jsonify([serialize_safe_user(u) for u in users]), 200


@admin_bp.route("/users/<user_id>/deactivate", methods=["PUT"])
@jwt_required
def deactivate_citizen_account(user_id):
    actor = getattr(g, "current_user", {})
    actor_role = actor.get("role")
    data = request.get_json(silent=True) or {}
    if actor_role != "SUPER_ADMIN":
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            citizen_id=user_id,
            actor_id=str(actor.get("id")),
            actor_role=actor_role or "UNKNOWN",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "ADMIN_DEACTIVATE_CITIZEN"},
        )
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can deactivate citizen accounts."}), 403

    if data.get("confirm") is False:
        return jsonify({"error": "Explicit confirmation is required."}), 400

    res, code = AccountService.deactivate_citizen(
        target_user_id=user_id,
        actor_id=str(actor.get("id")),
        actor_role="SUPER_ADMIN",
        reason=data.get("reason", ""),
        require_password=False,
        ip_address=request.remote_addr,
    )
    return jsonify(res), code


@admin_bp.route("/users/<user_id>/activate", methods=["PUT"])
@jwt_required
def activate_citizen_account(user_id):
    actor = getattr(g, "current_user", {})
    actor_role = actor.get("role")
    data = request.get_json(silent=True) or {}
    if actor_role != "SUPER_ADMIN":
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            citizen_id=user_id,
            actor_id=str(actor.get("id")),
            actor_role=actor_role or "UNKNOWN",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "ADMIN_REACTIVATE_CITIZEN"},
        )
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can reactivate citizen accounts."}), 403

    if data.get("confirm") is False:
        return jsonify({"error": "Explicit confirmation is required."}), 400

    res, code = AccountService.reactivate_citizen(
        target_user_id=user_id,
        actor_id=str(actor.get("id")),
        actor_role="SUPER_ADMIN",
        reason=data.get("reason", ""),
        ip_address=request.remote_addr,
    )
    return jsonify(res), code


@admin_bp.route("/users/<user_id>", methods=["DELETE"])
@jwt_required
def delete_citizen_account(user_id):
    actor = getattr(g, "current_user", {})
    actor_role = actor.get("role")
    data = request.get_json(silent=True) or {}
    if actor_role != "SUPER_ADMIN":
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            citizen_id=user_id,
            actor_id=str(actor.get("id")),
            actor_role=actor_role or "UNKNOWN",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "ADMIN_DELETE_CITIZEN"},
        )
        return jsonify({"error": "Forbidden", "message": "Only Super Admin can delete citizen accounts."}), 403

    if data.get("confirm") is False:
        return jsonify({"error": "Explicit confirmation is required."}), 400

    res, code = AccountService.delete_citizen(
        target_user_id=user_id,
        actor_id=str(actor.get("id")),
        actor_role="SUPER_ADMIN",
        reason=data.get("reason", ""),
        require_password=False,
        ip_address=request.remote_addr,
    )
    return jsonify(res), code


@admin_bp.route("/complaints/<complaint_id>/request-info", methods=["POST"])
@permissions_required("REVIEW_AI")
def request_additional_info_endpoint(complaint_id):
    """
    Super Admin requests additional information/evidence from the citizen or responsible department.
    Keeps the complaint unresolved until reviewed.
    """
    admin = getattr(g, "current_user", {})
    data = request.get_json(silent=True) or {}
    target = (data.get("target") or "CITIZEN").strip().upper()
    message = (data.get("message") or data.get("details") or "").strip()
    if len(message) < 5:
        return jsonify({"error": "Please specify what additional information or evidence is required."}), 400
    if target not in {"CITIZEN", "DEPARTMENT", "BOTH"}:
        return jsonify({"error": "target must be CITIZEN, DEPARTMENT, or BOTH."}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    complaint = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
    if not complaint:
        return jsonify({"error": "Live complaint not found"}), 404

    now = datetime.datetime.now(datetime.timezone.utc)
    req_entry = {
        "target": target,
        "message": message,
        "requested_by": str(admin.get("id")),
        "requested_at": now,
    }
    db.complaints.update_one(
        {"complaint_id": complaint_id},
        {
            "$set": {"additional_info_requested": True, "latest_info_request": req_entry, "updated_at": now},
            "$push": {
                "timeline": {
                    "event": "ADDITIONAL_INFO_REQUESTED",
                    "timestamp": now,
                    "actor": str(admin.get("id")),
                    "notes": f"Requested additional info from {target}: {message}",
                }
            },
        },
    )

    display_title = complaint.get("translated_title_en") or complaint.get("title") or complaint_id
    if target in {"CITIZEN", "BOTH"} and complaint.get("submitted_by"):
        NotificationService.create_notification(
            user_id=str(complaint.get("submitted_by")),
            role="CLIENT",
            title=f"Additional Information Requested: {complaint_id}",
            message=f"Super Admin requested additional information or evidence for complaint {complaint_id} ({display_title}): {message}",
            notification_type="WARNING",
            link=f"/client/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "event_type": "ADDITIONAL_INFO_REQUESTED",
                "category": "COMPLAINT_UPDATE",
                "language": complaint.get("original_language") or "en",
                "complaint_title": display_title,
                "remarks": message,
            },
        )
    if target in {"DEPARTMENT", "BOTH"}:
        dept_ids = set()
        if complaint.get("assigned_department_id"):
            dept_ids.add(str(complaint.get("assigned_department_id")))
        for sid in (complaint.get("shared_department_ids") or []):
            if sid:
                dept_ids.add(str(sid))
        for did in dept_ids:
            NotificationService.create_notification(
                user_id=did,
                role="DEPARTMENT",
                title=f"Additional Information Required: {complaint_id}",
                message=f"Super Admin requested additional operational details for {complaint_id}: {message}",
                notification_type="WARNING",
                link=f"/department/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={
                    "event_type": "ADDITIONAL_INFO_REQUESTED",
                    "category": "COMPLAINT_UPDATE",
                    "department_id": did,
                    "complaint_title": display_title,
                    "remarks": message,
                },
            )

    log_audit(
        action="ADDITIONAL_INFO_REQUESTED",
        admin_id=str(admin.get("id")),
        target_id=complaint_id,
        new_value={"target": target, "message": message},
    )
    updated = db.complaints.find_one({"complaint_id": complaint_id})
    return jsonify(serialize_doc(updated)), 200


@admin_bp.route("/notifications", methods=["GET"])
@roles_required("ADMIN", "SUPER_ADMIN")
def get_admin_notifications():
    admin = getattr(g, "current_user", {})
    role = admin.get("role", "ADMIN")
    unread_only = str(request.args.get("unread_only", "")).lower() in {"1", "true", "yes"}
    category = (request.args.get("category") or "").strip().upper() or None
    page, page_size = parse_pagination(request.args, default_page=1, default_size=50)
    notifs = NotificationService.get_user_notifications(
        user_id=str(admin.get("id")),
        role=role,
        unread_only=unread_only,
        category=category,
        page=page,
        page_size=page_size,
    )
    unread_count = NotificationService.count_unread(user_id=str(admin.get("id")), role=role)
    return jsonify({"notifications": notifs, "unread_count": unread_count}), 200


@admin_bp.route("/notifications/read-all", methods=["PUT"])
@roles_required("ADMIN", "SUPER_ADMIN")
def mark_all_admin_notifications_read():
    admin = getattr(g, "current_user", {})
    updated = NotificationService.mark_all_as_read(str(admin.get("id")), role=admin.get("role", "ADMIN"))
    return jsonify({"message": "All notifications marked as read", "updated_count": updated}), 200


@admin_bp.route("/notifications/<notif_id>/read", methods=["PUT"])
@roles_required("ADMIN", "SUPER_ADMIN")
def mark_admin_notification_read(notif_id):
    admin = getattr(g, "current_user", {})
    ok = NotificationService.mark_as_read(notif_id, str(admin.get("id")), role=admin.get("role", "ADMIN"))
    if not ok:
        return jsonify({"error": "Notification not found or unauthorized"}), 404
    return jsonify({"message": "Marked as read"}), 200


@admin_bp.route("/notifications/<notif_id>", methods=["DELETE"])
@roles_required("ADMIN", "SUPER_ADMIN")
def delete_admin_notification(notif_id):
    admin = getattr(g, "current_user", {})
    ok = NotificationService.delete_notification(notif_id, user_id=str(admin.get("id")), role=admin.get("role", "ADMIN"))
    if not ok:
        return jsonify({"error": "Notification not found"}), 404
    return jsonify({"message": "Notification deleted"}), 200


@admin_bp.route("/notifications", methods=["DELETE"])
@roles_required("ADMIN", "SUPER_ADMIN")
def clear_admin_notifications():
    admin = getattr(g, "current_user", {})
    count = NotificationService.clear_all_notifications(user_id=str(admin.get("id")), role=admin.get("role", "ADMIN"))
    return jsonify({"message": f"Cleared {count} notifications.", "deleted_count": count}), 200


@admin_bp.route("/handovers/check-timeouts", methods=["POST"])
@roles_required("ADMIN", "SUPER_ADMIN")
def trigger_handover_timeout_check():
    escalated_ho = HandoverService.check_and_escalate_overdue_handovers()
    escalated_tasks = DepartmentTaskService.check_and_escalate_overdue_tasks()
    return jsonify({
        "escalated_complaints": escalated_ho,
        "escalated_tasks": escalated_tasks,
        "count": len(escalated_ho) + len(escalated_tasks),
    }), 200


# --- DEPARTMENT PASSWORD RECOVERY (SUPER ADMIN ONLY) ---

@admin_bp.route("/password-recovery", methods=["GET"])
@roles_required("SUPER_ADMIN")
def list_password_recovery_requests():
    status_filter = request.args.get("status", "").strip()
    requests_list = RecoveryService.list_requests(status_filter or None)
    return jsonify({"requests": requests_list, "count": len(requests_list)}), 200


@admin_bp.route("/password-recovery/<request_id>", methods=["GET"])
@roles_required("SUPER_ADMIN")
def get_password_recovery_detail(request_id):
    detail = RecoveryService.get_request_detail(request_id)
    if not detail:
        return jsonify({"error": "Password recovery request not found."}), 404
    return jsonify({"request": detail}), 200


@admin_bp.route("/password-recovery/<request_id>/review", methods=["POST"])
@roles_required("SUPER_ADMIN")
def review_password_recovery(request_id):
    admin = getattr(g, "current_user", {})
    res, code = RecoveryService.mark_under_review_and_issue_code(
        request_id=request_id,
        admin_id=str(admin.get("id")),
        admin_email=admin.get("email"),
    )
    return jsonify(res), code


@admin_bp.route("/password-recovery/<request_id>/verify", methods=["POST"])
@roles_required("SUPER_ADMIN")
def verify_password_recovery(request_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    res, code = RecoveryService.verify_request(
        request_id=request_id,
        admin_id=str(admin.get("id")),
        verified_email=data.get("verified_email", ""),
        verified_username=data.get("verified_username", ""),
        verification_code=data.get("verification_code", ""),
        verification_notes=data.get("verification_notes", ""),
        admin_email=admin.get("email"),
    )
    return jsonify(res), code


@admin_bp.route("/password-recovery/<request_id>/reject", methods=["POST"])
@roles_required("SUPER_ADMIN")
def reject_password_recovery(request_id):
    admin = getattr(g, "current_user", {})
    data = request.get_json() or {}
    res, code = RecoveryService.reject_request(
        request_id=request_id,
        admin_id=str(admin.get("id")),
        reason=data.get("reason", ""),
        admin_email=admin.get("email"),
    )
    return jsonify(res), code


@admin_bp.route("/password-recovery/<request_id>/reset-password", methods=["POST"])
@roles_required("SUPER_ADMIN")
def reset_department_password_via_recovery(request_id):
    admin = getattr(g, "current_user", {})
    res, code = RecoveryService.reset_verified_department_password(
        request_id=request_id,
        admin_id=str(admin.get("id")),
        admin_email=admin.get("email"),
    )
    return jsonify(res), code


@admin_bp.route("/password-recovery/<request_id>/retry-email", methods=["POST"])
@roles_required("SUPER_ADMIN")
def retry_recovery_email(request_id):
    admin = getattr(g, "current_user", {})
    res, code = RecoveryService.retry_recovery_email(
        request_id=request_id,
        admin_id=str(admin.get("id")),
        admin_email=admin.get("email"),
    )
    return jsonify(res), code
