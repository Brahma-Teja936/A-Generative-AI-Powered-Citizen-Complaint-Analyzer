import datetime
import uuid
from flask import Blueprint, request, jsonify, g
from bson import ObjectId
from backend.app.extensions import Database, hash_password, verify_password, generate_jwt_token, serialize_doc
from backend.app.utils.audit import log_audit
from backend.app.middleware.auth import jwt_required
from backend.app.services.recovery_service import RecoveryService
from backend.app.services.account_service import AccountService, normalize_account_status, serialize_safe_user

auth_bp = Blueprint("auth", __name__)

@auth_bp.route("/register", methods=["POST"])
def register():
    """
    Registers a new CLIENT citizen account.
    """
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    username = data.get("username", "").strip().lower()
    phone = data.get("phone", "").strip()
    password = data.get("password", "")

    if not name or not email or not username or not password:
        return jsonify({"error": "Name, email, username, and password are required."}), 400

    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 500

    # Check for existing email or username
    if db.users.find_one({"$or": [{"email": email}, {"username": username}]}):
        return jsonify({"error": "An account with this email or username already exists."}), 409

    now = datetime.datetime.now(datetime.timezone.utc)
    user_doc = {
        "name": name,
        "email": email,
        "username": username,
        "phone": phone,
        "password_hash": hash_password(password),
        "role": "CLIENT",
        "permissions": [],
        "active": True,
        "account_status": "ACTIVE",
        "token_version": 0,
        "created_by": "SELF_REGISTRATION",
        "created_at": now,
        "updated_at": now,
        "last_login": None
    }

    res = db.users.insert_one(user_doc)
    user_doc["_id"] = res.inserted_id

    # Issue JWT token
    jti = str(uuid.uuid4())
    token = generate_jwt_token({
        "sub": str(res.inserted_id),
        "role": "CLIENT",
        "name": name,
        "email": email,
        "tv": 0,
        "jti": jti,
    })
    AccountService.record_session(
        user_id=str(res.inserted_id),
        jti=jti,
        token_version=0,
        ip_address=request.remote_addr,
        user_agent=request.headers.get("User-Agent"),
    )

    safe_user = serialize_safe_user(user_doc)

    return jsonify({
        "message": "Citizen registered successfully",
        "token": token,
        "user": safe_user
    }), 201

@auth_bp.route("/login", methods=["POST"])
def login():
    """
    Universal login for CLIENTs and ADMINs.
    """
    data = request.get_json() or {}
    identifier = data.get("identifier", "").strip().lower() # email or username
    password = data.get("password", "")

    if not identifier or not password:
        return jsonify({"error": "Username/Email and password required."}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 500

    user = db.users.find_one({
        "$or": [{"email": identifier}, {"username": identifier}]
    })

    if not user or not verify_password(password, user.get("password_hash", "")):
        log_audit(
            action="LOGIN_FAILED",
            metadata={"identifier": identifier, "ip": request.remote_addr}
        )
        return jsonify({"error": "Invalid username/email or password."}), 401

    account_status = normalize_account_status(user)
    if account_status == "DELETED":
        log_audit(
            action="LOGIN_BLOCKED_DELETED",
            target_id=str(user["_id"]),
            metadata={"identifier": identifier, "role": user.get("role"), "account_status": account_status, "ip": request.remote_addr}
        )
        return jsonify({"error": "This account has been deleted and can no longer be accessed."}), 403

    if account_status != "ACTIVE" or not user.get("active", True):
        log_audit(
            action="LOGIN_BLOCKED_INACTIVE",
            target_id=str(user["_id"]),
            metadata={"identifier": identifier, "role": user.get("role"), "account_status": account_status, "ip": request.remote_addr}
        )
        return jsonify({"error": "Account has been deactivated. Please contact Super Admin support."}), 403

    now = datetime.datetime.now(datetime.timezone.utc)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"last_login": now}})

    token_version = int(user.get("token_version", 0) or 0)
    jti = str(uuid.uuid4())
    token = generate_jwt_token({
        "sub": str(user["_id"]),
        "role": user.get("role"),
        "name": user.get("name"),
        "email": user.get("email"),
        "tv": token_version,
        "jti": jti,
    })
    AccountService.record_session(
        user_id=str(user["_id"]),
        jti=jti,
        token_version=token_version,
        ip_address=request.remote_addr,
        user_agent=request.headers.get("User-Agent"),
    )

    log_audit(
        action=f"{user.get('role')}_LOGIN",
        admin_id=str(user["_id"]) if user.get("role") in ["ADMIN", "SUPER_ADMIN"] else None,
        target_id=str(user["_id"]),
        metadata={"ip": request.remote_addr}
    )

    safe_user = serialize_safe_user(user)

    return jsonify({
        "message": "Login successful",
        "token": token,
        "user": safe_user
    }), 200

