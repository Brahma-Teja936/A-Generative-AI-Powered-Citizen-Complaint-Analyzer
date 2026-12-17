import datetime
import uuid
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from backend.config import Config
from backend.app.extensions import Database, serialize_doc
from backend.app.utils.audit import log_audit
from backend.app.services.notification_service import NotificationService
from backend.app.services.department_service import DepartmentService
from backend.app.services.email_service import EmailService

VALID_TASK_STATUSES = {
    "ASSIGNED",
    "AWAITING_ACKNOWLEDGEMENT",
    "ACKNOWLEDGED",
    "IN_PROGRESS",
    "ON_HOLD",
    "COMPLETED",
    "REJECTED",
    "UNABLE_TO_COMPLETE",
}

ACTIVE_TASK_STATUSES = {
    "ASSIGNED",
    "AWAITING_ACKNOWLEDGEMENT",
    "ACKNOWLEDGED",
    "IN_PROGRESS",
    "ON_HOLD",
}


def _parse_dt(val):
    if isinstance(val, datetime.datetime):
        return val if val.tzinfo else val.replace(tzinfo=datetime.timezone.utc)
    if isinstance(val, str) and val.strip():
        try:
            dt = datetime.datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            return None
    return None


def _compute_deadline(is_critical: bool, now=None) -> datetime.datetime:
    base = now or datetime.datetime.now(datetime.timezone.utc)
    mins = (
        int(getattr(Config, "CRITICAL_TASK_ACK_DEADLINE_MINUTES", 15))
        if is_critical
        else int(getattr(Config, "TASK_ACK_DEADLINE_MINUTES", 120))
    )
    return base + datetime.timedelta(minutes=max(1, mins))


