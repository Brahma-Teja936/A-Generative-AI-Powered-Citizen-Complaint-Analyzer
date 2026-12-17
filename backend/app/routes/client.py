import datetime
from flask import Blueprint, request, jsonify, g
from bson import ObjectId
from backend.app.extensions import Database, serialize_doc
from backend.app.middleware.auth import roles_required
from backend.app.services.complaint_service import ComplaintService
from backend.app.services.notification_service import NotificationService
from backend.app.services.account_service import AccountService, serialize_safe_user
from backend.app.utils.helpers import save_uploaded_file, parse_pagination

client_bp = Blueprint("client", __name__)

@client_bp.route("/dashboard", methods=["GET"])
@roles_required("CLIENT")
def get_dashboard():
    """
    Citizen dashboard cards:
    Total, Pending, In Progress, Resolved.
    Strictly isolated to current user's submitted complaints.
    """
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    base = {
        "submitted_by": user_id,
        "is_training_data": False,
        "record_type": "LIVE"
    }

    total = db.complaints.count_documents(base)
    pending = db.complaints.count_documents({**base, "status": {"$in": ["SUBMITTED", "UNDER_REVIEW"]}})
    in_progress = db.complaints.count_documents({**base, "status": {"$in": ["ASSIGNED", "ACCEPTED", "IN_PROGRESS", "ON_HOLD"]}})
    resolved = db.complaints.count_documents({**base, "status": {"$in": ["RESOLVED", "CLOSED"]}})

    recent = list(db.complaints.find(base).sort("created_at", -1).limit(5))

    return jsonify({
        "stats": {
            "total": total,
            "pending": pending,
            "in_progress": in_progress,
            "resolved": resolved
        },
        "recent_complaints": serialize_doc(recent)
    }), 200

@client_bp.route("/complaints", methods=["POST"])
@roles_required("CLIENT")
def submit_complaint():
    """
    Citizen complaint submission with multilingual voice/text support,
    location intelligence, and attachment upload.
    """
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))

    # Support either JSON or multipart form-data
    try:
        if request.is_json:
            data = request.get_json() or {}
            raw_attachments = data.get("attachments", [])
            attachment_paths = [
                a for a in raw_attachments
                if isinstance(a, str) and a.startswith("uploads/") and ".." not in a
            ] if isinstance(raw_attachments, list) else []
        else:
            data = request.form.to_dict()
            attachment_paths = []
            if "attachments" in request.files:
                files = request.files.getlist("attachments")
                for f in files:
                    if f and f.filename:
                        path = save_uploaded_file(f, subfolder="complaints")
                        if path:
                            attachment_paths.append(path)

        description = data.get("description", "").strip()
        if not description:
            return jsonify({"error": "Complaint description is required"}), 400

        new_complaint = ComplaintService.create_complaint(
            user_id=user_id,
            data=data,
            attachments=attachment_paths
        )
        return jsonify(new_complaint), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@client_bp.route("/complaints", methods=["GET"])
@roles_required("CLIENT")
def list_my_complaints():
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))

    page, page_size = parse_pagination(request.args, default_page=1, default_size=20)
    status = request.args.get("status")

    # STRICT ISOLATION: submitted_by MUST equal user_id
    query = {"submitted_by": user_id}
    if status and status != "ALL":
        if status == "PENDING":
            query["status"] = {"$in": ["SUBMITTED", "UNDER_REVIEW"]}
        elif status == "IN_PROGRESS":
            query["status"] = {"$in": ["ASSIGNED", "ACCEPTED", "IN_PROGRESS", "ON_HOLD"]}
        elif status == "RESOLVED":
            query["status"] = {"$in": ["RESOLVED", "CLOSED"]}
        else:
            query["status"] = status

    result = ComplaintService.get_complaints(query, page, page_size)
    return jsonify(result), 200

@client_bp.route("/complaints/<complaint_id>", methods=["GET"])
@roles_required("CLIENT")
def get_my_complaint(complaint_id):
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))

    complaint = ComplaintService.get_complaint_by_id(
        complaint_id=complaint_id,
        viewer_role="CLIENT",
        viewer_user_id=user_id
    )

    if not complaint:
        return jsonify({"error": "Complaint not found or unauthorized access"}), 404

    # Fetch feedback and official progress history
    db = Database.get_db()
    feedback = db.feedback.find_one({"complaint_id": complaint_id}) if db is not None else None
    progress_history = (
        list(db.complaint_progress.find({"complaint_id": complaint_id}).sort("created_at", -1))
        if db is not None
        else []
    )

    return jsonify({
        "complaint": complaint,
        "feedback": serialize_doc(feedback),
        "progress_history": serialize_doc(progress_history),
    }), 200

@client_bp.route("/complaints/<complaint_id>/feedback", methods=["POST"])
@roles_required("CLIENT")
def submit_complaint_feedback(complaint_id):
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))
    data = request.get_json() or {}

    rating = data.get("rating", 5)
    comment = data.get("comment", "")

    try:
        feedback = ComplaintService.submit_feedback(
            complaint_id=complaint_id,
            user_id=user_id,
            rating=rating,
            comment=comment
        )
        return jsonify(feedback), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@client_bp.route("/complaints/<complaint_id>", methods=["DELETE"])
@roles_required("CLIENT")
def delete_my_complaint(complaint_id):
    """
    Allows a citizen to delete a complaint they submitted.
    """
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))
    try:
        success = ComplaintService.delete_complaint(
            complaint_id=complaint_id,
            user_id=user_id,
            user_role="CLIENT"
        )
        if not success:
            return jsonify({"error": "Complaint not found"}), 404
        return jsonify({"message": f"Complaint {complaint_id} deleted successfully."}), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@client_bp.route("/notifications", methods=["GET"])