@auth_bp.route("/admin/login", methods=["POST"])
def admin_login():
    """
    Dedicated endpoint for ADMIN and SUPER_ADMIN authentication.
    """
    data = request.get_json() or {}
    identifier = data.get("identifier", "").strip().lower()
    password = data.get("password", "")

    if not identifier or not password:
        return jsonify({"error": "Username/Email and password required."}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 500

    user = db.users.find_one({
        "$or": [{"email": identifier}, {"username": identifier}],
        "role": {"$in": ["ADMIN", "SUPER_ADMIN"]}
    })

    if not user or not verify_password(password, user.get("password_hash", "")):
        log_audit(
            action="ADMIN_FAILED_LOGIN",
            metadata={"identifier": identifier, "ip": request.remote_addr}
        )
        return jsonify({"error": "Invalid administrator credentials."}), 401

    if not user.get("active", True):
        return jsonify({"error": "Administrator account deactivated."}), 403

    now = datetime.datetime.now(datetime.timezone.utc)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"last_login": now}})

    token_version = int(user.get("token_version", 0) or 0)
    jti = str(uuid.uuid4())
    token = generate_jwt_token({
        "sub": str(user["_id"]),
        "role": user.get("role"),
        "name": user.get("name"),
        "email": user.get("email"),
        "tv": token_version,
        "jti": jti,
    })
    AccountService.record_session(
        user_id=str(user["_id"]),
        jti=jti,
        token_version=token_version,
        ip_address=request.remote_addr,
        user_agent=request.headers.get("User-Agent"),
    )

    log_audit(
        action="ADMIN_LOGIN",
        admin_id=str(user["_id"]),
        target_id=str(user["_id"])
    )

    safe_user = serialize_doc(user)
    safe_user.pop("password_hash", None)
    safe_user.pop("latest_password_plain", None)

    return jsonify({
        "message": "Admin login successful",
        "token": token,
        "user": safe_user
    }), 200

