import datetime
import uuid
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from backend.app.extensions import Database, hash_password, serialize_doc, verify_password
from backend.app.services.account_service import AccountService, normalize_account_status
from backend.app.services.notification_service import NotificationService
from backend.app.utils.audit import log_audit


ACTIVE_TASK_STATUSES = {
    "ASSIGNED",
    "AWAITING_ACKNOWLEDGEMENT",
    "ACKNOWLEDGED",
    "IN_PROGRESS",
    "ON_HOLD",
}


def serialize_safe_officer(doc: dict) -> dict:
    if not doc:
        return None
    safe = serialize_doc(doc)
    safe.pop("password_hash", None)
    safe.pop("latest_password_plain", None)
    status = normalize_account_status(doc)
    safe["account_status"] = status
    safe["active"] = status == "ACTIVE"
    safe["officer_id"] = safe.get("employee_id") or safe.get("id")
    return safe


class DepartmentOfficerService:
    """
    Manages Department Officer accounts (db.department_officers) and department-level
    account lifecycle transitions (deactivation, reactivation, soft deletion), active-task
    reassignment / departmental unassigned queue placement, session revocation, and audit logs.
    """

    @staticmethod
    def _oid(val: str):
        return ObjectId(val) if ObjectId.is_valid(str(val)) else val

    @staticmethod
    def _audit_actor(actor_id: str, actor_role: str) -> str:
        if actor_role in {"SUPER_ADMIN", "ADMIN"}:
            return str(actor_id)
        return f"{actor_role}:{actor_id}" if actor_id else "SYSTEM"

    @staticmethod
    def record_audit(
        action: str,
        officer_id: str,
        department_id: str,
        actor_id: str,
        actor_role: str,
        previous_status: str = None,
        new_status: str = None,
        reason: str = "",
        affected_complaint_ids: list = None,
        affected_task_ids: list = None,
        ip_address: str = None,
        details: dict = None,
    ):
        clean_reason = (reason or "").strip()
        meta = {
            "officer_id": str(officer_id) if officer_id else None,
            "department_id": str(department_id) if department_id else None,
            "actor_id": str(actor_id) if actor_id else None,
            "actor_role": actor_role,
            "reason": clean_reason or None,
            "previous_account_status": previous_status,
            "new_account_status": new_status,
            "affected_complaint_ids": list(affected_complaint_ids or []),
            "affected_task_ids": list(affected_task_ids or []),
            "ip": ip_address,
        }
        if details:
            meta.update(details)

        log_audit(
            action=action,
            admin_id=DepartmentOfficerService._audit_actor(actor_id, actor_role),
            target_id=str(officer_id) if officer_id else None,
            old_value={"account_status": previous_status} if previous_status else None,
            new_value={
                "account_status": new_status,
                **({"reason": clean_reason} if clean_reason else {}),
            } if new_status else None,
            metadata=meta,
        )

    @staticmethod
    def create_officer(
        officer_name: str,
        email: str,
        username: str,
        password: str,
        department_id: str,
        officer_role: str = "Department Officer",
        employee_id: str = "",
        phone: str = "",
        admin_id: str = None,
    ) -> tuple[dict, int]:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        clean_name = (officer_name or "").strip()
        clean_email = (email or "").strip().lower()
        clean_username = (username or "").strip().lower()
        clean_emp_id = (employee_id or "").strip() or f"OFF-{uuid.uuid4().hex[:6].upper()}"
        clean_role = (officer_role or "Department Officer").strip()
        clean_phone = (phone or "").strip()

        if not clean_name or not clean_email or not clean_username or not password or not department_id:
            return {"error": "Officer name, email, username, password, and department_id are required."}, 400
        if len(password) < 6:
            return {"error": "Password must be at least 6 characters long."}, 400

        dept = db.departments.find_one({"_id": DepartmentOfficerService._oid(department_id)})
        if not dept or normalize_account_status(dept) != "ACTIVE":
            return {"error": "Assigned department not found or inactive."}, 404

        if db.department_officers.find_one({
            "$or": [
                {"email": clean_email},
                {"username": clean_username},
                {"employee_id": clean_emp_id},
            ]
        }) or db.departments.find_one({
            "$or": [{"department_email": clean_email}, {"username": clean_username}]
        }):
            return {"error": "An officer or department account with this email, username, or employee ID already exists."}, 409

        now = datetime.datetime.now(datetime.timezone.utc)
        doc = {
            "officer_name": clean_name,
            "employee_id": clean_emp_id,
            "email": clean_email,
            "username": clean_username,
            "phone": clean_phone,
            "department_id": str(dept["_id"]),
            "department_name": dept.get("department_name"),
            "officer_role": clean_role,
            "password_hash": hash_password(password),
            "role": "DEPARTMENT",
            "actor_type": "DEPARTMENT_OFFICER",
            "account_status": "ACTIVE",
            "active": True,
            "token_version": 0,
            "must_change_password": False,
            "created_by": str(admin_id) if admin_id else "SUPER_ADMIN",
            "created_at": now,
            "updated_at": now,
            "last_login": None,
        }
        try:
            res = db.department_officers.insert_one(doc)
        except DuplicateKeyError:
            return {"error": "Officer email, username, or employee ID already exists."}, 409

        doc["_id"] = res.inserted_id
        DepartmentOfficerService.record_audit(
            action="DEPARTMENT_OFFICER_CREATED",
            officer_id=str(res.inserted_id),
            department_id=str(dept["_id"]),
            actor_id=admin_id,
            actor_role="SUPER_ADMIN",
            new_status="ACTIVE",
            details={"officer_name": clean_name, "employee_id": clean_emp_id, "email": clean_email},
        )
        safe = serialize_safe_officer(doc)
        safe["temporary_password"] = password
        return safe, 201

    @staticmethod
    def list_officers(department_id: str = None) -> list:
        db = Database.get_db()
        if db is None:
            return []

        query = {}
        if department_id:
            query["department_id"] = str(department_id)
        officers = list(db.department_officers.find(query).sort("created_at", -1))

        # Map live department names & task counts
        dept_map = {str(d["_id"]): d for d in db.departments.find({})}
        active_tasks = list(db.department_tasks.find({"status": {"$in": list(ACTIVE_TASK_STATUSES)}}))
        task_counts = {}
        for t in active_tasks:
            ro = str(t.get("responsible_officer") or "")
            if ro:
                task_counts[ro] = task_counts.get(ro, 0) + 1

        results = []
        for off in officers:
            safe = serialize_safe_officer(off)
            d = dept_map.get(str(off.get("department_id")))
            if d:
                safe["department_name"] = d.get("department_name")
            safe["active_task_count"] = task_counts.get(safe["id"], 0)
            results.append(safe)
        return results

    @staticmethod
    def get_active_assignments(officer_id: str, department_id: str = None) -> dict:
        """
        Identifies all active department tasks and complaints currently assigned to an officer,
        plus available active peer officers in the same department for reassignment.
        """
        db = Database.get_db()
        if db is None:
            return {"active_tasks": [], "available_officers": []}

        off_id_str = str(officer_id)
        task_query = {
            "responsible_officer": off_id_str,
            "status": {"$in": list(ACTIVE_TASK_STATUSES)},
        }
        if department_id:
            task_query["department_id"] = str(department_id)

        tasks = list(db.department_tasks.find(task_query))
        active_tasks = []
        for t in tasks:
            cmp_doc = db.complaints.find_one({"complaint_id": t.get("complaint_id"), "is_training_data": False})
            active_tasks.append({
                "task_id": t.get("task_id"),
                "complaint_id": t.get("complaint_id"),
                "complaint_title": (cmp_doc or {}).get("translated_title_en") or (cmp_doc or {}).get("title") or t.get("complaint_id"),
                "status": t.get("status"),
                "routing_strategy": t.get("routing_strategy"),
                "department_id": t.get("department_id"),
                "department_name": t.get("department_name"),
                "severity": (cmp_doc or {}).get("severity"),
                "urgency": (cmp_doc or {}).get("urgency"),
            })

        peer_officers = []
        if department_id:
            peers = list(db.department_officers.find({
                "department_id": str(department_id),
                "active": True,
            }))
            for p in peers:
                if str(p["_id"]) != off_id_str and normalize_account_status(p) == "ACTIVE":
                    peer_officers.append(serialize_safe_officer(p))

        return {
            "active_tasks": active_tasks,
            "available_officers": peer_officers,
        }

    @staticmethod
    def _handle_active_tasks_on_disable(
        db,
        officer_id: str,
        officer_name: str,
        department_id: str,
        department_name: str,
        actor_id: str,
        actor_role: str,
        reassign_to_officer_id: str = None,
        reason: str = "",
        action_context: str = "DEACTIVATION",
    ) -> tuple[list, list, str, dict]:
        """
        Reassigns active tasks to an authorized active officer in the same department,
        or places them in the departmental unassigned queue without altering complaint or
        department responsibility.
        Returns (complaint_ids, task_ids, mode, error_tuple_or_None).
        """
        off_id_str = str(officer_id)
        dept_id_str = str(department_id)
        active_tasks = list(db.department_tasks.find({
            "department_id": dept_id_str,
            "responsible_officer": off_id_str,
            "status": {"$in": list(ACTIVE_TASK_STATUSES)},
        }))

        if not active_tasks:
            return [], [], "NONE", None

        now = datetime.datetime.now(datetime.timezone.utc)
        affected_cids = []
        affected_tids = []

        target_officer = None
        if reassign_to_officer_id:
            if str(reassign_to_officer_id) == off_id_str:
                return [], [], "ERROR", ({"error": "Cannot reassign tasks to the officer being disabled."}, 400)
            target_officer = db.department_officers.find_one({
                "_id": DepartmentOfficerService._oid(reassign_to_officer_id)
            })
            if not target_officer or str(target_officer.get("department_id")) != dept_id_str:
                return [], [], "ERROR", ({"error": "Replacement officer must belong to the same department."}, 400)
            if normalize_account_status(target_officer) != "ACTIVE":
                return [], [], "ERROR", ({"error": "Replacement officer must have an ACTIVE account."}, 400)

        for t in active_tasks:
            tid = t.get("task_id")
            cid = t.get("complaint_id")
            affected_cids.append(cid)
            affected_tids.append(tid)

            if target_officer:
                target_id_str = str(target_officer["_id"])
                target_name = target_officer.get("officer_name") or target_officer.get("username")
                db.department_tasks.update_one(
                    {"task_id": tid},
                    {
                        "$set": {
                            "responsible_officer": target_id_str,
                            "responsible_officer_name": target_name,
                            "assignment_queue_status": "ASSIGNED_TO_OFFICER",
                            "reassigned_from_officer": off_id_str,
                            "reassigned_at": now,
                            "updated_at": now,
                        },
                        "$inc": {"version": 1},
                        "$push": {
                            "task_history": {
                                "event": "OFFICER_REASSIGNED",
                                "from_officer_id": off_id_str,
                                "to_officer_id": target_id_str,
                                "to_officer_name": target_name,
                                "context": action_context,
                                "reason": reason or f"Officer {action_context.lower()}",
                                "actor": str(actor_id),
                                "timestamp": now,
                            }
                        },
                    },
                )
            else:
                db.department_tasks.update_one(
                    {"task_id": tid},
                    {
                        "$set": {
                            "responsible_officer": None,
                            "responsible_officer_name": None,
                            "previous_responsible_officer": off_id_str,
                            "assignment_queue_status": "UNASSIGNED_DEPARTMENT_QUEUE",
                            "queued_at": now,
                            "updated_at": now,
                        },
                        "$inc": {"version": 1},
                        "$push": {
                            "task_history": {
                                "event": "MOVED_TO_DEPT_UNASSIGNED_QUEUE",
                                "from_officer_id": off_id_str,
                                "context": action_context,
                                "reason": reason or f"Officer {action_context.lower()}",
                                "actor": str(actor_id),
                                "timestamp": now,
                            }
                        },
                    },
                )

            # Preserve assignment audit trail on the complaint without altering department ownership or status
            db.complaints.update_one(
                {"complaint_id": cid},
                {
                    "$push": {
                        "timeline": {
                            "event": "OFFICER_TASK_REASSIGNED" if target_officer else "OFFICER_TASK_QUEUED",
                            "timestamp": now,
                            "actor": str(actor_id),
                            "notes": (
                                f"Task {tid} ({department_name}) reassigned from {officer_name} to {target_officer.get('officer_name')}."
                                if target_officer
                                else f"Task {tid} ({department_name}) moved from {officer_name} to departmental unassigned queue."
                            ),
                        }
                    }
                },
            )

        mode = "REASSIGNED" if target_officer else "UNASSIGNED_QUEUE"
        if target_officer:
            target_id_str = str(target_officer["_id"])
            NotificationService.create_notification(
                user_id=target_id_str,
                role="DEPARTMENT",
                title=f"Tasks Reassigned to You ({department_name})",
                message=(
                    f"{len(affected_tids)} active complaint task(s) ({', '.join(affected_cids)}) "
                    f"were reassigned to you from {officer_name}."
                ),
                notification_type="INFO",
                link="/department/work-orders",
                complaint_id=affected_cids[0] if len(affected_cids) == 1 else None,
                extra_fields={
                    "event_type": "OFFICER_TASK_REASSIGNED",
                    "category": "ASSIGNMENT",
                    "department_id": dept_id_str,
                    "metadata": {"task_ids": affected_tids, "complaint_ids": affected_cids},
                },
            )
            DepartmentOfficerService.record_audit(
                action="OFFICER_TASKS_REASSIGNED",
                officer_id=off_id_str,
                department_id=dept_id_str,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=reason,
                affected_complaint_ids=affected_cids,
                affected_task_ids=affected_tids,
                details={"reassigned_to_officer_id": target_id_str},
            )
        else:
            DepartmentOfficerService.record_audit(
                action="OFFICER_TASKS_QUEUED",
                officer_id=off_id_str,
                department_id=dept_id_str,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=reason,
                affected_complaint_ids=affected_cids,
                affected_task_ids=affected_tids,
                details={"queue": "UNASSIGNED_DEPARTMENT_QUEUE"},
            )

        return affected_cids, affected_tids, mode, None

    @staticmethod
    def reassign_officer_tasks(
        from_officer_id: str,
        to_officer_id: str,
        actor_id: str,
        actor_role: str,
        task_ids: list = None,
        reason: str = "",
    ) -> tuple[dict, int]:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        if actor_role != "SUPER_ADMIN":
            DepartmentOfficerService.record_audit(
                action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                officer_id=from_officer_id,
                department_id=None,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=reason,
                details={"attempted_action": "REASSIGN_TASKS"},
            )
            return {"error": "Forbidden: only Super Admin can reassign officer tasks."}, 403

        source_off = db.department_officers.find_one({"_id": DepartmentOfficerService._oid(from_officer_id)})
        if not source_off:
            return {"error": "Source department officer not found."}, 404

        target_off = db.department_officers.find_one({"_id": DepartmentOfficerService._oid(to_officer_id)})
        if not target_off:
            return {"error": "Target department officer not found."}, 404

        dept_id = str(source_off.get("department_id"))
        if str(target_off.get("department_id")) != dept_id:
            return {"error": "Target officer must belong to the same department."}, 400
        if normalize_account_status(target_off) != "ACTIVE":
            return {"error": "Target officer must be ACTIVE."}, 400

        query = {
            "department_id": dept_id,
            "status": {"$in": list(ACTIVE_TASK_STATUSES)},
            "$or": [
                {"responsible_officer": str(source_off["_id"])},
                {"previous_responsible_officer": str(source_off["_id"]), "responsible_officer": None},
            ],
        }
        if isinstance(task_ids, list) and task_ids:
            query["task_id"] = {"$in": task_ids}

        tasks = list(db.department_tasks.find(query))
        if not tasks:
            return {"error": "No matching active tasks found to reassign."}, 404

        now = datetime.datetime.now(datetime.timezone.utc)
        target_id_str = str(target_off["_id"])
        target_name = target_off.get("officer_name") or target_off.get("username")
        moved_cids = []
        moved_tids = []

        for t in tasks:
            tid = t.get("task_id")
            cid = t.get("complaint_id")
            moved_cids.append(cid)
            moved_tids.append(tid)
            db.department_tasks.update_one(
                {"task_id": tid},
                {
                    "$set": {
                        "responsible_officer": target_id_str,
                        "responsible_officer_name": target_name,
                        "assignment_queue_status": "ASSIGNED_TO_OFFICER",
                        "reassigned_from_officer": str(source_off["_id"]),
                        "reassigned_at": now,
                        "updated_at": now,
                    },
                    "$inc": {"version": 1},
                    "$push": {
                        "task_history": {
                            "event": "OFFICER_REASSIGNED",
                            "from_officer_id": str(source_off["_id"]),
                            "to_officer_id": target_id_str,
                            "to_officer_name": target_name,
                            "reason": (reason or "").strip() or "Super Admin officer task reassignment",
                            "actor": str(actor_id),
                            "timestamp": now,
                        }
                    },
                },
            )

        NotificationService.create_notification(
            user_id=target_id_str,
            role="DEPARTMENT",
            title="Tasks Reassigned to Your Queue",
            message=f"{len(moved_tids)} task(s) ({', '.join(moved_cids)}) reassigned to you by Super Admin.",
            notification_type="INFO",
            link="/department/work-orders",
            extra_fields={
                "event_type": "OFFICER_TASK_REASSIGNED",
                "category": "ASSIGNMENT",
                "department_id": dept_id,
            },
        )
        DepartmentOfficerService.record_audit(
            action="OFFICER_TASKS_REASSIGNED",
            officer_id=str(source_off["_id"]),
            department_id=dept_id,
            actor_id=actor_id,
            actor_role=actor_role,
            reason=reason,
            affected_complaint_ids=moved_cids,
            affected_task_ids=moved_tids,
            details={"reassigned_to_officer_id": target_id_str},
        )

        return {
            "message": f"Reassigned {len(moved_tids)} active task(s) to {target_name}.",
            "reassigned_task_ids": moved_tids,
            "reassigned_complaint_ids": moved_cids,
        }, 200

    @staticmethod
    def deactivate_officer(
        target_officer_id: str,
        actor_id: str,
        actor_role: str,
        reason: str = "",
        password: str = None,
        require_password: bool = False,
        reassign_to_officer_id: str = None,
        current_jti: str = None,
        ip_address: str = None,
    ) -> tuple[dict, int]:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        clean_reason = (reason or "").strip()
        if len(clean_reason) > 500:
            return {"error": "Reason cannot exceed 500 characters."}, 400

        obj_id = DepartmentOfficerService._oid(target_officer_id)
        officer = db.department_officers.find_one({"_id": obj_id})
        if not officer:
            DepartmentOfficerService.record_audit(
                action="OFFICER_ACCOUNT_ACTION_FAILED",
                officer_id=target_officer_id,
                department_id=None,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DEACTIVATE", "error": "Officer not found"},
            )
            return {"error": "Department officer account not found."}, 404

        dept_id = str(officer.get("department_id") or "")
        dept_name = officer.get("department_name") or "Department"
        prev_status = normalize_account_status(officer)

        if actor_role == "DEPARTMENT":
            if str(officer["_id"]) != str(actor_id):
                DepartmentOfficerService.record_audit(
                    action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                    officer_id=target_officer_id,
                    department_id=dept_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DEACTIVATE", "error": "IDOR blocked"},
                )
                return {"error": "Forbidden: you can only deactivate your own officer account."}, 403
        elif actor_role != "SUPER_ADMIN":
            DepartmentOfficerService.record_audit(
                action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                officer_id=target_officer_id,
                department_id=dept_id,
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DEACTIVATE", "error": "Super Admin required"},
            )
            return {"error": "Forbidden: only Super Admin can manage another officer's account."}, 403

        if require_password:
            if not password or not verify_password(password, officer.get("password_hash", "")):
                DepartmentOfficerService.record_audit(
                    action="OFFICER_ACCOUNT_ACTION_FAILED",
                    officer_id=str(officer["_id"]),
                    department_id=dept_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DEACTIVATE", "error": "Password verification failed"},
                )
                return {"error": "Password verification failed. Please enter your current password."}, 401

        if prev_status == "DELETED":
            return {"error": "Deleted officer account cannot be deactivated."}, 409
        if prev_status == "INACTIVE":
            return {"error": "Officer account is already deactivated."}, 409

        affected_cids, affected_tids, task_mode, err = DepartmentOfficerService._handle_active_tasks_on_disable(
            db=db,
            officer_id=str(officer["_id"]),
            officer_name=officer.get("officer_name") or officer.get("username"),
            department_id=dept_id,
            department_name=dept_name,
            actor_id=actor_id,
            actor_role=actor_role,
            reassign_to_officer_id=reassign_to_officer_id,
            reason=clean_reason,
            action_context="DEACTIVATION",
        )
        if err:
            return err

        now = datetime.datetime.now(datetime.timezone.utc)
        current_tv = officer.get("token_version")
        next_tv = int(current_tv or 0) + 1
        res = db.department_officers.update_one(
            {"_id": officer["_id"], "token_version": current_tv},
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
            user_id=str(officer["_id"]),
            current_jti=current_jti,
            reason="OFFICER_DEACTIVATED",
        )

        # Notify Super Admin about deactivation and any active assignments placed in queue/reassigned
        notif_msg = f"Officer {officer.get('officer_name')} ({officer.get('employee_id')}, {dept_name}) account was deactivated."
        if affected_tids:
            if task_mode == "REASSIGNED":
                notif_msg += f" {len(affected_tids)} active task(s) ({', '.join(affected_cids)}) were reassigned."
            else:
                notif_msg += f" {len(affected_tids)} active task(s) ({', '.join(affected_cids)}) were moved to the departmental unassigned queue and require reassignment."
        NotificationService.create_notification(
            user_id=None,
            role="SUPER_ADMIN",
            title=f"Department Officer Deactivated: {officer.get('officer_name')}",
            message=notif_msg,
            notification_type="WARNING",
            link="/admin/departments",
            complaint_id=affected_cids[0] if len(affected_cids) == 1 else None,
            extra_fields={
                "event_type": "OFFICER_DEACTIVATED",
                "category": "ADMINISTRATIVE",
                "department_id": dept_id,
                "metadata": {
                    "officer_id": str(officer["_id"]),
                    "affected_complaint_ids": affected_cids,
                    "affected_task_ids": affected_tids,
                    "task_handling_mode": task_mode,
                },
            },
        )

        audit_action = (
            "OFFICER_ACCOUNT_SELF_DEACTIVATED"
            if actor_role == "DEPARTMENT"
            else "OFFICER_ACCOUNT_DEACTIVATED"
        )
        DepartmentOfficerService.record_audit(
            action=audit_action,
            officer_id=str(officer["_id"]),
            department_id=dept_id,
            actor_id=actor_id,
            actor_role=actor_role,
            previous_status=prev_status,
            new_status="INACTIVE",
            reason=clean_reason,
            affected_complaint_ids=affected_cids,
            affected_task_ids=affected_tids,
            ip_address=ip_address,
            details={"task_handling_mode": task_mode},
        )

        updated = db.department_officers.find_one({"_id": officer["_id"]})
        return {
            "message": "Department officer account deactivated. Sessions revoked and departmental complaint continuity preserved.",
            "officer": serialize_safe_officer(updated),
            "affected_task_ids": affected_tids,
            "affected_complaint_ids": affected_cids,
            "task_handling_mode": task_mode,
        }, 200

    @staticmethod
    def reactivate_officer(
        target_officer_id: str,
        actor_id: str,
        actor_role: str,
        reason: str = "",
        ip_address: str = None,
    ) -> tuple[dict, int]:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        clean_reason = (reason or "").strip()
        if actor_role != "SUPER_ADMIN":
            DepartmentOfficerService.record_audit(
                action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                officer_id=target_officer_id,
                department_id=None,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "REACTIVATE", "error": "Only Super Admin can reactivate officers"},
            )
            return {"error": "Forbidden: only Super Admin can reactivate department officer accounts."}, 403

        officer = db.department_officers.find_one({"_id": DepartmentOfficerService._oid(target_officer_id)})
        if not officer:
            return {"error": "Department officer account not found."}, 404

        dept_id = str(officer.get("department_id") or "")
        prev_status = normalize_account_status(officer)
        if prev_status == "DELETED":
            DepartmentOfficerService.record_audit(
                action="OFFICER_ACCOUNT_ACTION_FAILED",
                officer_id=str(officer["_id"]),
                department_id=dept_id,
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "REACTIVATE", "error": "Deleted officer cannot be reactivated"},
            )
            return {"error": "Soft-deleted officer accounts cannot be reactivated."}, 409
        if prev_status == "ACTIVE":
            return {"error": "Officer account is already active."}, 409

        now = datetime.datetime.now(datetime.timezone.utc)
        current_tv = officer.get("token_version")
        next_tv = int(current_tv or 0) + 1
        res = db.department_officers.update_one(
            {"_id": officer["_id"], "token_version": current_tv},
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
            user_id=str(officer["_id"]),
            reason="OFFICER_REACTIVATED_NO_OLD_SESSION_RESTORE",
        )

        DepartmentOfficerService.record_audit(
            action="OFFICER_ACCOUNT_REACTIVATED",
            officer_id=str(officer["_id"]),
            department_id=dept_id,
            actor_id=actor_id,
            actor_role=actor_role,
            previous_status=prev_status,
            new_status="ACTIVE",
            reason=clean_reason,
            ip_address=ip_address,
        )

        updated = db.department_officers.find_one({"_id": officer["_id"]})
        return {
            "message": "Department officer account reactivated. Previous tasks are not auto-reassigned and old tokens remain invalid.",
            "officer": serialize_safe_officer(updated),
        }, 200

    @staticmethod
    def delete_officer(
        target_officer_id: str,
        actor_id: str,
        actor_role: str,
        reason: str = "",
        password: str = None,
        require_password: bool = False,
        reassign_to_officer_id: str = None,
        move_to_unassigned_queue: bool = False,
        current_jti: str = None,
        ip_address: str = None,
    ) -> tuple[dict, int]:
        db = Database.get_db()
        if db is None:
            return {"error": "Database unavailable"}, 503

        clean_reason = (reason or "").strip()
        if len(clean_reason) > 500:
            return {"error": "Reason cannot exceed 500 characters."}, 400
        if not clean_reason:
            return {"error": "A deletion reason is required."}, 400

        officer = db.department_officers.find_one({"_id": DepartmentOfficerService._oid(target_officer_id)})
        if not officer:
            DepartmentOfficerService.record_audit(
                action="OFFICER_ACCOUNT_ACTION_FAILED",
                officer_id=target_officer_id,
                department_id=None,
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DELETE", "error": "Officer not found"},
            )
            return {"error": "Department officer account not found."}, 404

        dept_id = str(officer.get("department_id") or "")
        dept_name = officer.get("department_name") or "Department"
        prev_status = normalize_account_status(officer)

        if actor_role == "DEPARTMENT":
            if str(officer["_id"]) != str(actor_id):
                DepartmentOfficerService.record_audit(
                    action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                    officer_id=target_officer_id,
                    department_id=dept_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DELETE", "error": "IDOR blocked"},
                )
                return {"error": "Forbidden: you can only delete your own officer account."}, 403
        elif actor_role != "SUPER_ADMIN":
            DepartmentOfficerService.record_audit(
                action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
                officer_id=target_officer_id,
                department_id=dept_id,
                actor_id=actor_id,
                actor_role=actor_role,
                previous_status=prev_status,
                reason=clean_reason,
                ip_address=ip_address,
                details={"attempted_action": "DELETE", "error": "Super Admin required"},
            )
            return {"error": "Forbidden: only Super Admin can delete another officer's account."}, 403

        if require_password:
            if not password or not verify_password(password, officer.get("password_hash", "")):
                DepartmentOfficerService.record_audit(
                    action="OFFICER_ACCOUNT_ACTION_FAILED",
                    officer_id=str(officer["_id"]),
                    department_id=dept_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    previous_status=prev_status,
                    reason=clean_reason,
                    ip_address=ip_address,
                    details={"attempted_action": "DELETE", "error": "Password verification failed"},
                )
                return {"error": "Password verification failed. Please enter your current password."}, 401

        if prev_status == "DELETED":
            return {"error": "Department officer account is already deleted."}, 409

        # Check active assignments before completing deletion
        assignments = DepartmentOfficerService.get_active_assignments(str(officer["_id"]), dept_id)
        if assignments["active_tasks"] and not reassign_to_officer_id and not move_to_unassigned_queue:
            return {
                "error": "Active tasks assigned to this officer must be reassigned or placed in the departmental unassigned queue before completing deletion.",
                "active_tasks": assignments["active_tasks"],
                "available_officers": assignments["available_officers"],
            }, 409

        affected_cids, affected_tids, task_mode, err = DepartmentOfficerService._handle_active_tasks_on_disable(
            db=db,
            officer_id=str(officer["_id"]),
            officer_name=officer.get("officer_name") or officer.get("username"),
            department_id=dept_id,
            department_name=dept_name,
            actor_id=actor_id,
            actor_role=actor_role,
            reassign_to_officer_id=reassign_to_officer_id,
            reason=clean_reason,
            action_context="DELETION",
        )
        if err:
            return err

        now = datetime.datetime.now(datetime.timezone.utc)
        current_tv = officer.get("token_version")
        next_tv = int(current_tv or 0) + 1
        res = db.department_officers.update_one(
            {"_id": officer["_id"], "token_version": current_tv},
            {
                "$set": {
                    "account_status": "DELETED",
                    "active": False,
                    "deleted_at": now,
                    "deleted_by": str(actor_id),
                    "deleted_by_role": actor_role,
                    "deletion_reason": clean_reason,
                    "token_version": next_tv,
                    "tokens_revoked_before": now,
                    "updated_at": now,
                }
            },
        )
        if res.matched_count == 0:
            return {"error": "Conflicting account modification detected. Please retry."}, 409

        AccountService.revoke_all_user_sessions(
            user_id=str(officer["_id"]),
            current_jti=current_jti,
            reason="OFFICER_DELETED",
        )

        notif_msg = f"Officer {officer.get('officer_name')} ({officer.get('employee_id')}, {dept_name}) account was soft-deleted."
        if affected_tids:
            if task_mode == "REASSIGNED":
                notif_msg += f" {len(affected_tids)} active task(s) ({', '.join(affected_cids)}) were reassigned."
            else:
                notif_msg += f" {len(affected_tids)} active task(s) ({', '.join(affected_cids)}) were moved to the departmental unassigned queue."
        NotificationService.create_notification(
            user_id=None,
            role="SUPER_ADMIN",
            title=f"Department Officer Deleted: {officer.get('officer_name')}",
            message=notif_msg,
            notification_type="WARNING",
            link="/admin/departments",
            complaint_id=affected_cids[0] if len(affected_cids) == 1 else None,
            extra_fields={
                "event_type": "OFFICER_DELETED",
                "category": "ADMINISTRATIVE",
                "department_id": dept_id,
                "metadata": {
                    "officer_id": str(officer["_id"]),
                    "affected_complaint_ids": affected_cids,
                    "affected_task_ids": affected_tids,
                    "task_handling_mode": task_mode,
                    "reason": clean_reason,
                },
            },
        )

        audit_action = (
            "OFFICER_ACCOUNT_SELF_DELETED"
            if actor_role == "DEPARTMENT"
            else "OFFICER_ACCOUNT_DELETED"
        )
        DepartmentOfficerService.record_audit(
            action=audit_action,
            officer_id=str(officer["_id"]),
            department_id=dept_id,
            actor_id=actor_id,
            actor_role=actor_role,
            previous_status=prev_status,
            new_status="DELETED",
            reason=clean_reason,
            affected_complaint_ids=affected_cids,
            affected_task_ids=affected_tids,
            ip_address=ip_address,
            details={"task_handling_mode": task_mode},
        )

        updated = db.department_officers.find_one({"_id": officer["_id"]})
        return {
            "message": "Department officer account soft-deleted. Active sessions revoked and historical records preserved.",
            "officer": serialize_safe_officer(updated),
            "affected_task_ids": affected_tids,
            "affected_complaint_ids": affected_cids,
            "task_handling_mode": task_mode,
        }, 200