@roles_required("CLIENT")
def get_notifications():
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))
    unread_only = str(request.args.get("unread_only", "")).lower() in {"1", "true", "yes"}
    category = (request.args.get("category") or "").strip().upper() or None
    page, page_size = parse_pagination(request.args, default_page=1, default_size=50)
    notifs = NotificationService.get_user_notifications(
        user_id=user_id,
        role="CLIENT",
        unread_only=unread_only,
        category=category,
        page=page,
        page_size=page_size,
    )
    unread_count = NotificationService.count_unread(user_id=user_id, role="CLIENT")
    return jsonify({"notifications": notifs, "unread_count": unread_count}), 200

@client_bp.route("/notifications/read-all", methods=["PUT"])
@roles_required("CLIENT")
def mark_all_notifications_read():
    user = getattr(g, "current_user", {})
    updated = NotificationService.mark_all_as_read(str(user.get("id")), role="CLIENT")
    return jsonify({"message": "All notifications marked as read", "updated_count": updated}), 200

@client_bp.route("/notifications/<notif_id>/read", methods=["PUT"])
@roles_required("CLIENT")
def mark_notification_read(notif_id):
    user = getattr(g, "current_user", {})
    ok = NotificationService.mark_as_read(notif_id, str(user.get("id")), role="CLIENT")
    if not ok:
        return jsonify({"error": "Notification not found or unauthorized"}), 404
    return jsonify({"message": "Marked as read"}), 200

@client_bp.route("/notifications/<notif_id>", methods=["DELETE"])
@roles_required("CLIENT")
def delete_notification_endpoint(notif_id):
    user = getattr(g, "current_user", {})
    success = NotificationService.delete_notification(
        notification_id=notif_id,
        user_id=str(user.get("id")),
        role="CLIENT"
    )
    if not success:
        return jsonify({"error": "Notification not found"}), 404
    return jsonify({"message": "Notification deleted"}), 200

@client_bp.route("/notifications", methods=["DELETE"])
@roles_required("CLIENT")
def clear_all_notifications_endpoint():
    user = getattr(g, "current_user", {})
    count = NotificationService.clear_all_notifications(
        user_id=str(user.get("id")),
        role="CLIENT"
    )
    return jsonify({"message": f"Cleared {count} notifications.", "deleted_count": count}), 200

@client_bp.route("/profile", methods=["GET"])
@roles_required("CLIENT")
def get_profile():
    user = getattr(g, "current_user", {})
    return jsonify({"profile": serialize_safe_user(user)}), 200


@client_bp.route("/account/deactivate", methods=["POST"])
@roles_required("CLIENT")
def deactivate_my_account():
    user = getattr(g, "current_user", {})
    claims = getattr(g, "jwt_claims", {}) or {}
    actor_id = str(user.get("id"))
    data = request.get_json(silent=True) or {}

    requested_id = data.get("user_id") or data.get("citizen_id")
    if requested_id is not None and str(requested_id) != actor_id:
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            citizen_id=str(requested_id),
            actor_id=actor_id,
            actor_role="CLIENT",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "SELF_DEACTIVATE_IDOR"},
        )
        return jsonify({"error": "Forbidden: you can only deactivate your own account."}), 403

    if data.get("confirm") is not True:
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_ACTION_FAILED",
            citizen_id=actor_id,
            actor_id=actor_id,
            actor_role="CLIENT",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "SELF_DEACTIVATE", "error": "Missing explicit confirmation"},
        )
        return jsonify({"error": "Explicit confirmation is required to deactivate your account."}), 400

    res, code = AccountService.deactivate_citizen(
        target_user_id=actor_id,
        actor_id=actor_id,
        actor_role="CLIENT",
        reason=data.get("reason", ""),
        password=data.get("password", ""),
        require_password=True,
        current_jti=claims.get("jti"),
        ip_address=request.remote_addr,
    )
    return jsonify(res), code


@client_bp.route("/account/delete", methods=["POST"])
@client_bp.route("/account", methods=["DELETE"])
@roles_required("CLIENT")
def delete_my_account():
    user = getattr(g, "current_user", {})
    claims = getattr(g, "jwt_claims", {}) or {}
    actor_id = str(user.get("id"))
    data = request.get_json(silent=True) or {}

    requested_id = data.get("user_id") or data.get("citizen_id")
    if requested_id is not None and str(requested_id) != actor_id:
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            citizen_id=str(requested_id),
            actor_id=actor_id,
            actor_role="CLIENT",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "SELF_DELETE_IDOR"},
        )
        return jsonify({"error": "Forbidden: you can only delete your own account."}), 403

    if data.get("confirm") is not True:
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_ACTION_FAILED",
            citizen_id=actor_id,
            actor_id=actor_id,
            actor_role="CLIENT",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "SELF_DELETE", "error": "Missing explicit confirmation"},
        )
        return jsonify({"error": "Explicit confirmation is required to delete your account."}), 400

    if "confirmation_text" in data and str(data.get("confirmation_text") or "").strip().upper() != "DELETE":
        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_ACTION_FAILED",
            citizen_id=actor_id,
            actor_id=actor_id,
            actor_role="CLIENT",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "SELF_DELETE", "error": "Invalid confirmation_text"},
        )
        return jsonify({"error": "Please type DELETE to confirm account deletion."}), 400

    res, code = AccountService.delete_citizen(
        target_user_id=actor_id,
        actor_id=actor_id,
        actor_role="CLIENT",
        reason=data.get("reason", ""),
        password=data.get("password", ""),
        require_password=True,
        current_jti=claims.get("jti"),
        ip_address=request.remote_addr,
    )
    return jsonify(res), code
