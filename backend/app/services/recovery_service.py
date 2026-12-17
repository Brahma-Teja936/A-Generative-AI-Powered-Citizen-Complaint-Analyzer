import hashlib
import hmac
import secrets
import string
from datetime import datetime, timedelta
from bson import ObjectId

from backend.config import Config
from backend.app.extensions import Database, hash_password, serialize_doc
from backend.app.services.email_service import EmailService
from backend.app.services.notification_service import NotificationService
from backend.app.utils.audit import log_audit


RECOVERY_STATUS_PENDING = "Pending Verification"
RECOVERY_STATUS_UNDER_REVIEW = "Under Review"
RECOVERY_STATUS_VERIFIED = "Verified"
RECOVERY_STATUS_REJECTED = "Rejected"
RECOVERY_STATUS_COMPLETED = "Password Reset Completed"

ACTIVE_RECOVERY_STATUSES = [
    RECOVERY_STATUS_PENDING,
    RECOVERY_STATUS_UNDER_REVIEW,
    RECOVERY_STATUS_VERIFIED,
]

VALID_RECOVERY_STATUSES = [
    RECOVERY_STATUS_PENDING,
    RECOVERY_STATUS_UNDER_REVIEW,
    RECOVERY_STATUS_VERIFIED,
    RECOVERY_STATUS_REJECTED,
    RECOVERY_STATUS_COMPLETED,
]


def _hash_code(code: str) -> str:
    """Return SHA-256 hex digest for verification codes (never store plaintext)."""
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


