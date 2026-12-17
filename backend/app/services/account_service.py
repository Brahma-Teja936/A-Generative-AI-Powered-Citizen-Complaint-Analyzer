import datetime
import uuid
from bson import ObjectId
from backend.app.extensions import Database, serialize_doc, verify_password
from backend.app.utils.audit import log_audit


VALID_ACCOUNT_STATUSES = {"ACTIVE", "INACTIVE", "DELETED"}


def normalize_account_status(user: dict) -> str:
    """Derive canonical account_status (ACTIVE | INACTIVE | DELETED) from user record."""
    if not user:
        return "UNKNOWN"
    raw = str(user.get("account_status") or "").strip().upper()
    if raw in VALID_ACCOUNT_STATUSES:
        return raw
    return "ACTIVE" if user.get("active", True) else "INACTIVE"


def serialize_safe_user(user: dict) -> dict:
    """Return a sanitized user payload with canonical account_status and no secrets."""
    if not user:
        return None
    safe = serialize_doc(user)
    safe.pop("password_hash", None)
    safe.pop("latest_password_plain", None)
    status = normalize_account_status(user)
    safe["account_status"] = status
    safe["active"] = status == "ACTIVE"
    return safe


def is_user_account_active(user: dict) -> bool:
    """Return True only when user record is strictly ACTIVE."""
    if not user:
        return False
    return normalize_account_status(user) == "ACTIVE" and bool(user.get("active", True))