@auth_bp.route("/department/login", methods=["POST"])
def department_login():
    """
    Dedicated endpoint for DEPARTMENT and DEPARTMENT_OFFICER authentication.
    """
    data = request.get_json() or {}
    identifier = data.get("identifier", "").strip().lower()
    password = data.get("password", "")

    if not identifier or not password:
        return jsonify({"error": "Department email/username and password required."}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 500

    dept = db.departments.find_one({
        "$or": [{"department_email": identifier}, {"username": identifier}]
    })
    officer = None
    if not dept:
        officer = db.department_officers.find_one({
            "$or": [
                {"email": identifier},
                {"username": identifier},
                {"employee_id": identifier.upper()},
                {"employee_id": identifier},
            ]
        })

    if officer is not None:
        if not verify_password(password, officer.get("password_hash", "")):
            log_audit(
                action="DEPARTMENT_LOGIN_FAILED",
                target_id=str(officer["_id"]),
                metadata={"identifier": identifier, "actor_type": "DEPARTMENT_OFFICER", "ip": request.remote_addr},
            )
            return jsonify({"error": "Invalid department credentials."}), 401

        off_status = normalize_account_status(officer)
        if off_status == "DELETED":
            log_audit(
                action="DEPARTMENT_LOGIN_BLOCKED_DELETED",
                target_id=str(officer["_id"]),
                metadata={"identifier": identifier, "actor_type": "DEPARTMENT_OFFICER", "ip": request.remote_addr},
            )
            return jsonify({"error": "This department officer account has been deleted and can no longer be accessed."}), 403
        if off_status != "ACTIVE" or not officer.get("active", True):
            log_audit(
                action="DEPARTMENT_LOGIN_BLOCKED_INACTIVE",
                target_id=str(officer["_id"]),
                metadata={"identifier": identifier, "actor_type": "DEPARTMENT_OFFICER", "ip": request.remote_addr},
            )
            return jsonify({"error": "Department officer account is deactivated. Please contact Super Admin."}), 403

        dept_oid = ObjectId(officer["department_id"]) if ObjectId.is_valid(str(officer.get("department_id"))) else officer.get("department_id")
        parent_dept = db.departments.find_one({"_id": dept_oid})
        if not parent_dept or normalize_account_status(parent_dept) != "ACTIVE" or not parent_dept.get("active", True):
            return jsonify({"error": "Assigned department account is deactivated."}), 403

        now = datetime.datetime.now(datetime.timezone.utc)
        db.department_officers.update_one({"_id": officer["_id"]}, {"$set": {"last_login": now}})

        token_version = int(officer.get("token_version", 0) or 0)
        jti = str(uuid.uuid4())
        token = generate_jwt_token({
            "sub": str(officer["_id"]),
            "role": "DEPARTMENT",
            "actor_type": "DEPARTMENT_OFFICER",
            "department_id": str(parent_dept["_id"]),
            "name": officer.get("officer_name"),
            "email": officer.get("email"),
            "tv": token_version,
            "jti": jti,
        })
        AccountService.record_session(
            user_id=str(officer["_id"]),
            jti=jti,
            token_version=token_version,
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent"),
        )
        log_audit(
            action="DEPARTMENT_OFFICER_LOGIN",
            target_id=str(officer["_id"]),
            metadata={"department_id": str(parent_dept["_id"]), "ip": request.remote_addr},
        )

        safe_user = serialize_doc(parent_dept)
        safe_user.pop("password_hash", None)
        safe_user.pop("latest_password_plain", None)
        safe_user["id"] = str(parent_dept["_id"])
        safe_user["department_id"] = str(parent_dept["_id"])
        safe_user["officer_id"] = str(officer["_id"])
        safe_user["actor_id"] = str(officer["_id"])
        safe_user["actor_type"] = "DEPARTMENT_OFFICER"
        safe_user["officer_name"] = officer.get("officer_name")
        safe_user["employee_id"] = officer.get("employee_id")
        safe_user["officer_email"] = officer.get("email")
        safe_user["officer_role"] = officer.get("officer_role")
        safe_user["phone"] = officer.get("phone")
        safe_user["username"] = officer.get("username")
        safe_user["account_status"] = off_status
        safe_user["role"] = "DEPARTMENT"
        safe_user["must_change_password"] = bool(officer.get("must_change_password", False))

        return jsonify({
            "message": "Department officer login successful",
            "token": token,
            "user": safe_user,
        }), 200

    if not dept or not verify_password(password, dept.get("password_hash", "")):
        return jsonify({"error": "Invalid department credentials."}), 401

    dept_status = normalize_account_status(dept)
    if dept_status == "DELETED":
        return jsonify({"error": "Department account has been deleted."}), 403
    if dept_status != "ACTIVE" or not dept.get("active", True):
        return jsonify({"error": "Department account is deactivated."}), 403

    if dept.get("must_change_password") and dept.get("temp_password_expires_at"):
        expires_at = dept["temp_password_expires_at"]
        if hasattr(expires_at, "tzinfo") and expires_at.tzinfo is not None:
            expires_at = expires_at.replace(tzinfo=None)
        if datetime.datetime.utcnow() > expires_at:
            return jsonify({
                "error": "Your temporary password has expired. Please submit a new Forgot Password request."
            }), 401

    now = datetime.datetime.now(datetime.timezone.utc)
    db.departments.update_one({"_id": dept["_id"]}, {"$set": {"last_login": now}})

    token_version = int(dept.get("token_version", 0) or 0)
    jti = str(uuid.uuid4())
    token = generate_jwt_token({
        "sub": str(dept["_id"]),
        "role": "DEPARTMENT",
        "actor_type": "DEPARTMENT",
        "name": dept.get("department_name"),
        "email": dept.get("department_email"),
        "tv": token_version,
        "jti": jti,
    })
    AccountService.record_session(
        user_id=str(dept["_id"]),
        jti=jti,
        token_version=token_version,
        ip_address=request.remote_addr,
        user_agent=request.headers.get("User-Agent"),
    )

    safe_dept = serialize_doc(dept)
    safe_dept.pop("password_hash", None)
    safe_dept.pop("latest_password_plain", None)
    safe_dept["id"] = str(dept["_id"])
    safe_dept["department_id"] = str(dept["_id"])
    safe_dept["officer_id"] = str(dept["_id"])
    safe_dept["actor_id"] = str(dept["_id"])
    safe_dept["actor_type"] = "DEPARTMENT"
    safe_dept["account_status"] = dept_status
    safe_dept["role"] = "DEPARTMENT"
    safe_dept["must_change_password"] = bool(dept.get("must_change_password", False))

    return jsonify({
        "message": "Department login successful",
        "token": token,
        "user": safe_dept
    }), 200


@auth_bp.route("/department/forgot-password", methods=["POST"])
def department_forgot_password():
    """
    Public endpoint allowing a department officer/account to request password recovery.
    Rate-limited and never reveals whether an email corresponds to an active account.
    """
    data = request.get_json() or {}
    email = data.get("email", "")
    message = data.get("message") or data.get("reason") or ""
    forwarded_for = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    client_ip = forwarded_for or request.remote_addr or "unknown"
    res, code = RecoveryService.submit_request(email=email, reason=message, client_ip=client_ip)
    return jsonify(res), code

@auth_bp.route("/logout", methods=["POST"])
@jwt_required
def logout():
    """
    Logs user logout action and revokes active token identifier if present.
    """
    user = getattr(g, "current_user", {})
    claims = getattr(g, "jwt_claims", {}) or {}
    jti = claims.get("jti")
    if jti:
        db = Database.get_db()
        if db is not None:
            now = datetime.datetime.now(datetime.timezone.utc)
            try:
                if not db.revoked_tokens.find_one({"jti": str(jti)}):
                    db.revoked_tokens.insert_one({
                        "jti": str(jti),
                        "user_id": str(user.get("id")),
                        "reason": "USER_LOGOUT",
                        "revoked_at": now,
                    })
                db.user_sessions.update_many(
                    {"jti": str(jti), "revoked": False},
                    {"$set": {"revoked": True, "revoked_at": now, "revoked_reason": "USER_LOGOUT"}},
                )
            except Exception:
                pass

    log_audit(
        action=f"{user.get('role', 'USER')}_LOGOUT",
        admin_id=str(user.get("id")) if user.get("role") in ["ADMIN", "SUPER_ADMIN"] else None,
        target_id=str(user.get("id"))
    )
    return jsonify({"message": "Successfully logged out"}), 200

@auth_bp.route("/me", methods=["GET"])
@jwt_required
def get_current_profile():
    user = getattr(g, "current_user", {})
    if user.get("role") == "DEPARTMENT":
        safe = serialize_doc(user)
        if isinstance(safe, dict):
            safe.pop("password_hash", None)
            safe.pop("latest_password_plain", None)
    else:
        safe = serialize_safe_user(user)
    return jsonify({"user": safe}), 200

@auth_bp.route("/change-password", methods=["POST"])
@jwt_required
def change_password():
    """
    Universal password update for authenticated users (CLIENT, ADMIN, SUPER_ADMIN, DEPARTMENT).
    Verifies current password with bcrypt, updates hash, and tracks metadata.
    """
    user = getattr(g, "current_user", {})
    user_id = str(user.get("id"))
    role = user.get("role")

    data = request.get_json() or {}
    current_pw = data.get("current_password", "")
    new_pw = data.get("new_password", "")

    if not current_pw or not new_pw:
        return jsonify({"error": "Current password and new password are required."}), 400

    if len(new_pw) < 6:
        return jsonify({"error": "New password must be at least 6 characters long."}), 400

    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 500

    now = datetime.datetime.utcnow()
    response_payload = {"message": "Password updated successfully."}

    if role == "DEPARTMENT":
        if user.get("actor_type") == "DEPARTMENT_OFFICER":
            off_id = str(user.get("officer_id"))
            off_oid = ObjectId(off_id) if ObjectId.is_valid(off_id) else off_id
            officer = db.department_officers.find_one({"_id": off_oid})
            if not officer or not verify_password(current_pw, officer.get("password_hash", "")):
                return jsonify({"error": "Current password does not match our records."}), 401
            if current_pw == new_pw or verify_password(new_pw, officer.get("password_hash", "")):
                return jsonify({"error": "New password cannot be the same as your current password."}), 400
            new_hash = hash_password(new_pw)
            new_tv = int(officer.get("token_version", 0) or 0) + 1
            db.department_officers.update_one(
                {"_id": off_oid},
                {"$set": {
                    "password_hash": new_hash,
                    "token_version": new_tv,
                    "last_password_change": now,
                    "updated_at": now,
                }},
            )
            fresh_token = generate_jwt_token({
                "sub": off_id,
                "role": "DEPARTMENT",
                "actor_type": "DEPARTMENT_OFFICER",
                "department_id": str(user.get("department_id") or user.get("id")),
                "name": officer.get("officer_name"),
                "email": officer.get("email"),
                "tv": new_tv,
                "jti": str(uuid.uuid4()),
            })
            response_payload["token"] = fresh_token
        else:
            obj_id = ObjectId(user_id) if ObjectId.is_valid(user_id) else user_id
            dept = db.departments.find_one({"_id": obj_id})
            if not dept or not verify_password(current_pw, dept.get("password_hash", "")):
                return jsonify({"error": "Current password does not match our records."}), 401

            is_forced_reset = bool(dept.get("must_change_password", False))
            if is_forced_reset and dept.get("temp_password_expires_at"):
                expires_at = dept["temp_password_expires_at"]
                if hasattr(expires_at, "tzinfo") and expires_at.tzinfo is not None:
                    expires_at = expires_at.replace(tzinfo=None)
                if now > expires_at:
                    return jsonify({
                        "error": "Your temporary password has expired. Submit a new Forgot Password request."
                    }), 401

            if current_pw == new_pw or verify_password(new_pw, dept.get("password_hash", "")):
                return jsonify({"error": "New password cannot be the same as your temporary or current password."}), 400

            if is_forced_reset:
                has_upper = any(c.isupper() for c in new_pw)
                has_lower = any(c.islower() for c in new_pw)
                has_digit = any(c.isdigit() for c in new_pw)
                if len(new_pw) < 8 or not (has_upper and has_lower and has_digit):
                    return jsonify({
                        "error": "New permanent password must be at least 8 characters with uppercase, lowercase, and a number."
                    }), 400

            new_hash = hash_password(new_pw)
            temp_req_id = dept.get("temp_password_request_id")
            new_tv = int(dept.get("token_version", 0)) + 1

            db.departments.update_one(
                {"_id": obj_id},
                {
                    "$set": {
                        "password_hash": new_hash,
                        "must_change_password": False,
                        "token_version": new_tv,
                        "last_password_change": now,
                        "password_updated_by": f"DEPARTMENT:{dept.get('username')}",
                        "updated_at": now,
                    },
                    "$unset": {
                        "latest_password_plain": "",
                        "temp_password_expires_at": "",
                        "temp_password_issued_at": "",
                        "temp_password_request_id": "",
                    },
                },
            )

            if is_forced_reset:
                RecoveryService.record_password_change_completion(str(dept["_id"]), temp_req_id)

            updated_dept = db.departments.find_one({"_id": obj_id})
            fresh_token = generate_jwt_token({
                "sub": str(dept["_id"]),
                "role": "DEPARTMENT",
                "actor_type": "DEPARTMENT",
                "name": dept.get("department_name"),
                "email": dept.get("department_email"),
                "tv": new_tv,
            })
            safe_dept = serialize_doc(updated_dept or dept)
            safe_dept.pop("password_hash", None)
            safe_dept.pop("latest_password_plain", None)
            safe_dept["id"] = str(dept["_id"])
            safe_dept["role"] = "DEPARTMENT"
            safe_dept["must_change_password"] = False
            response_payload["token"] = fresh_token
            response_payload["user"] = safe_dept
    else:
        new_hash = hash_password(new_pw)
        obj_id = ObjectId(user_id) if ObjectId.is_valid(user_id) else user_id
        user_doc = db.users.find_one({"_id": obj_id})
        if not user_doc or not verify_password(current_pw, user_doc.get("password_hash", "")):
            return jsonify({"error": "Current password does not match our records."}), 401

        db.users.update_one(
            {"_id": obj_id},
            {"$set": {
                "password_hash": new_hash,
                "last_password_change": now,
                "password_updated_by": f"{role}:{user_doc.get('username') or user_doc.get('email')}",
                "updated_at": now
            },
            "$unset": {"latest_password_plain": ""}}
        )

    log_audit(
        action=f"{role}_PASSWORD_CHANGED",
        admin_id=user_id if role in ["ADMIN", "SUPER_ADMIN"] else None,
        target_id=user_id
    )

    return jsonify(response_payload), 200