def _generate_verification_code() -> str:
    """Generate an 8-character alphanumeric verification code."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def _generate_temp_password(length: int = 14) -> str:
    """Generate a strong random temporary password satisfying strict complexity rules."""
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    lower = "abcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    symbols = "!@#$%^&*"
    required = [
        secrets.choice(upper),
        secrets.choice(upper),
        secrets.choice(lower),
        secrets.choice(lower),
        secrets.choice(digits),
        secrets.choice(digits),
        secrets.choice(symbols),
        secrets.choice(symbols),
    ]
    pool = upper + lower + digits + symbols
    rest = [secrets.choice(pool) for _ in range(max(4, length - len(required)))]
    chars = required + rest
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _generate_request_id() -> str:
    year = datetime.utcnow().year
    suffix = secrets.token_hex(4).upper()
    return f"REC-{year}-{suffix}"


def _dept_query(dept_id: str) -> dict:
    if ObjectId.is_valid(str(dept_id)):
        return {"_id": ObjectId(str(dept_id))}
    return {"_id": dept_id}


def _safe_request_doc(doc: dict) -> dict:
    """Strip sensitive verification hashes and normalize response fields."""
    if not doc:
        return {}
    safe = serialize_doc(doc)
    safe.pop("verification_code_hash", None)
    safe.pop("temp_password_hash", None)
    return safe


def _append_audit_event(request_id: str, event: dict):
    """Append an immutable audit entry both inside the request doc and global audit_logs."""
    db = Database.get_db()
    if db is None:
        return
    db.password_recovery_requests.update_one(
        {"request_id": request_id},
        {"$push": {"audit_trail": event}},
    )


class RecoveryService:
    @staticmethod
    def _is_rate_limited(rate_keys: list) -> bool:
        """Check and record rate limit attempts in MongoDB without $gt/$lte operators."""
        db = Database.get_db()
        if db is None:
            return False
        now = datetime.utcnow()
        window_start = now - timedelta(minutes=Config.RECOVERY_RATE_WINDOW_MINUTES)
        for key in rate_keys:
            if not key:
                continue
            entries = list(db.recovery_rate_limits.find({"key": key}))
            recent_count = sum(
                1 for e in entries
                if isinstance(e.get("created_at"), datetime) and e["created_at"] >= window_start
            )
            if recent_count >= Config.RECOVERY_RATE_LIMIT_MAX:
                return True
        # Record attempts for all non-empty keys
        for key in rate_keys:
            if key:
                db.recovery_rate_limits.insert_one({"key": key, "created_at": now})
        return False

    @staticmethod
    def submit_request(email: str, reason: str, client_ip: str = None) -> tuple:
        """
        Public endpoint handler for department password recovery requests.
        Never discloses whether the email belongs to an account.
        """
        normalized_email = (email or "").strip().lower()
        clean_reason = (reason or "").strip()

        if not normalized_email or "@" not in normalized_email:
            return {"error": "Please enter a valid official department email address."}, 400
        if len(clean_reason) < 10:
            return {"error": "Please provide a clear explanation (at least 10 characters)."}, 400
        if len(clean_reason) > 1000:
            return {"error": "Explanation message is too long (maximum 1000 characters)."}, 400

        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable."}, 503

        rate_keys = [
            f"ip:{client_ip or 'unknown'}",
            f"email:{normalized_email}",
        ]
        if RecoveryService._is_rate_limited(rate_keys):
            return {
                "error": "Too many recovery requests submitted recently. Please wait before trying again."
            }, 429

        generic_response = {
            "message": (
                "If the entered email matches an active registered department account, "
                "a password recovery request has been logged for Super Admin verification."
            )
        }

        dept = db.departments.find_one({"department_email": normalized_email})
        if not dept or not dept.get("active", True):
            # Log failed/unmatched attempt internally without leaking existence to caller
            log_audit(
                action="DEPT_PASSWORD_RECOVERY_UNMATCHED",
                metadata={"ip": client_ip or "unknown", "email_hash": _hash_code(normalized_email)},
            )
            return generic_response, 202

        dept_id_str = str(dept["_id"])
        existing_active = db.password_recovery_requests.find_one({
            "department_id": dept_id_str,
            "status": {"$in": ACTIVE_RECOVERY_STATUSES},
        })
        if existing_active:
            log_audit(
                action="DEPT_PASSWORD_RECOVERY_DUPLICATE_IGNORED",
                target_id=dept_id_str,
                metadata={"existing_request_id": existing_active.get("request_id")},
            )
            return generic_response, 202

        now = datetime.utcnow()
        request_id = _generate_request_id()
        initial_audit = {
            "event": "REQUEST_SUBMITTED",
            "request_id": request_id,
            "department_id": dept_id_str,
            "department_name": dept.get("department_name"),
            "timestamp": now.isoformat(),
            "actor_role": "DEPARTMENT_PUBLIC",
            "ip": client_ip or "unknown",
        }

        doc = {
            "request_id": request_id,
            "department_id": dept_id_str,
            "department_name": dept.get("department_name"),
            "department_email": dept.get("department_email"),
            "department_username": dept.get("username"),
            "request_message": clean_reason,
            "status": RECOVERY_STATUS_PENDING,
            "verification_result": None,
            "verified_by": None,
            "verified_at": None,
            "verification_code_issued_at": None,
            "verification_code_expires_at": None,
            "verification_code_sent_status": None,
            "verification_attempts": 0,
            "rejected_by": None,
            "rejected_at": None,
            "rejection_reason": None,
            "reset_performed_by": None,
            "password_reset_at": None,
            "email_delivery_status": None,
            "email_delivery_error": None,
            "email_retry_count": 0,
            "password_changed_at": None,
            "created_at": now,
            "updated_at": now,
            "audit_trail": [initial_audit],
        }
        db.password_recovery_requests.insert_one(doc)

        log_audit(
            action="DEPT_PASSWORD_RECOVERY_REQUESTED",
            target_id=dept_id_str,
            metadata={
                "request_id": request_id,
                "department_name": dept.get("department_name"),
            },
        )

        # Notify Super Admins strictly by user_id so regular ADMINs do not receive recovery alerts
        super_admins = list(db.users.find({"role": "SUPER_ADMIN"}))
        notif_title = f"Password Recovery Request: {dept.get('department_name')}"
        notif_msg = (
            f"{dept.get('department_name')} ({dept.get('department_email')}) submitted a password recovery request "
            f"[{request_id}]. Verification is required before password reset."
        )
        if super_admins:
            for sa in super_admins:
                if sa.get("active", True):
                    NotificationService.create_notification(
                        user_id=str(sa["_id"]),
                        role="SUPER_ADMIN",
                        title=notif_title,
                        message=notif_msg,
                        notification_type="WARNING",
                        link="/admin/dashboard",
                        extra_fields={"request_id": request_id, "department_id": dept_id_str},
                    )
        else:
            NotificationService.create_notification(
                role="SUPER_ADMIN",
                title=notif_title,
                message=notif_msg,
                notification_type="WARNING",
                link="/admin/dashboard",
                extra_fields={"request_id": request_id, "department_id": dept_id_str},
            )

        # Notify Department (in-app + email confirmation to registered email)
        NotificationService.create_notification(
            user_id=dept_id_str,
            role="DEPARTMENT",
            title="Password Recovery Request Received",
            message=(
                f"Your password recovery request ({request_id}) has been submitted and is pending Super Admin verification."
            ),
            notification_type="INFO",
            link="/department/dashboard",
            extra_fields={"request_id": request_id},
        )
        EmailService.send_idempotent_email(
            complaint_id=request_id,
            email_type="RECOVERY_SUBMITTED",
            event_id=f"{request_id}:submitted",
            recipient=dept.get("department_email"),
            subject=f"[Civic AI] Password Recovery Request Received ({request_id})",
            body_text=(
                f"Hello {dept.get('department_name')},\n\n"
                f"A password recovery request ({request_id}) was submitted for your department account on "
                f"{now.strftime('%Y-%m-%d %H:%M UTC')}.\n\n"
                f"A Super Admin will review and verify this request before issuing a temporary password.\n"
                f"If you did not submit this request, please alert the Civic AI Super Admin immediately.\n"
            ),
        )

        return generic_response, 202

    @staticmethod
    def list_requests(status_filter: str = None) -> list:
        db = Database.get_db()
        if db is None:
            return []
        query = {}
        if status_filter and status_filter != "ALL":
            query["status"] = status_filter
        docs = list(db.password_recovery_requests.find(query))
        docs.sort(key=lambda d: d.get("created_at") or datetime.min, reverse=True)
        return [_safe_request_doc(d) for d in docs]

    @staticmethod
    def get_request_detail(request_id: str) -> dict:
        db = Database.get_db()
        if db is None:
            return None
        doc = db.password_recovery_requests.find_one({"request_id": request_id})
        if not doc:
            return None
        safe = _safe_request_doc(doc)
        dept = db.departments.find_one(_dept_query(doc["department_id"]))
        if dept:
            safe["department_active"] = bool(dept.get("active", True))
            safe["department_must_change_password"] = bool(dept.get("must_change_password", False))
            safe["last_password_change"] = (
                dept.get("last_password_change").isoformat()
                if isinstance(dept.get("last_password_change"), datetime)
                else dept.get("last_password_change")
            )
        return safe

    @staticmethod
    def mark_under_review_and_issue_code(request_id: str, admin_id: str, admin_email: str = None) -> tuple:
        """
        Transition request to Under Review and send a one-time verification code strictly
        to the department's DB-registered email address (never returned in API/logs/DB plaintext).
        """
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable."}, 503
        doc = db.password_recovery_requests.find_one({"request_id": request_id})
        if not doc:
            return {"error": "Recovery request not found."}, 404

        if doc["status"] in (RECOVERY_STATUS_REJECTED, RECOVERY_STATUS_COMPLETED):
            return {"error": f"Cannot issue verification code for a {doc['status']} request."}, 409
        if doc["status"] == RECOVERY_STATUS_VERIFIED:
            return {"error": "Request is already verified and ready for password reset."}, 409

        dept = db.departments.find_one(_dept_query(doc["department_id"]))
        if not dept or not dept.get("active", True):
            return {"error": "Target department account does not exist or is deactivated."}, 404

        code = _generate_verification_code()
        code_hash = _hash_code(code)
        now = datetime.utcnow()
        expires_at = now + timedelta(minutes=Config.RECOVERY_CODE_EXPIRY_MINUTES)

        email_res = EmailService.send_idempotent_email(
            complaint_id=request_id,
            email_type="RECOVERY_VERIFICATION_CODE",
            event_id=f"{request_id}:code:{int(now.timestamp() * 1000)}",
            recipient=dept.get("department_email"),
            subject=f"[Civic AI] Department Verification Code ({request_id})",
            body_text=(
                f"Hello {dept.get('department_name')},\n\n"
                f"To complete identity verification for password recovery request {request_id}, "
                f"provide the following verification code to the Civic AI Super Admin:\n\n"
                f"Verification Code: {code}\n"
                f"Valid for: {Config.RECOVERY_CODE_EXPIRY_MINUTES} minutes\n\n"
                f"Department Username: {dept.get('username')}\n"
                f"If you did not request this, contact the Super Admin immediately.\n"
            ),
        )

        audit_event = {
            "event": "UNDER_REVIEW_CODE_ISSUED",
            "request_id": request_id,
            "department_id": doc["department_id"],
            "timestamp": now.isoformat(),
            "admin_id": str(admin_id),
            "admin_email": admin_email,
            "email_status": email_res.get("status"),
        }

        db.password_recovery_requests.update_one(
            {"request_id": request_id},
            {
                "$set": {
                    "status": RECOVERY_STATUS_UNDER_REVIEW,
                    "verification_code_hash": code_hash,
                    "verification_code_issued_at": now,
                    "verification_code_expires_at": expires_at,
                    "verification_code_sent_status": email_res.get("status"),
                    "verification_attempts": 0,
                    "reviewed_by": str(admin_id),
                    "updated_at": now,
                }
            },
        )
        _append_audit_event(request_id, audit_event)

        log_audit(
            action="DEPT_RECOVERY_UNDER_REVIEW",
            admin_id=str(admin_id),
            target_id=doc["department_id"],
            metadata={"request_id": request_id, "code_email_status": email_res.get("status")},
        )

        updated = RecoveryService.get_request_detail(request_id)
        return {
            "message": (
                f"Request moved to Under Review and verification code sent to registered email "
                f"({dept.get('department_email')}). Email delivery status: {email_res.get('status')}."
            ),
            "email_delivery_status": email_res.get("status"),
            "email_error": email_res.get("error"),
            "request": updated,
        }, 200

    @staticmethod
    def verify_request(
        request_id: str,
        admin_id: str,
        verified_email: str,
        verified_username: str,
        verification_code: str,
        verification_notes: str = "",
        admin_email: str = None,
    ) -> tuple:
        """
        Verify a department recovery request using multiple registered department factors:
        1. Active department DB record
        2. Exact registered department_email match
        3. Exact registered department username match
        4. Valid, unexpired SHA-256 verification code sent to registered email
        """
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable."}, 503
        doc = db.password_recovery_requests.find_one({"request_id": request_id})
        if not doc:
            return {"error": "Recovery request not found."}, 404

        if doc["status"] in (RECOVERY_STATUS_REJECTED, RECOVERY_STATUS_COMPLETED):
            return {"error": f"Request is already {doc['status']} and cannot be verified."}, 409
        if doc["status"] == RECOVERY_STATUS_VERIFIED:
            return {"error": "Request is already verified."}, 409
        if doc["status"] != RECOVERY_STATUS_UNDER_REVIEW or not doc.get("verification_code_hash"):
            return {
                "error": "Issue a verification code (Start Review) before verifying this request."
            }, 400

        dept = db.departments.find_one(_dept_query(doc["department_id"]))
        if not dept or not dept.get("active", True):
            return {"error": "Department account does not exist or is deactivated."}, 404

        now = datetime.utcnow()
        expires_at = doc.get("verification_code_expires_at")
        if isinstance(expires_at, datetime) and now > expires_at:
            return {"error": "Verification code has expired. Please issue a fresh verification code."}, 400

        if doc.get("verification_attempts", 0) >= 5:
            return {"error": "Maximum verification attempts reached. Issue a new verification code or reject."}, 429

        email_match = (verified_email or "").strip().lower() == (dept.get("department_email") or "").strip().lower()
        username_match = (verified_username or "").strip().lower() == (dept.get("username") or "").strip().lower()
        supplied_hash = _hash_code((verification_code or "").upper())
        code_match = hmac.compare_digest(supplied_hash, doc.get("verification_code_hash", ""))

        if not (email_match and username_match and code_match):
            db.password_recovery_requests.update_one(
                {"request_id": request_id},
                {"$inc": {"verification_attempts": 1}, "$set": {"updated_at": now}},
            )
            _append_audit_event(
                request_id,
                {
                    "event": "VERIFICATION_FAILED",
                    "request_id": request_id,
                    "department_id": doc["department_id"],
                    "timestamp": now.isoformat(),
                    "admin_id": str(admin_id),
                    "verification_result": "FAILED",
                    "email_matched": email_match,
                    "username_matched": username_match,
                    "code_matched": code_match,
                },
            )
            log_audit(
                action="DEPT_RECOVERY_VERIFICATION_FAILED",
                admin_id=str(admin_id),
                target_id=doc["department_id"],
                metadata={"request_id": request_id},
            )
            return {
                "error": "Verification failed: department email, username, or verification code did not match."
            }, 400

        audit_event = {
            "event": "VERIFICATION_SUCCEEDED",
            "request_id": request_id,
            "department_id": doc["department_id"],
            "timestamp": now.isoformat(),
            "admin_id": str(admin_id),
            "admin_email": admin_email,
            "verification_result": "VERIFIED",
            "notes": (verification_notes or "").strip()[:500],
        }

        db.password_recovery_requests.update_one(
            {"request_id": request_id},
            {
                "$set": {
                    "status": RECOVERY_STATUS_VERIFIED,
                    "verification_result": "VERIFIED",
                    "verified_by": str(admin_id),
                    "verified_at": now,
                    "verification_notes": (verification_notes or "").strip()[:500],
                    "updated_at": now,
                },
                "$unset": {"verification_code_hash": ""},
            },
        )
        _append_audit_event(request_id, audit_event)

        log_audit(
            action="DEPT_RECOVERY_VERIFIED",
            admin_id=str(admin_id),
            target_id=doc["department_id"],
            metadata={"request_id": request_id},
        )

        NotificationService.create_notification(
            user_id=doc["department_id"],
            role="DEPARTMENT",
            title="Password Recovery Verified",
            message=(
                f"Your recovery request ({request_id}) has been verified by Super Admin. "
                f"A temporary password reset will follow shortly."
            ),
            notification_type="SUCCESS",
            link="/department/dashboard",
            extra_fields={"request_id": request_id},
        )

        return {
            "message": "Department identity verified successfully. You may now reset the department password.",
            "request": RecoveryService.get_request_detail(request_id),
        }, 200

    @staticmethod
    def reject_request(request_id: str, admin_id: str, reason: str, admin_email: str = None) -> tuple:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable."}, 503
        doc = db.password_recovery_requests.find_one({"request_id": request_id})
        if not doc:
            return {"error": "Recovery request not found."}, 404
        if doc["status"] == RECOVERY_STATUS_COMPLETED:
            return {"error": "Cannot reject an already completed password reset request."}, 409
        if doc["status"] == RECOVERY_STATUS_REJECTED:
            return {"error": "Request is already rejected."}, 409

        clean_reason = (reason or "").strip()
        if len(clean_reason) < 5:
            return {"error": "Rejection reason must be at least 5 characters."}, 400

        now = datetime.utcnow()
        audit_event = {
            "event": "REQUEST_REJECTED",
            "request_id": request_id,
            "department_id": doc["department_id"],
            "timestamp": now.isoformat(),
            "admin_id": str(admin_id),
            "admin_email": admin_email,
            "verification_result": "REJECTED",
            "rejection_reason": clean_reason,
        }

        res = db.password_recovery_requests.update_one(
            {"request_id": request_id, "status": {"$in": ACTIVE_RECOVERY_STATUSES}},
            {
                "$set": {
                    "status": RECOVERY_STATUS_REJECTED,
                    "verification_result": "REJECTED",
                    "rejected_by": str(admin_id),
                    "rejected_at": now,
                    "rejection_reason": clean_reason,
                    "updated_at": now,
                },
                "$unset": {"verification_code_hash": ""},
            },
        )
        if res.modified_count == 0:
            return {"error": "Request state changed concurrently. Refresh and retry."}, 409

        _append_audit_event(request_id, audit_event)

        log_audit(
            action="DEPT_RECOVERY_REJECTED",
            admin_id=str(admin_id),
            target_id=doc["department_id"],
            metadata={"request_id": request_id, "rejection_reason": clean_reason},
        )

        dept = db.departments.find_one(_dept_query(doc["department_id"]))
        NotificationService.create_notification(
            user_id=doc["department_id"],
            role="DEPARTMENT",
            title="Password Recovery Request Rejected",
            message=f"Your password recovery request ({request_id}) was rejected. Reason: {clean_reason}",
            notification_type="ERROR",
            link="/login",
            extra_fields={"request_id": request_id},
        )
        if dept and dept.get("department_email"):
            EmailService.send_idempotent_email(
                complaint_id=request_id,
                email_type="RECOVERY_REJECTED",
                event_id=f"{request_id}:rejected",
                recipient=dept.get("department_email"),
                subject=f"[Civic AI] Password Recovery Request Rejected ({request_id})",
                body_text=(
                    f"Hello {dept.get('department_name')},\n\n"
                    f"Your password recovery request ({request_id}) was rejected by the Super Admin.\n"
                    f"Reason: {clean_reason}\n"
                ),
            )

        return {
            "message": "Recovery request rejected.",
            "request": RecoveryService.get_request_detail(request_id),
        }, 200

    @staticmethod
    def reset_verified_department_password(request_id: str, admin_id: str, admin_email: str = None) -> tuple:
        """
        Reset password ONLY if request is Verified (atomic CAS guard prevents duplicate resets).
        Generates temporary password, hashes with bcrypt, invalidates all active tokens via
        token_version increment, stores temp expiry & must_change_password=True, and emails
        strictly to the verified DB department_email without ever exposing plaintext in DB/API/logs.
        """
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable."}, 503
        doc = db.password_recovery_requests.find_one({"request_id": request_id})
        if not doc:
            return {"error": "Recovery request not found."}, 404
        if doc["status"] != RECOVERY_STATUS_VERIFIED:
            return {
                "error": (
                    f"Password reset requires status '{RECOVERY_STATUS_VERIFIED}'. "
                    f"Current status is '{doc['status']}'."
                )
            }, 403

        dept = db.departments.find_one(_dept_query(doc["department_id"]))
        if not dept or not dept.get("active", True):
            return {"error": "Target department account does not exist or is deactivated."}, 404

        now = datetime.utcnow()
        expires_at = now + timedelta(minutes=Config.TEMP_PASSWORD_EXPIRY_MINUTES)
        temp_password = _generate_temp_password()
        temp_hash = hash_password(temp_password)

        # Atomic compare-and-swap prevents concurrent double resets
        cas_res = db.password_recovery_requests.update_one(
            {"request_id": request_id, "status": RECOVERY_STATUS_VERIFIED},
            {
                "$set": {
                    "status": RECOVERY_STATUS_COMPLETED,
                    "reset_performed_by": str(admin_id),
                    "password_reset_at": now,
                    "temp_password_expires_at": expires_at,
                    "email_delivery_status": "PENDING",
                    "updated_at": now,
                }
            },
        )
        if cas_res.modified_count == 0:
            return {"error": "Request was already reset or modified concurrently."}, 409

        # Apply new password hash + force password change + invalidate all existing JWT sessions
        new_token_version = int(dept.get("token_version", 0)) + 1
        db.departments.update_one(
            {"_id": dept["_id"]},
            {
                "$set": {
                    "password_hash": temp_hash,
                    "must_change_password": True,
                    "temp_password_issued_at": now,
                    "temp_password_expires_at": expires_at,
                    "temp_password_request_id": request_id,
                    "token_version": new_token_version,
                    "last_password_change": now,
                    "password_updated_by": f"SUPER_ADMIN_RECOVERY:{admin_email or admin_id}",
                    "updated_at": now,
                },
                "$unset": {"latest_password_plain": ""},
            },
        )

        # Strictly send temporary password to the verified DB registered email
        verified_recipient = dept.get("department_email")
        email_res = EmailService.send_idempotent_email(
            complaint_id=request_id,
            email_type="RECOVERY_TEMP_PASSWORD",
            event_id=f"{request_id}:reset",
            recipient=verified_recipient,
            subject=f"[Civic AI] Temporary Password Issued ({request_id})",
            body_text=(
                f"Hello {dept.get('department_name')},\n\n"
                f"Your password recovery request ({request_id}) has been verified and processed.\n\n"
                f"Registered Email / Username: {verified_recipient} / {dept.get('username')}\n"
                f"Temporary Password: {temp_password}\n"
                f"Valid Until: {expires_at.strftime('%Y-%m-%d %H:%M UTC')} "
                f"({Config.TEMP_PASSWORD_EXPIRY_MINUTES} minutes)\n\n"
                f"IMPORTANT: All previous sessions have been invalidated. You will be required to set a new "
                f"permanent password immediately upon signing in.\n"
            ),
        )
        # Clear local plaintext variable immediately after email attempt
        del temp_password

        delivery_status = email_res.get("status")
        delivery_error = email_res.get("error")
        db.password_recovery_requests.update_one(
            {"request_id": request_id},
            {
                "$set": {
                    "email_delivery_status": delivery_status,
                    "email_delivery_error": delivery_error,
                    "updated_at": datetime.utcnow(),
                }
            },
        )

        audit_event = {
            "event": "PASSWORD_RESET_COMPLETED",
            "request_id": request_id,
            "department_id": doc["department_id"],
            "timestamp": now.isoformat(),
            "reset_performed_by": str(admin_id),
            "admin_email": admin_email,
            "email_delivery_status": delivery_status,
            "sessions_invalidated": True,
        }
        _append_audit_event(request_id, audit_event)

        log_audit(
            action="DEPT_PASSWORD_RESET_VIA_RECOVERY",
            admin_id=str(admin_id),
            target_id=doc["department_id"],
            metadata={
                "request_id": request_id,
                "email_delivery_status": delivery_status,
                "token_version": new_token_version,
            },
        )

        NotificationService.create_notification(
            user_id=doc["department_id"],
            role="DEPARTMENT",
            title="Department Password Reset Completed",
            message=(
                f"Password reset completed for request {request_id}. "
                f"Temporary credentials delivery status: {delivery_status}."
            ),
            notification_type="INFO" if delivery_status == "SENT" else "WARNING",
            link="/login",
            extra_fields={"request_id": request_id, "email_delivery_status": delivery_status},
        )

        msg = (
            f"Department password reset completed and temporary credentials dispatched to {verified_recipient}."
            if delivery_status == "SENT"
            else f"Password reset completed, but email delivery status is {delivery_status}. Use Retry Email if SMTP failed."
        )
        return {
            "message": msg,
            "email_delivery_status": delivery_status,
            "email_error": delivery_error,
            "request": RecoveryService.get_request_detail(request_id),
        }, 200

    @staticmethod
    def retry_recovery_email(request_id: str, admin_id: str, admin_email: str = None) -> tuple:
        """
        Safe retry if initial temporary password delivery FAILED.
        Because plaintext passwords are never stored, safely generates a replacement temporary
        password ONLY when email_delivery_status != 'SENT' and retries <= 3, preserving audit trail.
        """
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable."}, 503
        doc = db.password_recovery_requests.find_one({"request_id": request_id})
        if not doc:
            return {"error": "Recovery request not found."}, 404
        if doc["status"] != RECOVERY_STATUS_COMPLETED:
            return {"error": "Email retry is only allowed after password reset has been completed."}, 400
        if doc.get("email_delivery_status") == "SENT":
            return {"error": "Temporary password email was already delivered successfully."}, 409
        if doc.get("password_changed_at"):
            return {"error": "Department has already completed its password change."}, 409
        if doc.get("email_retry_count", 0) >= 3:
            return {"error": "Maximum email delivery retries reached."}, 429

        dept = db.departments.find_one(_dept_query(doc["department_id"]))
        if not dept or not dept.get("active", True):
            return {"error": "Department account unavailable."}, 404

        retry_num = int(doc.get("email_retry_count", 0)) + 1
        now = datetime.utcnow()
        expires_at = now + timedelta(minutes=Config.TEMP_PASSWORD_EXPIRY_MINUTES)
        temp_password = _generate_temp_password()
        temp_hash = hash_password(temp_password)

        db.departments.update_one(
            {"_id": dept["_id"]},
            {
                "$set": {
                    "password_hash": temp_hash,
                    "must_change_password": True,
                    "temp_password_issued_at": now,
                    "temp_password_expires_at": expires_at,
                    "updated_at": now,
                },
                "$inc": {"token_version": 1},
            },
        )

        email_res = EmailService.send_idempotent_email(
            complaint_id=request_id,
            email_type="RECOVERY_TEMP_PASSWORD",
            event_id=f"{request_id}:retry:{retry_num}",
            recipient=dept.get("department_email"),
            subject=f"[Civic AI] Temporary Password Delivery Retry ({request_id})",
            body_text=(
                f"Hello {dept.get('department_name')},\n\n"
                f"This is a retry delivery for your verified password recovery request ({request_id}).\n\n"
                f"Temporary Password: {temp_password}\n"
                f"Valid Until: {expires_at.strftime('%Y-%m-%d %H:%M UTC')}\n\n"
                f"You must set a new permanent password immediately after logging in.\n"
            ),
        )
        del temp_password

        delivery_status = email_res.get("status")
        db.password_recovery_requests.update_one(
            {"request_id": request_id},
            {
                "$set": {
                    "email_delivery_status": delivery_status,
                    "email_delivery_error": email_res.get("error"),
                    "email_retry_count": retry_num,
                    "temp_password_expires_at": expires_at,
                    "updated_at": now,
                }
            },
        )

        _append_audit_event(
            request_id,
            {
                "event": "TEMP_PASSWORD_EMAIL_RETRIED",
                "request_id": request_id,
                "department_id": doc["department_id"],
                "timestamp": now.isoformat(),
                "admin_id": str(admin_id),
                "admin_email": admin_email,
                "retry_number": retry_num,
                "email_delivery_status": delivery_status,
            },
        )
        log_audit(
            action="DEPT_RECOVERY_EMAIL_RETRIED",
            admin_id=str(admin_id),
            target_id=doc["department_id"],
            metadata={"request_id": request_id, "retry_number": retry_num, "status": delivery_status},
        )

        return {
            "message": f"Retry #{retry_num} completed with status: {delivery_status}.",
            "email_delivery_status": delivery_status,
            "email_error": email_res.get("error"),
            "request": RecoveryService.get_request_detail(request_id),
        }, 200

    @staticmethod
    def record_password_change_completion(dept_id: str, request_id: str = None):
        """Record password-change completion timestamp on recovery request & audit trail."""
        db = Database.get_db()
        if db is None:
            return
        now = datetime.utcnow()
        query = {"request_id": request_id} if request_id else {
            "department_id": str(dept_id),
            "status": RECOVERY_STATUS_COMPLETED,
            "password_changed_at": None,
        }
        doc = db.password_recovery_requests.find_one(query)
        if not doc:
            return
        db.password_recovery_requests.update_one(
            {"request_id": doc["request_id"]},
            {"$set": {"password_changed_at": now, "updated_at": now}},
        )
        _append_audit_event(
            doc["request_id"],
            {
                "event": "DEPARTMENT_PASSWORD_CHANGE_COMPLETED",
                "request_id": doc["request_id"],
                "department_id": str(dept_id),
                "timestamp": now.isoformat(),
                "password_changed_at": now.isoformat(),
            },
        )
        log_audit(
            action="DEPT_RECOVERY_PASSWORD_CHANGE_COMPLETED",
            target_id=str(dept_id),
            metadata={"request_id": doc["request_id"]},
        )
