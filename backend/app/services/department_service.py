import datetime
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from backend.app.extensions import Database, hash_password, serialize_doc
from backend.app.utils.audit import log_audit

def _sanitize_dept(doc: dict) -> dict:
    safe = serialize_doc(doc)
    if isinstance(safe, dict):
        safe.pop("password_hash", None)
        safe.pop("latest_password_plain", None)
    return safe

class DepartmentService:
    @staticmethod
    def get_all_departments(only_active=False, is_super_admin=False):
        db = Database.get_db()
        if db is None:
            return []

        query = {"active": True} if only_active else {}
        departments = list(db.departments.find(query).sort("department_name", 1))

        for dept in departments:
            dept_id_str = str(dept["_id"])
            dept_ownership = {
                "$or": [
                    {"assigned_department_id": dept_id_str},
                    {"shared_department_ids": dept_id_str},
                ]
            }
            active_count = db.complaints.count_documents({
                **dept_ownership,
                "status": {"$in": ["ASSIGNED", "ACCEPTED", "IN_PROGRESS", "ON_HOLD", "AWAITING_SUPER_ADMIN_REVIEW"]},
                "is_training_data": False,
                "record_type": "LIVE"
            })
            resolved_count = db.complaints.count_documents({
                **dept_ownership,
                "status": "RESOLVED",
                "is_training_data": False,
                "record_type": "LIVE"
            })
            dept["active_workload"] = active_count
            dept["resolved_count"] = resolved_count

        return [_sanitize_dept(d) for d in departments]

    @staticmethod
    def get_department_by_id(dept_id: str):
        db = Database.get_db()
        if db is None:
            return None
        obj_id = ObjectId(dept_id) if ObjectId.is_valid(dept_id) else dept_id
        dept = db.departments.find_one({"_id": obj_id})
        return _sanitize_dept(dept)

    @staticmethod
    def get_department_email(dept_id: str) -> str:
        """
        Dynamically retrieves the latest email directly from MongoDB.
        Never uses hardcoded or cached emails.
        """
        db = Database.get_db()
        if db is None:
            return None
        obj_id = ObjectId(dept_id) if ObjectId.is_valid(dept_id) else dept_id
        dept = db.departments.find_one({"_id": obj_id}, {"department_email": 1})
        if dept:
            return dept.get("department_email")
        return None

    @staticmethod
    def create_department(name: str, email: str, username: str, password: str, description: str = "", admin_id: str = None):
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        clean_name = (name or "").strip()
        clean_email = (email or "").strip().lower()
        clean_username = (username or "").strip().lower()
        if not clean_name or not clean_email or not clean_username or not password:
            raise ValueError("Department name, email, username, and password are required.")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters long.")

        # Check uniqueness after normalization
        if db.departments.find_one({"$or": [
            {"department_name": clean_name},
            {"department_email": clean_email},
            {"username": clean_username}
        ]}):
            raise ValueError("Department with this name, email, or username already exists.")

        now = datetime.datetime.now(datetime.timezone.utc)
        new_dept = {
            "department_name": clean_name,
            "department_email": clean_email,
            "username": clean_username,
            "password_hash": hash_password(password),
            "last_password_change": now,
            "password_updated_by": f"ADMIN:{admin_id}" if admin_id else "SYSTEM",
            "role": "DEPARTMENT",
            "description": (description or "").strip(),
            "active": True,
            "account_status": "ACTIVE",
            "token_version": 0,
            "last_login": None,
            "created_at": now,
            "updated_at": now
        }

        try:
            res = db.departments.insert_one(new_dept)
        except DuplicateKeyError:
            raise ValueError("Department with this name, email, or username already exists.")

        new_dept["_id"] = res.inserted_id

        log_audit(
            action="DEPARTMENT_CREATED",
            admin_id=admin_id,
            target_id=str(res.inserted_id),
            new_value={"name": clean_name, "email": clean_email, "username": clean_username}
        )

        safe = _sanitize_dept(new_dept)
        safe["temporary_password"] = password
        return safe

    @staticmethod
    def update_department(dept_id: str, updates: dict, admin_id: str = None):
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        obj_id = ObjectId(dept_id) if ObjectId.is_valid(dept_id) else dept_id
        old_dept = db.departments.find_one({"_id": obj_id})
        if not old_dept:
            raise ValueError("Department not found")

        allowed_fields = ["department_name", "department_email", "username", "description", "active"]
        clean_updates = {k: v for k, v in updates.items() if k in allowed_fields}
        if "department_name" in clean_updates and isinstance(clean_updates["department_name"], str):
            clean_updates["department_name"] = clean_updates["department_name"].strip()
        if "department_email" in clean_updates and isinstance(clean_updates["department_email"], str):
            clean_updates["department_email"] = clean_updates["department_email"].strip().lower()
        if "username" in clean_updates and isinstance(clean_updates["username"], str):
            clean_updates["username"] = clean_updates["username"].strip().lower()
        if "description" in clean_updates and isinstance(clean_updates["description"], str):
            clean_updates["description"] = clean_updates["description"].strip()
        now = datetime.datetime.now(datetime.timezone.utc)
        clean_updates["updated_at"] = now
        inc_fields = {}

        from backend.app.services.account_service import AccountService, normalize_account_status
        prev_status = normalize_account_status(old_dept)
        if "active" in clean_updates:
            want_active = bool(clean_updates["active"])
            if want_active:
                if prev_status == "DELETED":
                    raise ValueError("Deleted department accounts cannot be reactivated.")
                clean_updates["account_status"] = "ACTIVE"
                clean_updates["reactivated_at"] = now
                clean_updates["reactivated_by"] = str(admin_id) if admin_id else "SUPER_ADMIN"
                inc_fields["token_version"] = 1
            else:
                clean_updates["account_status"] = "INACTIVE"
                clean_updates["deactivated_at"] = now
                clean_updates["deactivated_by"] = str(admin_id) if admin_id else "SUPER_ADMIN"
                clean_updates["tokens_revoked_before"] = now
                inc_fields["token_version"] = 1

        update_op = {"$set": clean_updates}
        if inc_fields:
            update_op["$inc"] = inc_fields

        try:
            db.departments.update_one({"_id": obj_id}, update_op)
        except DuplicateKeyError:
            raise ValueError("Department with this name, email, or username already exists.")

        if "active" in clean_updates:
            AccountService.revoke_all_user_sessions(
                user_id=str(dept_id),
                reason="DEPARTMENT_ACTIVATED_NO_OLD_RESTORE" if clean_updates["active"] else "DEPARTMENT_DEACTIVATED",
            )

        log_audit(
            action="DEPARTMENT_UPDATED",
            admin_id=admin_id,
            target_id=dept_id,
            old_value={"name": old_dept.get("department_name"), "email": old_dept.get("department_email")},
            new_value=clean_updates
        )

        updated = db.departments.find_one({"_id": obj_id})
        return _sanitize_dept(updated)

    @staticmethod
    def reset_password(dept_id: str, new_password: str, admin_id: str = None):
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        obj_id = ObjectId(dept_id) if ObjectId.is_valid(dept_id) else dept_id
        now = datetime.datetime.now(datetime.timezone.utc)
        res = db.departments.update_one(
            {"_id": obj_id},
            {
                "$set": {
                    "password_hash": hash_password(new_password),
                    "last_password_change": now,
                    "password_updated_by": f"ADMIN:{admin_id}" if admin_id else "SUPER_ADMIN",
                    "updated_at": now
                },
                "$unset": {"latest_password_plain": ""}
            }
        )
        if res.matched_count == 0:
            raise ValueError("Department not found")

        log_audit(
            action="DEPARTMENT_PASSWORD_RESET",
            admin_id=admin_id,
            target_id=dept_id
        )
        return True
