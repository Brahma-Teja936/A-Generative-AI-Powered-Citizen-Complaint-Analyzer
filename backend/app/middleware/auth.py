from functools import wraps
from flask import request, jsonify, g
from bson import ObjectId
from backend.app.extensions import Database, decode_jwt_token
from backend.app.services.account_service import normalize_account_status

ALL_ADMIN_PERMISSIONS = [
    "VIEW_COMPLAINTS",
    "REVIEW_AI",
    "OVERRIDE_AI",
    "ASSIGN_DEPARTMENT",
    "REASSIGN_DEPARTMENT",
    "MANAGE_PROGRESS",
    "RESOLVE_COMPLAINT",
    "VIEW_ANALYTICS",
    "VIEW_MAP",
    "VIEW_CRITICAL",
    "VIEW_URGENT",
    "EMERGENCY_RESPONSE",
    "MANAGE_DEPARTMENTS",
    "MANAGE_EMERGENCY_SERVICES",
    "VIEW_AUDIT_LOGS",
    "MANAGE_USERS",
    "MANAGE_ADMINS",
    "DELETE_COMPLAINT"
]

def jwt_required(f):
    """
    Validates JWT Bearer token and attaches current user object from DB to flask.g.current_user.
    Verifies user is active (soft deactivation check).
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header or not auth_header.startswith("Bearer "):
            return jsonify({"error": "Authorization header missing or invalid format (Bearer token required)"}), 401

        token = auth_header.split(" ")[1].strip()
        decoded = decode_jwt_token(token)
        if "error" in decoded:
            return jsonify({"error": decoded["error"]}), 401

        user_id = decoded.get("sub")
        role = decoded.get("role")
        if not user_id:
            return jsonify({"error": "Malformed token claims"}), 401

        db = Database.get_db()
        if db is None:
            return jsonify({"error": "Database unavailable"}), 503

        # Check in users or departments/officers collection based on role claim
        if role == "DEPARTMENT":
            actor_type = decoded.get("actor_type")
            obj_id = ObjectId(user_id) if ObjectId.is_valid(user_id) else user_id
            officer = None
            dept = None

            if actor_type == "DEPARTMENT_OFFICER":
                officer = db.department_officers.find_one({"_id": obj_id})
            else:
                dept = db.departments.find_one({"_id": obj_id})
                if not dept:
                    officer = db.department_officers.find_one({"_id": obj_id})

            if officer is not None:
                officer_status = normalize_account_status(officer)
                if officer_status == "DELETED":
                    return jsonify({"error": "Department officer account has been deleted."}), 403
                if officer_status != "ACTIVE" or not officer.get("active", True):
                    return jsonify({"error": "Department officer account is deactivated."}), 403

                token_tv = int(decoded.get("tv", 0) or 0)
                off_tv = int(officer.get("token_version", 0) or 0)
                if token_tv != off_tv:
                    return jsonify({"error": "Session invalidated. Please sign in again."}), 401

                jti = decoded.get("jti")
                if jti and db.revoked_tokens.find_one({"jti": str(jti)}):
                    return jsonify({"error": "Session has been revoked. Please sign in again."}), 401

                dept_oid = ObjectId(officer["department_id"]) if ObjectId.is_valid(str(officer.get("department_id"))) else officer.get("department_id")
                dept = db.departments.find_one({"_id": dept_oid})
                if not dept or normalize_account_status(dept) != "ACTIVE" or not dept.get("active", True):
                    return jsonify({"error": "Assigned department account is inactive or not found."}), 403

                if officer.get("must_change_password") is True:
                    allowed_paths = {"/api/auth/change-password", "/api/auth/me", "/api/auth/logout"}
                    if request.path not in allowed_paths:
                        return jsonify({
                            "error": "Password change required before accessing department resources.",
                            "must_change_password": True,
                        }), 403

                merged = dict(dept)
                merged["id"] = str(dept["_id"])
                merged["department_id"] = str(dept["_id"])
                merged["officer_id"] = str(officer["_id"])
                merged["actor_id"] = str(officer["_id"])
                merged["actor_type"] = "DEPARTMENT_OFFICER"
                merged["officer_name"] = officer.get("officer_name")
                merged["employee_id"] = officer.get("employee_id")
                merged["officer_email"] = officer.get("email")
                merged["officer_role"] = officer.get("officer_role")
                merged["phone"] = officer.get("phone")
                merged["username"] = officer.get("username")
                merged["account_status"] = officer_status
                merged["must_change_password"] = bool(officer.get("must_change_password", False))
                merged["role"] = "DEPARTMENT"
                g.current_user = merged
                g.jwt_claims = decoded
            else:
                if not dept:
                    return jsonify({"error": "Department account inactive or not found"}), 403
                dept_status = normalize_account_status(dept)
                if dept_status == "DELETED":
                    return jsonify({"error": "Department account has been deleted."}), 403
                if dept_status != "ACTIVE" or not dept.get("active", True):
                    return jsonify({"error": "Department account inactive or not found"}), 403

                # Verify token has not been invalidated by a password reset, deactivation, or change
                token_tv = int(decoded.get("tv", 0) or 0)
                dept_tv = int(dept.get("token_version", 0) or 0)
                if token_tv != dept_tv:
                    return jsonify({"error": "Session invalidated due to password reset or update. Please sign in again."}), 401

                jti = decoded.get("jti")
                if jti and db.revoked_tokens.find_one({"jti": str(jti)}):
                    return jsonify({"error": "Session has been revoked. Please sign in again."}), 401

                # Enforce mandatory password change after temporary-password login
                if dept.get("must_change_password") is True:
                    allowed_paths = {"/api/auth/change-password", "/api/auth/me", "/api/auth/logout"}
                    if request.path not in allowed_paths:
                        return jsonify({
                            "error": "Password change required before accessing department resources.",
                            "must_change_password": True,
                        }), 403

                dept["id"] = str(dept["_id"])
                dept["department_id"] = str(dept["_id"])
                dept["officer_id"] = str(dept["_id"])
                dept["actor_id"] = str(dept["_id"])
                dept["actor_type"] = "DEPARTMENT"
                dept["account_status"] = dept_status
                dept["role"] = "DEPARTMENT"
                g.current_user = dept
                g.jwt_claims = decoded
        else:
            user = db.users.find_one({"_id": ObjectId(user_id) if ObjectId.is_valid(user_id) else user_id})
            if not user:
                return jsonify({"error": "User account not found"}), 403

            account_status = normalize_account_status(user)
            if account_status == "DELETED":
                return jsonify({"error": "This account has been deleted and can no longer be accessed."}), 403
            if account_status != "ACTIVE" or not user.get("active", True):
                return jsonify({"error": "User account is deactivated or not found"}), 403

            token_tv = int(decoded.get("tv", 0) or 0)
            user_tv = int(user.get("token_version", 0) or 0)
            if token_tv != user_tv:
                return jsonify({"error": "Session invalidated. Please sign in again."}), 401

            jti = decoded.get("jti")
            if jti and db.revoked_tokens.find_one({"jti": str(jti)}):
                return jsonify({"error": "Session has been revoked. Please sign in again."}), 401

            user["id"] = str(user["_id"])
            user["account_status"] = account_status
            # Never trust token's role; take role directly from verified DB record!
            g.current_user = user
            g.jwt_claims = decoded

        return f(*args, **kwargs)
    return decorated

def roles_required(*allowed_roles):
    """
    Decorator requiring the authenticated user to hold one of the specified roles.
    """
    def decorator(f):
        @wraps(f)
        @jwt_required
        def decorated_function(*args, **kwargs):
            user = getattr(g, "current_user", None)
            if not user or user.get("role") not in allowed_roles:
                return jsonify({
                    "error": "Forbidden", 
                    "message": f"Access denied. Requires one of roles: {', '.join(allowed_roles)}"
                }), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def permissions_required(*required_permissions):
    """
    Decorator requiring the user (ADMIN or SUPER_ADMIN) to have specific permissions.
    SUPER_ADMIN bypasses all permission checks.
    """
    def decorator(f):
        @wraps(f)
        @jwt_required
        def decorated_function(*args, **kwargs):
            user = getattr(g, "current_user", None)
            if not user:
                return jsonify({"error": "Unauthorized"}), 401

            role = user.get("role")
            if role == "SUPER_ADMIN":
                return f(*args, **kwargs) # Super admin has all permissions

            if role != "ADMIN":
                return jsonify({"error": "Forbidden", "message": "Admin privileges required"}), 403

            user_permissions = set(user.get("permissions", []))
            for perm in required_permissions:
                if perm not in user_permissions:
                    return jsonify({
                        "error": "Forbidden",
                        "message": f"Missing required permission: {perm}"
                    }), 403

            return f(*args, **kwargs)
        return decorated_function
    return decorator