class AccountService:
    """
    Centralized service for citizen account deactivation, reactivation, soft deletion,
    session/token revocation, and immutable audit logging.

    Complaint records, department tasks, handovers, and audit logs are strictly preserved
    across all account lifecycle transitions.
    """

    @staticmethod
    def _resolve_object_id(user_id: str):
        return ObjectId(user_id) if ObjectId.is_valid(str(user_id)) else user_id

    @staticmethod
    def _audit_actor_id(actor_id: str, actor_role: str) -> str:
        if actor_role in {"SUPER_ADMIN", "ADMIN"}:
            return str(actor_id)
        return f"{actor_role}:{actor_id}" if actor_id else "SYSTEM"

    @staticmethod
    def record_audit_attempt(
        action: str,
        citizen_id: str,
        actor_id: str,
        actor_role: str,
        previous_status: str = None,
        new_status: str = None,
        reason: str = "",
        ip_address: str = None,
        details: dict = None,
    ):
        clean_reason = (reason or "").strip()
        meta = {
            "citizen_id": str(citizen_id) if citizen_id else None,
            "actor_id": str(actor_id) if actor_id else None,
            "actor_role": actor_role,
            "reason": clean_reason or None,
            "previous_account_status": previous_status,
            "new_account_status": new_status,
            "ip": ip_address,
        }
        if details:
            meta.update(details)

        log_audit(
            action=action,
            admin_id=AccountService._audit_actor_id(actor_id, actor_role),
            target_id=str(citizen_id) if citizen_id else None,
            old_value={"account_status": previous_status} if previous_status else None,
            new_value={
                "account_status": new_status,
                **({"reason": clean_reason} if clean_reason else {}),
            } if new_status else None,
            metadata=meta,
        )

    @staticmethod
    def record_session(user_id: str, jti: str, token_version: int, ip_address: str = None, user_agent: str = None):
        db = Database.get_db()
        if db is None or not user_id or not jti:
            return
        now = datetime.datetime.now(datetime.timezone.utc)
        try:
            db.user_sessions.insert_one({
                "session_id": str(uuid.uuid4()),
                "user_id": str(user_id),
                "jti": str(jti),
                "token_version": int(token_version or 0),
                "revoked": False,
                "revoked_at": None,
                "created_at": now,
                "ip": ip_address,
                "user_agent": user_agent,
            })
        except Exception as e:
            print(f"[CivicAI Session Record Warning] {e}")

    @staticmethod
    def revoke_all_user_sessions(user_id: str, current_jti: str = None, reason: str = "ACCOUNT_STATUS_CHANGE"):
        db = Database.get_db()
        if db is None or not user_id:
            return
        now = datetime.datetime.now(datetime.timezone.utc)
        uid_str = str(user_id)

        try:
            db.user_sessions.update_many(
                {"user_id": uid_str, "revoked": False},
                {"$set": {"revoked": True, "revoked_at": now, "revoked_reason": reason}},
            )
        except Exception as e:
            print(f"[CivicAI Session Revoke Warning] {e}")

        try:
            db.refresh_tokens.update_many(
                {"user_id": uid_str, "revoked": False},
                {"$set": {"revoked": True, "revoked_at": now, "revoked_reason": reason}},
            )
        except Exception:
            pass

        if current_jti:
            try:
                existing = db.revoked_tokens.find_one({"jti": str(current_jti)})
                if not existing:
                    db.revoked_tokens.insert_one({
                        "jti": str(current_jti),
                        "user_id": uid_str,
                        "reason": reason,
                        "revoked_at": now,
                    })
            except Exception:
                pass

    @staticmethod
    def deactivate_citizen(
        target_user_id: str,
        actor_id: str,
        actor_role: str,
        reason: str = "",
        password: str = None,
        require_password: bool = False,
        current_jti: str = None,
        ip_address: str = None,
    ) -> tuple[dict, int]:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        clean_reason = (reason or "").strip()
        if len(clean_reason) > 500:
            return {"error": "Reason cannot exceed 500 characters."}, 400

        obj_id = AccountService._resolve_object_id(target_user_id)
        citizen = db.users.find_one({"_id": obj_id, "role": "CLIENT"})
        if not citizen:
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=target_user_id,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DEACTIVATE", "error": "Citizen account not found"},
            )
            return {"error": "Citizen account not found."}, 404

        prev_status = normalize_account_status(citizen)

        # Authorization & IDOR protection
        if actor_role == "CLIENT":
            if str(citizen["_id"]) != str(actor_id):
                AccountService.record_audit_attempt(
                    action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                    citizen_id=target_user_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DEACTIVATE", "error": "IDOR blocked"},
                )
                return {"error": "Forbidden: you can only deactivate your own account."}, 403
        elif actor_role != "SUPER_ADMIN":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                citizen_id=target_user_id,
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DEACTIVATE", "error": "Super Admin required"},
            )
            return {"error": "Forbidden: only Super Admin can manage another citizen's account."}, 403

        if require_password:
            if not password or not verify_password(password, citizen.get("password_hash", "")):
                AccountService.record_audit_attempt(
                    action="CITIZEN_ACCOUNT_ACTION_FAILED",
                    citizen_id=str(citizen["_id"]),
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DEACTIVATE", "error": "Invalid password verification"},
                )
                return {"error": "Password verification failed. Please enter your current password."}, 401

        if prev_status == "DELETED":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=str(citizen["_id"]),
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DEACTIVATE", "error": "Account already deleted"},
            )
            return {"error": "Deleted citizen account cannot be deactivated."}, 409

        if prev_status == "INACTIVE":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=str(citizen["_id"]),
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DEACTIVATE", "error": "Account already inactive"},
            )
            return {"error": "Citizen account is already deactivated."}, 409

        now = datetime.datetime.now(datetime.timezone.utc)
        current_tv = citizen.get("token_version")
        next_tv = int(current_tv or 0) + 1

        cas_filter = {"_id": citizen["_id"], "role": "CLIENT", "token_version": current_tv}
        res = db.users.update_one(
            cas_filter,
            {
                "$set": {
                    "account_status": "INACTIVE",
                    "active": False,
                    "deactivated_at": now,
                    "deactivated_by": str(actor_id),
                    "deactivated_by_role": actor_role,
                    "deactivation_reason": clean_reason or None,
                    "token_version": next_tv,
                    "tokens_revoked_before": now,
                    "updated_at": now,
                }
            },
        )
        if res.matched_count == 0:
            return {"error": "Conflicting account modification detected. Please retry."}, 409

        AccountService.revoke_all_user_sessions(
            user_id=str(citizen["_id"]),
            current_jti=current_jti,
            reason="ACCOUNT_DEACTIVATED",
        )

        audit_action = (
            "CITIZEN_ACCOUNT_SELF_DEACTIVATED"
            if actor_role == "CLIENT"
            else "CITIZEN_ACCOUNT_DEACTIVATED"
        )
        AccountService.record_audit_attempt(
            action=audit_action,
            citizen_id=str(citizen["_id"]),
            actor_id=actor_id,
            actor_role=actor_role,
            previous_status=prev_status,
            new_status="INACTIVE",
            reason=clean_reason,
            ip_address=ip_address,
        )

        updated = db.users.find_one({"_id": citizen["_id"]})
        return {
            "message": "Citizen account deactivated successfully. All active sessions have been revoked.",
            "user": serialize_safe_user(updated),
        }, 200

    @staticmethod
    def reactivate_citizen(
        target_user_id: str,
        actor_id: str,
        actor_role: str,
        reason: str = "",
        ip_address: str = None,
    ) -> tuple[dict, int]:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        clean_reason = (reason or "").strip()
        if len(clean_reason) > 500:
            return {"error": "Reason cannot exceed 500 characters."}, 400

        if actor_role != "SUPER_ADMIN":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                citizen_id=target_user_id,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "REACTIVATE", "error": "Only Super Admin can reactivate accounts"},
            )
            return {"error": "Forbidden: only Super Admin can reactivate citizen accounts."}, 403

        obj_id = AccountService._resolve_object_id(target_user_id)
        citizen = db.users.find_one({"_id": obj_id, "role": "CLIENT"})
        if not citizen:
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=target_user_id,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "REACTIVATE", "error": "Citizen account not found"},
            )
            return {"error": "Citizen account not found."}, 404

        prev_status = normalize_account_status(citizen)
        if prev_status == "DELETED":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=str(citizen["_id"]),
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "REACTIVATE", "error": "Deleted accounts cannot be reactivated"},
            )
            return {"error": "Soft-deleted citizen accounts cannot be reactivated."}, 409

        if prev_status == "ACTIVE":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=str(citizen["_id"]),
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "REACTIVATE", "error": "Account already active"},
            )
            return {"error": "Citizen account is already active."}, 409

        now = datetime.datetime.now(datetime.timezone.utc)
        current_tv = citizen.get("token_version")
        # Increment token_version so any pre-deactivation tokens remain permanently invalid
        next_tv = int(current_tv or 0) + 1

        cas_filter = {"_id": citizen["_id"], "role": "CLIENT", "token_version": current_tv}
        res = db.users.update_one(
            cas_filter,
            {
                "$set": {
                    "account_status": "ACTIVE",
                    "active": True,
                    "reactivated_at": now,
                    "reactivated_by": str(actor_id),
                    "reactivation_reason": clean_reason or None,
                    "token_version": next_tv,
                    "tokens_revoked_before": now,
                    "updated_at": now,
                }
            },
        )
        if res.matched_count == 0:
            return {"error": "Conflicting account modification detected. Please retry."}, 409

        AccountService.revoke_all_user_sessions(
            user_id=str(citizen["_id"]),
            reason="ACCOUNT_REACTIVATED_NO_OLD_SESSION_RESTORE",
        )

        AccountService.record_audit_attempt(
            action="CITIZEN_ACCOUNT_REACTIVATED",
            citizen_id=str(citizen["_id"]),
            actor_id=actor_id,
            actor_role=actor_role,
            previous_status=prev_status,
            new_status="ACTIVE",
            reason=clean_reason,
            ip_address=ip_address,
        )

        updated = db.users.find_one({"_id": citizen["_id"]})
        return {
            "message": "Citizen account reactivated successfully. Citizen must sign in to start a new session.",
            "user": serialize_safe_user(updated),
        }, 200

    @staticmethod
    def delete_citizen(
        target_user_id: str,
        actor_id: str,
        actor_role: str,
        reason: str = "",
        password: str = None,
        require_password: bool = False,
        current_jti: str = None,
        ip_address: str = None,
    ) -> tuple[dict, int]:
        """
        Performs SOFT DELETION of a citizen account.
        Never physically deletes db.users record and never modifies/deletes complaints or tasks.
        """
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        clean_reason = (reason or "").strip()
        if len(clean_reason) > 500:
            return {"error": "Reason cannot exceed 500 characters."}, 400

        obj_id = AccountService._resolve_object_id(target_user_id)
        citizen = db.users.find_one({"_id": obj_id, "role": "CLIENT"})
        if not citizen:
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=target_user_id,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DELETE", "error": "Citizen account not found"},
            )
            return {"error": "Citizen account not found."}, 404

        prev_status = normalize_account_status(citizen)

        if actor_role == "CLIENT":
            if str(citizen["_id"]) != str(actor_id):
                AccountService.record_audit_attempt(
                    action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                    citizen_id=target_user_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DELETE", "error": "IDOR blocked"},
                )
                return {"error": "Forbidden: you can only delete your own account."}, 403
        elif actor_role != "SUPER_ADMIN":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                citizen_id=target_user_id,
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DELETE", "error": "Super Admin required"},
            )
            return {"error": "Forbidden: only Super Admin can delete another citizen's account."}, 403

        if require_password:
            if not password or not verify_password(password, citizen.get("password_hash", "")):
                AccountService.record_audit_attempt(
                    action="CITIZEN_ACCOUNT_ACTION_FAILED",
                    citizen_id=str(citizen["_id"]),
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DELETE", "error": "Invalid password verification"},
                )
                return {"error": "Password verification failed. Please enter your current password."}, 401

        if prev_status == "DELETED":
            AccountService.record_audit_attempt(
                action="CITIZEN_ACCOUNT_ACTION_FAILED",
                citizen_id=str(citizen["_id"]),
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DELETE", "error": "Account already deleted"},
            )
            return {"error": "Citizen account is already deleted."}, 409

        now = datetime.datetime.now(datetime.timezone.utc)
        current_tv = citizen.get("token_version")
        next_tv = int(current_tv or 0) + 1

        cas_filter = {"_id": citizen["_id"], "role": "CLIENT", "token_version": current_tv}
        res = db.users.update_one(
            cas_filter,
            {
                "$set": {
                    "account_status": "DELETED",
                    "active": False,
                    "deleted_at": now,
                    "deleted_by": str(actor_id),
                    "deleted_by_role": actor_role,
                    "deletion_reason": clean_reason or None,
                    "token_version": next_tv,
                    "tokens_revoked_before": now,
                    "updated_at": now,
                }
            },
        )
        if res.matched_count == 0:
            return {"error": "Conflicting account modification detected. Please retry."}, 409

        AccountService.revoke_all_user_sessions(
            user_id=str(citizen["_id"]),
            current_jti=current_jti,
            reason="ACCOUNT_DELETED",
        )

        audit_action = (
            "CITIZEN_ACCOUNT_SELF_DELETED"
            if actor_role == "CLIENT"
            else "CITIZEN_ACCOUNT_DELETED"
        )
        AccountService.record_audit_attempt(
            action=audit_action,
            citizen_id=str(citizen["_id"]),
            actor_id=actor_id,
            actor_role=actor_role,
            previous_status=prev_status,
            new_status="DELETED",
            reason=clean_reason,
            ip_address=ip_address,
        )

        updated = db.users.find_one({"_id": citizen["_id"]})
        return {
            "message": "Citizen account soft-deleted. All sessions have been revoked and complaint records remain preserved.",
            "user": serialize_safe_user(updated),
        }, 200