class DepartmentTaskService:
    """
    Manages independent departmental task records linked to a single complaint_id.
    Enforces strict department ownership, concurrency versioning, acknowledgement deadlines,
    partial shared-assignment recovery, and role-safe visibility.
    """

    @staticmethod
    def ensure_task_for_assignment(
        complaint_id: str,
        department_id: str,
        department_name: str,
        task_role: str = "PRIMARY",
        routing_strategy: str = "PRIMARY_ONLY",
        assigned_by: str = "SYSTEM",
        is_critical: bool = False,
        initial_status: str = "AWAITING_ACKNOWLEDGEMENT",
    ) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        existing = db.department_tasks.find_one({
            "complaint_id": complaint_id,
            "department_id": str(department_id),
        })
        now = datetime.datetime.now(datetime.timezone.utc)
        if existing:
            # Update metadata cleanly without creating a duplicate task
            if existing.get("status") in {"REJECTED", "UNABLE_TO_COMPLETE", "TRANSFERRED"} and initial_status in {"ASSIGNED", "AWAITING_ACKNOWLEDGEMENT"}:
                db.department_tasks.update_one(
                    {"task_id": existing["task_id"]},
                    {
                        "$set": {
                            "status": initial_status,
                            "task_role": task_role,
                            "routing_strategy": routing_strategy,
                            "assigned_by": str(assigned_by),
                            "assigned_at": now,
                            "deadline_at": _compute_deadline(is_critical, now),
                            "overdue_escalated": False,
                            "rejection_reason": None,
                            "updated_at": now,
                        },
                        "$inc": {"version": 1},
                        "$push": {
                            "task_history": {
                                "event": "TASK_REASSIGNED",
                                "status": initial_status,
                                "actor": str(assigned_by),
                                "timestamp": now,
                            }
                        },
                    },
                )
                existing = db.department_tasks.find_one({"task_id": existing["task_id"]})
            return serialize_doc(existing)

        task_id = f"TSK-{uuid.uuid4().hex[:8].upper()}"
        deadline_at = _compute_deadline(is_critical, now)
        task_doc = {
            "task_id": task_id,
            "complaint_id": complaint_id,
            "department_id": str(department_id),
            "department_name": department_name,
            "task_role": task_role,
            "routing_strategy": routing_strategy,
            "responsible_officer": None,
            "assigned_by": str(assigned_by),
            "assigned_at": now,
            "acknowledged_at": None,
            "acknowledged_by": None,
            "deadline_at": deadline_at,
            "status": initial_status,
            "work_remarks": "",
            "evidence": [],
            "completion_report": None,
            "rejection_reason": None,
            "rejected_at": None,
            "overdue_escalated": False,
            "escalated_at": None,
            "completed_at": None,
            "version": 1,
            "created_at": now,
            "updated_at": now,
            "task_history": [
                {
                    "event": "TASK_CREATED",
                    "status": initial_status,
                    "task_role": task_role,
                    "routing_strategy": routing_strategy,
                    "actor": str(assigned_by),
                    "deadline_at": deadline_at,
                    "timestamp": now,
                }
            ],
        }
        try:
            db.department_tasks.insert_one(task_doc)
            return serialize_doc(task_doc)
        except DuplicateKeyError:
            dup_existing = db.department_tasks.find_one({
                "complaint_id": complaint_id,
                "department_id": str(department_id),
            })
            if dup_existing:
                return serialize_doc(dup_existing)
            raise

    @staticmethod
    def create_shared_tasks_with_recovery(
        complaint_doc: dict,
        primary_dept: dict,
        secondary_dept: dict,
        assigned_by: str = "AI_AUTO_ROUTER",
        is_critical: bool = False,
    ) -> dict:
        """
        Creates both independent departmental tasks under one complaint_id.
        Retries transient failure once; on unrecoverable partial failure, alerts Super Admin
        without silent partial success while keeping emergency continuity alive on primary task.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        cid = complaint_doc["complaint_id"]
        p_id = str(primary_dept["_id"])
        p_name = primary_dept.get("department_name")
        s_id = str(secondary_dept["_id"])
        s_name = secondary_dept.get("department_name")

        if p_id == s_id:
            raise ValueError("Shared assignment requires two distinct departments.")

        p_task = DepartmentTaskService.ensure_task_for_assignment(
            complaint_id=cid,
            department_id=p_id,
            department_name=p_name,
            task_role="SHARED_PRIMARY",
            routing_strategy="SHARED",
            assigned_by=assigned_by,
            is_critical=is_critical,
            initial_status="AWAITING_ACKNOWLEDGEMENT",
        )

        s_task = None
        last_err = None
        for attempt in range(2):
            try:
                s_task = DepartmentTaskService.ensure_task_for_assignment(
                    complaint_id=cid,
                    department_id=s_id,
                    department_name=s_name,
                    task_role="SHARED_SECONDARY",
                    routing_strategy="SHARED",
                    assigned_by=assigned_by,
                    is_critical=is_critical,
                    initial_status="AWAITING_ACKNOWLEDGEMENT",
                )
                break
            except Exception as exc:
                last_err = str(exc)

        now = datetime.datetime.now(datetime.timezone.utc)
        if not s_task:
            # Partial shared assignment failure -> NEVER report silent success; maintain primary emergency continuity & alert Super Admin
            recovery_status = "EMERGENCY_REVIEW" if is_critical else "UNDER_REVIEW"
            db.complaints.update_one(
                {"complaint_id": cid},
                {
                    "$set": {
                        "routing_partial_failure": True,
                        "partial_failure_error": last_err or "Secondary departmental task creation failed",
                        "emergency_response_continuity": True,
                        "status": recovery_status,
                        "assigned_department_id": p_id,
                        "shared_department_ids": [p_id],
                        "assigned_department_ids": [p_id],
                        "department": p_name,
                        "updated_at": now,
                    },
                    "$push": {
                        "timeline": {
                            "event": "PARTIAL_SHARED_ASSIGNMENT_FAILURE",
                            "timestamp": now,
                            "actor": str(assigned_by),
                            "notes": (
                                f"Primary task created for {p_name} to maintain response continuity, "
                                f"but secondary task for {s_name} failed after retry: {last_err}"
                            ),
                        }
                    },
                },
            )
            NotificationService.create_notification(
                role="ADMIN",
                title=f"URGENT: Partial Shared Assignment Failure ({cid})",
                message=(
                    f"Shared task creation for {s_name} failed on {cid} ({last_err}). "
                    f"{p_name} task remains active for emergency continuity. Super Admin recovery required."
                ),
                notification_type="CRITICAL",
                link=f"/admin/complaints/{cid}",
                complaint_id=cid,
                extra_fields={"dedupe_key": f"partial_shared_fail:{cid}:{s_id}"},
            )
            log_audit(
                action="SHARED_ASSIGNMENT_PARTIAL_FAILURE",
                admin_id=None if assigned_by == "AI_AUTO_ROUTER" else str(assigned_by),
                target_id=cid,
                metadata={"primary_department_id": p_id, "failed_secondary_department_id": s_id, "error": last_err},
            )
            return {
                "partial_failure": True,
                "error": last_err,
                "primary_task": p_task,
                "secondary_task": None,
            }

        return {
            "partial_failure": False,
            "primary_task": p_task,
            "secondary_task": s_task,
        }

    @staticmethod
    def get_tasks_for_complaint(complaint_id: str) -> list:
        db = Database.get_db()
        if db is None:
            return []
        tasks = list(db.department_tasks.find({"complaint_id": complaint_id}))
        tasks.sort(key=lambda t: t.get("created_at") or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc))
        return serialize_doc(tasks)

    @staticmethod
    def sanitize_tasks_for_viewer(complaint_id: str, viewer_role: str, viewer_dept_id: str = None) -> list:
        tasks = DepartmentTaskService.get_tasks_for_complaint(complaint_id)
        if viewer_role in {"ADMIN", "SUPER_ADMIN"}:
            return tasks

        if viewer_role == "CLIENT":
            # Expose only citizen-safe high-level departmental milestones
            safe_client = []
            for t in tasks:
                safe_client.append({
                    "task_id": t.get("task_id"),
                    "department_name": t.get("department_name"),
                    "task_role": t.get("task_role"),
                    "status": t.get("status"),
                    "acknowledged_at": t.get("acknowledged_at"),
                    "completed_at": t.get("completed_at"),
                    "updated_at": t.get("updated_at"),
                })
            return safe_client

        # DEPARTMENT viewer: full detail for own task; high-level progress only for shared sibling tasks
        did = str(viewer_dept_id or "")
        viewer_has_task = any(str(t.get("department_id")) == did for t in tasks)
        if not viewer_has_task:
            return []

        result = []
        for t in tasks:
            if str(t.get("department_id")) == did:
                t_copy = dict(t)
                t_copy["is_own_task"] = True
                result.append(t_copy)
            else:
                result.append({
                    "task_id": t.get("task_id"),
                    "complaint_id": t.get("complaint_id"),
                    "department_id": t.get("department_id"),
                    "department_name": t.get("department_name"),
                    "task_role": t.get("task_role"),
                    "status": t.get("status"),
                    "acknowledged_at": t.get("acknowledged_at"),
                    "completed_at": t.get("completed_at"),
                    "updated_at": t.get("updated_at"),
                    "is_own_task": False,
                })
        return result

    @staticmethod
    def _ensure_department_task_exists_from_complaint(db, complaint: dict, dept_id: str):
        """Backfills a legacy single-department task row lazily when an older complaint has no task record yet."""
        task = db.department_tasks.find_one({
            "complaint_id": complaint["complaint_id"],
            "department_id": str(dept_id),
        })
        if task:
            return task
        if str(complaint.get("assigned_department_id") or "") == str(dept_id):
            dept_doc = DepartmentService.get_department_by_id(dept_id) or {}
            dept_name = dept_doc.get("department_name") or complaint.get("department") or "Department"
            strategy = complaint.get("routing_strategy") or "PRIMARY_ONLY"
            is_crit = str(complaint.get("severity") or "").upper() == "CRITICAL" or str(complaint.get("urgency") or "").upper() in {"CRITICAL", "IMMEDIATE"}
            created = DepartmentTaskService.ensure_task_for_assignment(
                complaint_id=complaint["complaint_id"],
                department_id=str(dept_id),
                department_name=dept_name,
                task_role="SHARED_PRIMARY" if strategy == "SHARED" else "PRIMARY",
                routing_strategy=strategy,
                assigned_by=complaint.get("assigned_by") or "SYSTEM",
                is_critical=is_crit,
                initial_status="ASSIGNED",
            )
            return db.department_tasks.find_one({"task_id": created["task_id"]})
        return None

    @staticmethod
    def acknowledge_task(complaint_id: str, dept_id: str, officer_id: str = None) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        complaint = db.complaints.find_one({
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE",
        })
        if not complaint:
            raise ValueError("Complaint not found.")

        # If pending critical handover awaits this department, route through HandoverService acknowledgement safeguard
        pending_ho = complaint.get("pending_handover")
        if (
            isinstance(pending_ho, dict)
            and str(pending_ho.get("receiving_department_id") or "") == str(dept_id)
            and complaint.get("handover_status") in {"Transfer Pending Acknowledgement", "Acknowledgement Overdue"}
        ):
            from backend.app.services.handover_service import HandoverService
            HandoverService.acknowledge_handover(
                complaint_id=complaint_id,
                receiving_dept_id=str(dept_id),
                officer_id=str(officer_id or dept_id),
            )

        task = DepartmentTaskService._ensure_department_task_exists_from_complaint(db, complaint, str(dept_id))
        if not task:
            raise PermissionError("Forbidden: no departmental task assigned to your department.")

        if task.get("status") in {"REJECTED", "UNABLE_TO_COMPLETE"}:
            raise ValueError(f"Cannot acknowledge task in {task.get('status')} state.")

        now = datetime.datetime.now(datetime.timezone.utc)
        if task.get("status") in {"ACKNOWLEDGED", "IN_PROGRESS", "COMPLETED"} and task.get("acknowledged_at"):
            return {"task": serialize_doc(task), "already_acknowledged": True}

        ack_event = {
            "event": "TASK_ACKNOWLEDGED",
            "status": "ACKNOWLEDGED",
            "actor": str(officer_id or dept_id),
            "timestamp": now,
        }
        res = db.department_tasks.update_one(
            {"task_id": task["task_id"], "version": task.get("version", 1)},
            {
                "$set": {
                    "status": "ACKNOWLEDGED",
                    "acknowledged_at": now,
                    "acknowledged_by": str(officer_id or dept_id),
                    "responsible_officer": str(officer_id or dept_id),
                    "overdue_escalated": False,
                    "updated_at": now,
                },
                "$inc": {"version": 1},
                "$push": {"task_history": ack_event},
            },
        )
        if res.matched_count == 0:
            raise RuntimeError("Conflict: task modified concurrently. Please retry.")

        # Update complaint overall status if still SUBMITTED/ASSIGNED
        cur_status = str(complaint.get("status") or "ASSIGNED").upper()
        next_overall = cur_status
        if cur_status in {"SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "AWAITING_SECONDARY_DEPARTMENT"}:
            next_overall = "ACCEPTED"

        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": {"status": next_overall, "updated_at": now},
                "$push": {
                    "timeline": {
                        "event": "DEPARTMENT_TASK_ACKNOWLEDGED",
                        "timestamp": now,
                        "actor": f"DEPT:{task['department_name']}",
                        "notes": f"{task['department_name']} explicitly acknowledged assignment ({task['task_id']}).",
                    }
                },
            },
        )

        NotificationService.create_notification(
            role="ADMIN",
            title=f"Assignment Acknowledged: {complaint_id}",
            message=f"{task['department_name']} explicitly acknowledged task {task['task_id']} for complaint {complaint_id}.",
            notification_type="INFO",
            link=f"/admin/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={"dedupe_key": f"task_ack:{complaint_id}:{dept_id}:{task.get('version', 1)}"},
        )

        updated_cmp = db.complaints.find_one({"complaint_id": complaint_id})
        is_shared_cmp = str((updated_cmp or complaint).get("routing_strategy") or "").upper() == "SHARED"
        if updated_cmp and (next_overall != cur_status or is_shared_cmp):
            NotificationService.notify_complaint_status_change(
                complaint=updated_cmp,
                previous_status=cur_status,
                new_status=next_overall,
                updated_by=str(dept_id),
                department_name=task["department_name"],
                remarks=f"{task['department_name']} acknowledged assignment and began intake.",
                allow_same_status_progress=is_shared_cmp,
            )

        log_audit(
            action="DEPARTMENT_TASK_ACKNOWLEDGED",
            target_id=complaint_id,
            new_value={"task_id": task["task_id"], "department_id": str(dept_id), "department": task["department_name"]},
        )

        updated_task = db.department_tasks.find_one({"task_id": task["task_id"]})
        return {"task": serialize_doc(updated_task), "already_acknowledged": False}

    @staticmethod
    def reject_task(complaint_id: str, dept_id: str, reason: str, unable: bool = False, officer_id: str = None) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        clean_reason = (reason or "").strip()
        if len(clean_reason) < 5:
            raise ValueError("A rejection/inability reason (at least 5 characters) is required.")

        complaint = db.complaints.find_one({
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE",
        })
        if not complaint:
            raise ValueError("Complaint not found.")

        # If this is a critical pending handover, route through HandoverService rejection safeguard
        pending_ho = complaint.get("pending_handover")
        if (
            isinstance(pending_ho, dict)
            and str(pending_ho.get("receiving_department_id") or "") == str(dept_id)
            and complaint.get("handover_status") in {"Transfer Pending Acknowledgement", "Acknowledgement Overdue"}
        ):
            from backend.app.services.handover_service import HandoverService
            HandoverService.reject_handover(
                complaint_id=complaint_id,
                receiving_dept_id=str(dept_id),
                reason=clean_reason,
                officer_id=str(officer_id or dept_id),
            )

        task = DepartmentTaskService._ensure_department_task_exists_from_complaint(db, complaint, str(dept_id))
        if not task:
            raise PermissionError("Forbidden: no task found for your department on this complaint.")

        if task.get("status") == "COMPLETED":
            raise ValueError("Cannot reject an already completed departmental task.")

        new_task_status = "UNABLE_TO_COMPLETE" if unable else "REJECTED"
        now = datetime.datetime.now(datetime.timezone.utc)
        res = db.department_tasks.update_one(
            {"task_id": task["task_id"], "version": task.get("version", 1)},
            {
                "$set": {
                    "status": new_task_status,
                    "rejection_reason": clean_reason,
                    "rejected_at": now,
                    "updated_at": now,
                },
                "$inc": {"version": 1},
                "$push": {
                    "task_history": {
                        "event": f"TASK_{new_task_status}",
                        "status": new_task_status,
                        "reason": clean_reason,
                        "actor": str(officer_id or dept_id),
                        "timestamp": now,
                    }
                },
            },
        )
        if res.matched_count == 0:
            raise RuntimeError("Conflict: task modified concurrently. Please refresh and retry.")

        # Check remaining active sibling tasks (for SHARED complaints, other department continues unaffected)
        all_tasks = list(db.department_tasks.find({"complaint_id": complaint_id}))
        other_active = [
            t for t in all_tasks
            if str(t.get("department_id")) != str(dept_id) and t.get("status") in ACTIVE_TASK_STATUSES
        ]

        # Preserve accountability: do NOT wipe assigned_department_id / history
        set_cmp = {
            "requires_admin_reassignment": True,
            "last_task_rejection": {
                "task_id": task["task_id"],
                "department_id": str(dept_id),
                "department_name": task["department_name"],
                "status": new_task_status,
                "reason": clean_reason,
                "timestamp": now,
            },
            "updated_at": now,
        }
        if not other_active and complaint.get("handover_status") not in {"Reassignment Required", "Transfer Pending Acknowledgement", "Acknowledgement Overdue"}:
            set_cmp["status"] = "UNDER_REVIEW"

        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": set_cmp,
                "$push": {
                    "timeline": {
                        "event": f"DEPARTMENT_{new_task_status}",
                        "timestamp": now,
                        "actor": f"DEPT:{task['department_name']}",
                        "notes": f"{task['department_name']} marked task {new_task_status}. Reason: {clean_reason}",
                    }
                },
            },
        )

        NotificationService.create_notification(
            role="ADMIN",
            title=f"Department {new_task_status.replace('_', ' ').title()}: {complaint_id}",
            message=(
                f"{task['department_name']} reported {new_task_status.replace('_', ' ')} on {complaint_id}. "
                f"Reason: {clean_reason}"
                + (" (Co-shared department continues active response.)" if other_active else " (Reassignment required.)")
            ),
            notification_type="CRITICAL",
            link=f"/admin/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={"dedupe_key": f"task_reject:{complaint_id}:{dept_id}:{task.get('version', 1)}"},
        )

        log_audit(
            action=f"DEPARTMENT_TASK_{new_task_status}",
            target_id=complaint_id,
            new_value={"task_id": task["task_id"], "department": task["department_name"], "reason": clean_reason},
        )

        updated_task = db.department_tasks.find_one({"task_id": task["task_id"]})
        return {
            "task": serialize_doc(updated_task),
            "other_shared_tasks_active": len(other_active),
        }

    @staticmethod
    def update_task_progress(
        complaint_id: str,
        dept_id: str,
        new_status: str,
        remarks: str,
        evidence: list = None,
        estimated_completion=None,
        officer_id: str = None,
        expected_version: int = None,
    ) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        norm_status = (new_status or "IN_PROGRESS").strip().upper().replace(" ", "_")
        if norm_status not in {"ACCEPTED", "ACKNOWLEDGED", "IN_PROGRESS", "ON_HOLD"}:
            raise ValueError(f"Unsupported task progress status: {new_status}")

        task_status = "ACKNOWLEDGED" if norm_status == "ACCEPTED" else norm_status
        complaint = db.complaints.find_one({
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE",
        })
        if not complaint:
            raise ValueError("Complaint not found.")

        task = DepartmentTaskService._ensure_department_task_exists_from_complaint(db, complaint, str(dept_id))
        if not task:
            raise PermissionError("Forbidden: your department does not own a task for this complaint.")

        if task.get("status") in {"REJECTED", "UNABLE_TO_COMPLETE"}:
            raise ValueError(f"Cannot update a {task.get('status')} task.")

        clean_remarks = (remarks or "").strip()
        if task_status == "ON_HOLD" and len(clean_remarks) < 3:
            raise ValueError("Remarks are required when placing a task On Hold.")

        current_ver = int(task.get("version", 1))
        if expected_version is not None and int(expected_version) != current_ver:
            raise RuntimeError("Concurrent update detected on task. Reload latest task state before saving.")

        now = datetime.datetime.now(datetime.timezone.utc)
        ev_list = list(task.get("evidence") or [])
        if evidence:
            ev_list.extend(evidence)

        set_fields = {
            "status": task_status,
            "work_remarks": clean_remarks or task.get("work_remarks", ""),
            "evidence": ev_list,
            "responsible_officer": str(officer_id or dept_id),
            "updated_at": now,
        }
        if not task.get("acknowledged_at"):
            set_fields["acknowledged_at"] = now
            set_fields["acknowledged_by"] = str(officer_id or dept_id)

        update_res = db.department_tasks.update_one(
            {"task_id": task["task_id"], "version": current_ver},
            {
                "$set": set_fields,
                "$inc": {"version": 1},
                "$push": {
                    "task_history": {
                        "event": f"TASK_{task_status}",
                        "status": task_status,
                        "remarks": clean_remarks,
                        "evidence": evidence or [],
                        "actor": str(officer_id or dept_id),
                        "timestamp": now,
                    }
                },
            },
        )
        if update_res.matched_count == 0:
            raise RuntimeError("Conflict: another officer updated this task concurrently. Please retry.")

        # Record in complaint_progress ledger tagged with task_id & department
        prog_doc = {
            "complaint_id": complaint_id,
            "task_id": task["task_id"],
            "department_id": str(dept_id),
            "department_name": task["department_name"],
            "description": clean_remarks or f"Task updated to {task_status}",
            "status": task_status,
            "previous_status": task.get("status"),
            "evidence": evidence or [],
            "estimated_completion": estimated_completion,
            "created_at": now,
        }
        db.complaint_progress.insert_one(prog_doc)

        # Sync overall complaint status carefully without resolving shared/multi-stage complaints prematurely
        prev_cmp_status = str(complaint.get("status") or "ASSIGNED").upper()
        next_cmp_status = prev_cmp_status
        if prev_cmp_status in {"SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "ACCEPTED", "AWAITING_SECONDARY_DEPARTMENT"}:
            next_cmp_status = "IN_PROGRESS" if task_status == "IN_PROGRESS" else ("ON_HOLD" if task_status == "ON_HOLD" and complaint.get("routing_strategy") != "SHARED" else "ACCEPTED")
        elif task_status == "IN_PROGRESS" and prev_cmp_status == "ON_HOLD":
            next_cmp_status = "IN_PROGRESS"

        cmp_update = {"updated_at": now}
        if next_cmp_status != prev_cmp_status:
            cmp_update["status"] = next_cmp_status
        if estimated_completion:
            cmp_update["estimated_completion"] = estimated_completion

        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": cmp_update,
                "$push": {
                    "timeline": {
                        "event": f"TASK_{task_status}",
                        "timestamp": now,
                        "actor": f"DEPT:{task['department_name']}",
                        "notes": f"[{task['department_name']}] {clean_remarks or task_status}",
                    }
                },
            },
        )

        NotificationService.create_notification(
            role="ADMIN",
            title=f"Department Task Progress: {complaint_id}",
            message=f"{task['department_name']} updated task {task['task_id']} to {task_status}: {clean_remarks[:140]}",
            notification_type="INFO",
            link=f"/admin/complaints/{complaint_id}",
            complaint_id=complaint_id,
        )

        updated_cmp = db.complaints.find_one({"complaint_id": complaint_id})
        if updated_cmp:
            NotificationService.notify_complaint_status_change(
                complaint=updated_cmp,
                previous_status=prev_cmp_status,
                new_status=next_cmp_status,
                updated_by=str(dept_id),
                department_name=task["department_name"],
                remarks=clean_remarks,
                allow_same_status_progress=bool(clean_remarks),
            )

        updated_task = db.department_tasks.find_one({"task_id": task["task_id"]})
        return {"task": serialize_doc(updated_task), "progress": serialize_doc(prog_doc)}

    @staticmethod
    def submit_task_completion(
        complaint_id: str,
        dept_id: str,
        work_summary: str,
        remarks: str = "",
        evidence: list = None,
        completion_status: str = "COMPLETED",
        officer_id: str = None,
    ) -> dict:
        """
        Submits a department's independent completion report.
        - Shared workflow: Only marks THIS department's task Completed. Overall complaint enters
          AWAITING_SUPER_ADMIN_REVIEW only when ALL required shared tasks are Completed.
        - Sequential workflow: Primary completion sets complaint to AWAITING_SUPER_ADMIN_REVIEW so Super Admin
          can approve transfer to Secondary, complete without Secondary, or return for rework.
        - Primary Only workflow: Moves complaint to AWAITING_SUPER_ADMIN_REVIEW for final Super Admin approval.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        summary_clean = (work_summary or "").strip()
        if len(summary_clean) < 5:
            raise ValueError("Detailed work summary / completion report (at least 5 characters) is required.")

        complaint = db.complaints.find_one({
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE",
        })
        if not complaint:
            raise ValueError("Complaint not found.")

        task = DepartmentTaskService._ensure_department_task_exists_from_complaint(db, complaint, str(dept_id))
        if not task:
            raise PermissionError("Forbidden: no task belongs to your department for this complaint.")

        if task.get("status") in {"REJECTED", "UNABLE_TO_COMPLETE"}:
            raise ValueError("Rejected task cannot be submitted as completed.")

        now = datetime.datetime.now(datetime.timezone.utc)
        ev_list = list(task.get("evidence") or [])
        if evidence:
            ev_list.extend(evidence)

        report = {
            "work_summary": summary_clean,
            "remarks": (remarks or "").strip(),
            "evidence": evidence or [],
            "completion_status": completion_status or "COMPLETED",
            "submitted_by": str(officer_id or dept_id),
            "submitted_at": now,
        }

        res = db.department_tasks.update_one(
            {"task_id": task["task_id"], "version": task.get("version", 1)},
            {
                "$set": {
                    "status": "COMPLETED",
                    "completion_report": report,
                    "evidence": ev_list,
                    "completed_at": now,
                    "acknowledged_at": task.get("acknowledged_at") or now,
                    "updated_at": now,
                },
                "$inc": {"version": 1},
                "$push": {
                    "task_history": {
                        "event": "TASK_COMPLETED",
                        "status": "COMPLETED",
                        "work_summary": summary_clean,
                        "remarks": report["remarks"],
                        "actor": str(officer_id or dept_id),
                        "timestamp": now,
                    }
                },
            },
        )
        if res.matched_count == 0:
            raise RuntimeError("Conflict: task updated concurrently. Retry submission.")

        # Record in complaint_progress history as well
        db.complaint_progress.insert_one({
            "complaint_id": complaint_id,
            "task_id": task["task_id"],
            "department_id": str(dept_id),
            "department_name": task["department_name"],
            "description": f"Completion Report: {summary_clean}",
            "status": "COMPLETED",
            "previous_status": task.get("status"),
            "evidence": evidence or [],
            "created_at": now,
        })

        all_tasks = list(db.department_tasks.find({"complaint_id": complaint_id}))
        strategy = (complaint.get("routing_strategy") or task.get("routing_strategy") or "PRIMARY_ONLY").upper()
        prev_cmp_status = str(complaint.get("status") or "IN_PROGRESS").upper()

        cmp_set = {"updated_at": now}
        next_cmp_status = prev_cmp_status
        timeline_note = f"{task['department_name']} submitted completion report."

        if strategy == "SHARED":
            incomplete = [t for t in all_tasks if t.get("status") != "COMPLETED"]
            if len(incomplete) == 0 and len(all_tasks) >= 2:
                next_cmp_status = "AWAITING_SUPER_ADMIN_REVIEW"
                cmp_set["status"] = next_cmp_status
                cmp_set["all_shared_tasks_completed"] = True
                timeline_note = "Both shared departments completed independent tasks. Awaiting final Super Admin review."
                NotificationService.create_notification(
                    role="ADMIN",
                    title=f"Combined Completion Alert (Final Review Required): {complaint_id}",
                    message=(
                        f"All shared departmental tasks for {complaint_id} are now completed "
                        f"({', '.join(t['department_name'] for t in all_tasks)}). Final Super Admin review required for resolution."
                    ),
                    notification_type="SUCCESS",
                    link=f"/admin/complaints/{complaint_id}",
                    complaint_id=complaint_id,
                    extra_fields={"dedupe_key": f"combined_shared_complete:{complaint_id}"},
                )
            else:
                next_cmp_status = "IN_PROGRESS"
                cmp_set["status"] = next_cmp_status
                cmp_set["all_shared_tasks_completed"] = False
                NotificationService.create_notification(
                    role="ADMIN",
                    title=f"Partial Shared Task Completed: {complaint_id}",
                    message=(
                        f"{task['department_name']} completed its shared task for {complaint_id}. "
                        f"Co-shared department task(s) remain active."
                    ),
                    notification_type="INFO",
                    link=f"/admin/complaints/{complaint_id}",
                    complaint_id=complaint_id,
                )
        elif strategy == "SEQUENTIAL":
            next_cmp_status = "AWAITING_SUPER_ADMIN_REVIEW"
            cmp_set["status"] = next_cmp_status
            if task.get("task_role") == "SECONDARY":
                cmp_set["sequential_stage"] = "SECONDARY_COMPLETED_AWAITING_ADMIN"
                NotificationService.create_notification(
                    role="ADMIN",
                    title=f"Sequential Secondary Work Completed: {complaint_id}",
                    message=(
                        f"{task['department_name']} (Secondary Stage) submitted its completion report for {complaint_id}. "
                        f"Final Super Admin review required."
                    ),
                    notification_type="SUCCESS",
                    link=f"/admin/complaints/{complaint_id}",
                    complaint_id=complaint_id,
                )
            else:
                cmp_set["sequential_stage"] = "PRIMARY_COMPLETED_AWAITING_ADMIN"
                cmp_set["primary_completion_report"] = report
                timeline_note = f"Primary stage ({task['department_name']}) completed. Awaiting Super Admin transfer/review decision."
                NotificationService.create_notification(
                    role="ADMIN",
                    title=f"Primary Sequential Work Completed (Review Required): {complaint_id}",
                    message=(
                        f"{task['department_name']} completed the primary stage for sequential complaint {complaint_id}. "
                        f"Review report to transfer to secondary department or finalize."
                    ),
                    notification_type="WARNING",
                    link=f"/admin/complaints/{complaint_id}",
                    complaint_id=complaint_id,
                )
        else:
            next_cmp_status = "AWAITING_SUPER_ADMIN_REVIEW"
            cmp_set["status"] = next_cmp_status
            NotificationService.create_notification(
                role="ADMIN",
                title=f"Completion Report Submitted (Final Review): {complaint_id}",
                message=(
                    f"{task['department_name']} completed task {task['task_id']} for {complaint_id}. "
                    f"Ready for Super Admin final verification."
                ),
                notification_type="SUCCESS",
                link=f"/admin/complaints/{complaint_id}",
                complaint_id=complaint_id,
            )

        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": cmp_set,
                "$push": {
                    "timeline": {
                        "event": "DEPARTMENT_TASK_COMPLETED",
                        "timestamp": now,
                        "actor": f"DEPT:{task['department_name']}",
                        "notes": timeline_note,
                    }
                },
            },
        )

        updated_cmp = db.complaints.find_one({"complaint_id": complaint_id})
        if updated_cmp:
            if strategy == "SHARED" and next_cmp_status != "AWAITING_SUPER_ADMIN_REVIEW":
                pending_names = ", ".join(t["department_name"] for t in all_tasks if t.get("status") != "COMPLETED")
                citizen_remark = (
                    f"{task['department_name']} submitted its completion report. "
                    f"Partner department ({pending_names}) still has work pending."
                )
            elif next_cmp_status == "AWAITING_SUPER_ADMIN_REVIEW":
                citizen_remark = (
                    f"All departmental completion reports have been submitted by {', '.join(t['department_name'] for t in all_tasks)} "
                    f"and Super Admin verification is pending."
                    if strategy == "SHARED"
                    else f"{task['department_name']} submitted its completion report and Super Admin verification is pending."
                )
            else:
                citizen_remark = f"{task['department_name']} completed its work."
            NotificationService.notify_complaint_status_change(
                complaint=updated_cmp,
                previous_status=prev_cmp_status,
                new_status=next_cmp_status,
                updated_by=str(dept_id),
                department_name=task["department_name"],
                remarks=citizen_remark,
                allow_same_status_progress=True,
            )

        log_audit(
            action="DEPARTMENT_TASK_COMPLETED",
            target_id=complaint_id,
            new_value={
                "task_id": task["task_id"],
                "department_id": str(dept_id),
                "department": task["department_name"],
                "routing_strategy": strategy,
                "overall_status": next_cmp_status,
            },
        )

        updated_task = db.department_tasks.find_one({"task_id": task["task_id"]})
        return {
            "task": serialize_doc(updated_task),
            "complaint": serialize_doc(updated_cmp),
            "all_tasks_completed": all(t.get("status") == "COMPLETED" for t in db.department_tasks.find({"complaint_id": complaint_id})),
        }

    @staticmethod
    def check_and_escalate_overdue_tasks() -> list:
        """Detects unacknowledged tasks past deadline_at and escalates cleanly without duplicate notifications."""
        db = Database.get_db()
        if db is None:
            return []

        now = datetime.datetime.now(datetime.timezone.utc)
        candidates = list(db.department_tasks.find({
            "status": {"$in": ["AWAITING_ACKNOWLEDGEMENT", "ASSIGNED"]},
        }))

        escalated_ids = []
        for task in candidates:
            if task.get("overdue_escalated"):
                continue
            dl = _parse_dt(task.get("deadline_at"))
            if not dl or now <= dl:
                continue

            res = db.department_tasks.update_one(
                {"task_id": task["task_id"], "overdue_escalated": {"$ne": True}},
                {
                    "$set": {"overdue_escalated": True, "escalated_at": now, "updated_at": now},
                    "$push": {
                        "task_history": {
                            "event": "ACKNOWLEDGEMENT_OVERDUE_ESCALATED",
                            "status": task.get("status"),
                            "actor": "SYSTEM_ESCALATION_MONITOR",
                            "timestamp": now,
                        }
                    },
                },
            )
            if res.modified_count == 0:
                continue

            cid = task["complaint_id"]
            escalated_ids.append(task["task_id"])

            NotificationService.create_notification(
                user_id=str(task["department_id"]),
                role="DEPARTMENT",
                title=f"OVERDUE Acknowledgement Escalation: {cid}",
                message=(
                    f"Task {task['task_id']} for complaint {cid} has exceeded its acknowledgement deadline. "
                    f"Acknowledge immediately or respond with reason."
                ),
                notification_type="CRITICAL",
                link=f"/department/complaints/{cid}",
                complaint_id=cid,
                extra_fields={"dedupe_key": f"task_overdue_dept:{task['task_id']}"},
            )
            NotificationService.create_notification(
                role="ADMIN",
                title=f"Overdue Department Acknowledgement: {cid}",
                message=(
                    f"{task['department_name']} failed to acknowledge task {task['task_id']} "
                    f"before the deadline for complaint {cid}."
                ),
                notification_type="CRITICAL",
                link=f"/admin/complaints/{cid}",
                complaint_id=cid,
                extra_fields={"dedupe_key": f"task_overdue_admin:{task['task_id']}"},
            )
            db.complaints.update_one(
                {"complaint_id": cid},
                {
                    "$push": {
                        "timeline": {
                            "event": "TASK_ACKNOWLEDGEMENT_OVERDUE",
                            "timestamp": now,
                            "actor": "SYSTEM_ESCALATION_MONITOR",
                            "notes": f"{task['department_name']} task {task['task_id']} overdue for acknowledgement.",
                        }
                    }
                },
            )
            log_audit(
                action="DEPARTMENT_TASK_OVERDUE_ESCALATED",
                target_id=cid,
                metadata={"task_id": task["task_id"], "department_id": task["department_id"]},
            )

        return escalated_ids
