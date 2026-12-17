import datetime
import uuid
from bson import ObjectId
from backend.config import Config
from backend.app.extensions import Database, serialize_doc
from backend.app.utils.audit import log_audit
from backend.app.services.notification_service import NotificationService
from backend.app.services.department_service import DepartmentService
from backend.app.services.email_service import EmailService

HANDOVER_STATUSES = {
    "TRANSFER_PENDING": "Transfer Pending Acknowledgement",
    "ACKNOWLEDGED": "Acknowledged",
    "OVERDUE": "Acknowledgement Overdue",
    "REJECTED": "Acceptance Rejected",
    "REASSIGNMENT_REQUIRED": "Reassignment Required",
    "COMPLETED": "Transfer Completed",
}

ACTIVE_HANDOVER_STATUSES = [
    HANDOVER_STATUSES["TRANSFER_PENDING"],
    HANDOVER_STATUSES["OVERDUE"],
]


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


def _is_critical_complaint(complaint: dict) -> bool:
    urgency = str(complaint.get("urgency") or "").strip().upper()
    severity = str(complaint.get("severity") or "").strip().upper()
    priority = str(complaint.get("priority") or "").strip().upper()
    tier = str(complaint.get("auto_routed_urgency_tier") or "").strip().upper()
    ai_pred = complaint.get("ai_prediction") if isinstance(complaint.get("ai_prediction"), dict) else {}
    return (
        tier == "CRITICAL"
        or urgency in {"CRITICAL", "IMMEDIATE"}
        or severity == "CRITICAL"
        or priority == "CRITICAL"
        or bool(ai_pred.get("is_critical_emergency"))
    )


class HandoverService:
    """Manages Critical complaint re-routing, responsibility retention, acknowledgements, rejections, and timeout escalation."""

    @staticmethod
    def initiate_reroute(
        complaint_id: str,
        origin_dept_id: str,
        target_dept_id: str,
        reason: str,
        officer_id: str = None,
    ) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        clean_reason = (reason or "").strip()
        if len(clean_reason) < 3:
            raise ValueError("A clear re-routing reason is required.")

        if not target_dept_id:
            raise ValueError("Receiving department must be selected.")

        if str(target_dept_id) == str(origin_dept_id):
            raise ValueError("Cannot re-route complaint to the currently responsible department.")

        existing = db.complaints.find_one({
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE",
        })
        if not existing:
            raise ValueError("Complaint not found.")

        if str(existing.get("assigned_department_id") or "") != str(origin_dept_id):
            raise PermissionError("Forbidden: only the currently responsible department can initiate re-routing.")

        if not _is_critical_complaint(existing):
            raise ValueError("Immediate self-service handover applies strictly to Critical urgency complaints.")

        if str(existing.get("status") or "").upper() in {"RESOLVED", "CLOSED", "REJECTED"}:
            raise ValueError("Cannot re-route a resolved, closed, or rejected complaint.")

        if existing.get("handover_status") in ACTIVE_HANDOVER_STATUSES:
            raise RuntimeError("An active transfer handover is already pending acknowledgement for this complaint.")

        origin_dept = DepartmentService.get_department_by_id(origin_dept_id)
        target_dept = DepartmentService.get_department_by_id(target_dept_id)
        if not target_dept or target_dept.get("active") is False:
            raise ValueError("Selected receiving department is invalid or inactive.")

        orig_name = (origin_dept or {}).get("department_name") or existing.get("department") or "Origin Department"
        recv_name = target_dept.get("department_name")

        now = datetime.datetime.now(datetime.timezone.utc)
        timeout_mins = max(1, int(getattr(Config, "HANDOVER_ACK_TIMEOUT_MINUTES", 10)))
        deadline_at = now + datetime.timedelta(minutes=timeout_mins)
        handover_id = f"HO-{uuid.uuid4().hex[:8].upper()}"

        pending_handover = {
            "handover_id": handover_id,
            "complaint_id": complaint_id,
            "original_department_id": str(origin_dept_id),
            "original_department_name": orig_name,
            "receiving_department_id": str(target_dept_id),
            "receiving_department_name": recv_name,
            "initiated_by": str(officer_id or origin_dept_id),
            "initiated_at": now,
            "notification_timestamp": now,
            "deadline_at": deadline_at,
            "reason": clean_reason,
            "status": HANDOVER_STATUSES["TRANSFER_PENDING"],
            "escalated_at": None,
        }

        audit_entry = {
            "handover_id": handover_id,
            "complaint_id": complaint_id,
            "event": "REROUTE_INITIATED",
            "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
            "original_department_id": str(origin_dept_id),
            "original_department": orig_name,
            "proposed_receiving_department_id": str(target_dept_id),
            "proposed_receiving_department": recv_name,
            "initiated_by": str(officer_id or origin_dept_id),
            "reason": clean_reason,
            "notification_timestamp": now,
            "deadline_at": deadline_at,
            "acknowledged_at": None,
            "acknowledged_by": None,
            "rejection_reason": None,
            "escalation_timestamp": None,
            "transfer_completed_at": None,
            "super_admin_intervention": None,
            "timestamp": now,
        }

        # Atomic compare-and-swap guard: prevents duplicate or conflicting active transfers.
        # NOTE: assigned_department_id & department REMAIN the original department!
        res = db.complaints.update_one(
            {
                "complaint_id": complaint_id,
                "assigned_department_id": str(origin_dept_id),
                "handover_status": {"$nin": ACTIVE_HANDOVER_STATUSES},
            },
            {
                "$set": {
                    "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
                    "pending_handover": pending_handover,
                    "critical_responsibility_retained_by": str(origin_dept_id),
                    "updated_at": now,
                },
                "$push": {
                    "handover_history": audit_entry,
                    "timeline": {
                        "event": "CRITICAL_HANDOVER_INITIATED",
                        "timestamp": now,
                        "actor": str(officer_id or origin_dept_id),
                        "notes": f"Handover initiated from {orig_name} to {recv_name} (Transfer Pending Acknowledgement). Reason: {clean_reason}",
                    },
                },
            },
        )
        if res.matched_count == 0:
            raise RuntimeError("Conflict: complaint handover state changed concurrently. Please refresh.")

        updated = db.complaints.find_one({"complaint_id": complaint_id})
        display_title = updated.get("translated_title_en") or updated.get("title") or "Critical Complaint"
        display_desc = updated.get("translated_text_en") or updated.get("original_text") or ""
        loc_addr = (updated.get("location") or {}).get("address") or "GPS Coordinates Logged"

        # 1. Notify Receiving Department (Urgent handover request with explicit actions)
        recv_email = DepartmentService.get_department_email(str(target_dept_id))
        if recv_email:
            EmailService.send_idempotent_email(
                complaint_id=complaint_id,
                email_type="HANDOVER_REQUEST",
                event_id=handover_id,
                recipient=recv_email,
                subject=f"[CRITICAL HANDOVER] Action Required - {complaint_id}",
                body_text=(
                    f"CRITICAL COMPLAINT HANDOVER REQUEST\n\n"
                    f"Complaint ID: {complaint_id}\n"
                    f"Title: {display_title}\n"
                    f"Description: {display_desc}\n"
                    f"Location: {loc_addr}\n"
                    f"Urgency: {updated.get('urgency') or 'CRITICAL'}\n"
                    f"Original Department: {orig_name}\n"
                    f"Re-routing Reason: {clean_reason}\n"
                    f"Initiated At: {now.isoformat()}\n"
                    f"Acknowledge Deadline: {deadline_at.isoformat()}\n\n"
                    f"Please log in immediately to Acknowledge & Accept or select Unable to Accept."
                ),
            )

        NotificationService.create_notification(
            user_id=str(target_dept_id),
            role="DEPARTMENT",
            title=f"URGENT Critical Handover Request: {complaint_id}",
            message=(
                f"[CRITICAL] {display_title}\n"
                f"{display_desc[:160]}\n"
                f"Location: {loc_addr} | From: {orig_name}\n"
                f"Reason: {clean_reason} | Initiated: {now.strftime('%Y-%m-%d %H:%M UTC')}\n"
                f"Action required: Acknowledge & Accept or Unable to Accept."
            ),
            notification_type="CRITICAL",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
                "original_department": orig_name,
                "reroute_reason": clean_reason,
                "reroute_timestamp": now.isoformat(),
                "deadline_at": deadline_at.isoformat(),
                "urgency": updated.get("urgency") or "CRITICAL",
                "location_address": loc_addr,
                "action_required": True,
            },
        )

        # 2. Notify Original Department (Responsibility retained notice)
        NotificationService.create_notification(
            user_id=str(origin_dept_id),
            role="DEPARTMENT",
            title=f"Handover Initiated (Responsibility Retained): {complaint_id}",
            message=(
                f"Transfer request sent to {recv_name} ({HANDOVER_STATUSES['TRANSFER_PENDING']}). "
                f"{orig_name} retains active emergency responsibility until {recv_name} explicitly acknowledges."
            ),
            notification_type="WARNING",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
                "receiving_department": recv_name,
            },
        )

        # 3. Notify Super Admin immediately (informational — does not hold transfer for approval)
        NotificationService.create_notification(
            role="ADMIN",
            title=f"Critical Handover Initiated: {complaint_id}",
            message=(
                f"{orig_name} initiated Critical handover to {recv_name}.\n"
                f"Status: {HANDOVER_STATUSES['TRANSFER_PENDING']} | Reason: {clean_reason}\n"
                f"{orig_name} retains active responsibility until acknowledged."
            ),
            notification_type="CRITICAL",
            link=f"/admin/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
                "original_department": orig_name,
                "receiving_department": recv_name,
                "reason": clean_reason,
            },
        )

        log_audit(
            action="CRITICAL_HANDOVER_INITIATED",
            admin_id=None,
            target_id=complaint_id,
            old_value={"assigned_department": orig_name, "assigned_department_id": str(origin_dept_id)},
            new_value={
                "handover_id": handover_id,
                "proposed_receiving_department": recv_name,
                "proposed_receiving_department_id": str(target_dept_id),
                "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
                "reason": clean_reason,
            },
        )

        return serialize_doc(updated)

    @staticmethod
    def acknowledge_handover(complaint_id: str, receiving_dept_id: str, officer_id: str = None) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        existing = db.complaints.find_one({
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE",
        })
        if not existing:
            raise ValueError("Complaint not found.")

        pending = existing.get("pending_handover")
        cur_ho_status = existing.get("handover_status")
        if not pending or cur_ho_status not in ACTIVE_HANDOVER_STATUSES:
            raise ValueError("No active pending handover exists for this complaint.")

        if str(pending.get("receiving_department_id")) != str(receiving_dept_id):
            raise PermissionError("Forbidden: only the proposed receiving department may acknowledge this transfer.")

        handover_id = pending.get("handover_id")
        orig_dept_id = str(pending.get("original_department_id") or existing.get("assigned_department_id"))
        orig_name = pending.get("original_department_name") or existing.get("department")
        recv_name = pending.get("receiving_department_name")
        recv_dept = DepartmentService.get_department_by_id(receiving_dept_id)
        if recv_dept and recv_dept.get("department_name"):
            recv_name = recv_dept["department_name"]

        now = datetime.datetime.now(datetime.timezone.utc)
        prev_status = existing.get("status", "ASSIGNED")

        ack_entry = {
            "handover_id": handover_id,
            "complaint_id": complaint_id,
            "event": "HANDOVER_ACKNOWLEDGED",
            "handover_status": HANDOVER_STATUSES["ACKNOWLEDGED"],
            "original_department_id": orig_dept_id,
            "original_department": orig_name,
            "proposed_receiving_department_id": str(receiving_dept_id),
            "proposed_receiving_department": recv_name,
            "initiated_by": pending.get("initiated_by"),
            "reason": pending.get("reason"),
            "notification_timestamp": pending.get("notification_timestamp"),
            "acknowledged_at": now,
            "acknowledged_by": str(officer_id or receiving_dept_id),
            "rejection_reason": None,
            "escalation_timestamp": pending.get("escalated_at"),
            "transfer_completed_at": None,
            "super_admin_intervention": None,
            "timestamp": now,
        }

        completed_entry = {
            "handover_id": handover_id,
            "complaint_id": complaint_id,
            "event": "TRANSFER_COMPLETED",
            "handover_status": HANDOVER_STATUSES["COMPLETED"],
            "original_department_id": orig_dept_id,
            "original_department": orig_name,
            "proposed_receiving_department_id": str(receiving_dept_id),
            "proposed_receiving_department": recv_name,
            "initiated_by": pending.get("initiated_by"),
            "reason": pending.get("reason"),
            "notification_timestamp": pending.get("notification_timestamp"),
            "acknowledged_at": now,
            "acknowledged_by": str(officer_id or receiving_dept_id),
            "rejection_reason": None,
            "escalation_timestamp": pending.get("escalated_at"),
            "transfer_completed_at": now,
            "super_admin_intervention": None,
            "timestamp": now,
        }

        prev_hist_ids = list(existing.get("previous_responsible_department_ids") or [])
        if orig_dept_id and orig_dept_id not in prev_hist_ids:
            prev_hist_ids.append(orig_dept_id)

        updated_ho_history = list(existing.get("handover_history") or []) + [ack_entry, completed_entry]

        assignment_entry = {
            "complaint_id": complaint_id,
            "original_predicted_department": existing.get("predicted_department") or (existing.get("ai_prediction") or {}).get("primary_department"),
            "previous_department": orig_name,
            "assigned_department": recv_name,
            "assigned_department_id": str(receiving_dept_id),
            "detected_urgency": existing.get("urgency"),
            "detected_priority": existing.get("priority"),
            "assignment_type": "CRITICAL_HANDOVER_ACCEPTED",
            "assigned_by": f"HANDOVER_ACK:{receiving_dept_id}",
            "admin_id": None,
            "reason": pending.get("reason"),
            "timestamp": now,
        }

        # Atomic compare-and-swap transfer: only succeeds if this exact handover is still active
        is_sequential_stage2 = pending.get("transfer_kind") == "SEQUENTIAL_STAGE_2"
        set_ack_fields = {
            "assigned_department_id": str(receiving_dept_id),
            "department": recv_name,
            "assigned_by": f"HANDOVER_ACK:{receiving_dept_id}",
            "assigned_at": now,
            "status": "ASSIGNED",
            "routing_mode": "SEQUENTIAL_STAGE_2" if is_sequential_stage2 else "HANDOVER_TRANSFERRED",
            "handover_status": HANDOVER_STATUSES["COMPLETED"],
            "pending_handover": None,
            "critical_responsibility_retained_by": None,
            "last_acknowledged_at": now,
            "last_acknowledged_by": str(officer_id or receiving_dept_id),
            "last_transfer_completed_at": now,
            "previous_responsible_department_ids": prev_hist_ids,
            "handover_history": updated_ho_history,
            "updated_at": now,
        }
        if is_sequential_stage2:
            set_ack_fields["sequential_stage"] = "SECONDARY_ACTIVE"

        res = db.complaints.update_one(
            {
                "complaint_id": complaint_id,
                "pending_handover.handover_id": handover_id,
                "pending_handover.receiving_department_id": str(receiving_dept_id),
                "handover_status": {"$in": ACTIVE_HANDOVER_STATUSES},
            },
            {
                "$set": set_ack_fields,
                "$push": {
                    "assignment_history": assignment_entry,
                    "timeline": {
                        "event": "CRITICAL_HANDOVER_ACKNOWLEDGED_AND_TRANSFERRED",
                        "timestamp": now,
                        "actor": str(officer_id or receiving_dept_id),
                        "notes": f"{recv_name} acknowledged and accepted complaint from {orig_name}.",
                    },
                    "status_history": {
                        "complaint_id": complaint_id,
                        "previous_status": prev_status,
                        "new_status": "ASSIGNED",
                        "updated_by": str(officer_id or receiving_dept_id),
                        "department": recv_name,
                        "remarks": f"Handover acknowledged and transferred from {orig_name} to {recv_name}.",
                        "timestamp": now,
                    },
                },
            },
        )
        if res.matched_count == 0:
            raise RuntimeError("Conflict: handover was already acknowledged, rejected, or reassigned concurrently.")

        # Sync departmental task records cleanly
        from backend.app.services.task_service import DepartmentTaskService
        DepartmentTaskService.ensure_task_for_assignment(
            complaint_id=complaint_id,
            department_id=str(receiving_dept_id),
            department_name=recv_name,
            task_role="SECONDARY" if is_sequential_stage2 else "PRIMARY",
            routing_strategy="SEQUENTIAL" if is_sequential_stage2 else (existing.get("routing_strategy") or "PRIMARY_ONLY"),
            assigned_by=f"HANDOVER_ACK:{receiving_dept_id}",
            is_critical=_is_critical_complaint(existing),
            initial_status="ACKNOWLEDGED",
        )
        db.department_tasks.update_one(
            {"complaint_id": complaint_id, "department_id": str(receiving_dept_id)},
            {
                "$set": {
                    "status": "ACKNOWLEDGED",
                    "acknowledged_at": now,
                    "acknowledged_by": str(officer_id or receiving_dept_id),
                    "updated_at": now,
                }
            },
        )
        if not is_sequential_stage2:
            # Close out previous wrong-department task on completed non-sequential handover
            db.department_tasks.update_one(
                {"complaint_id": complaint_id, "department_id": str(orig_dept_id)},
                {"$set": {"status": "COMPLETED", "completed_at": now, "work_remarks": f"Handed over to {recv_name}.", "updated_at": now}},
            )

        updated = db.complaints.find_one({"complaint_id": complaint_id})
        display_title = updated.get("translated_title_en") or updated.get("title") or "Critical Complaint"

        # 1. Notify Original Department: acknowledged & transfer completed
        NotificationService.create_notification(
            user_id=orig_dept_id,
            role="DEPARTMENT",
            title=f"Handover Completed: {complaint_id}",
            message=(
                f"{recv_name} explicitly acknowledged and accepted responsibility for {complaint_id} ({display_title}). "
                f"Active responsibility has now transferred."
            ),
            notification_type="SUCCESS",
            link=f"/department/all-complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["COMPLETED"],
                "receiving_department": recv_name,
            },
        )

        # 2. Notify Receiving Department: transfer completed confirmation
        recv_email = DepartmentService.get_department_email(str(receiving_dept_id))
        if recv_email:
            EmailService.send_department_notification(updated, recv_email)

        NotificationService.create_notification(
            user_id=str(receiving_dept_id),
            role="DEPARTMENT",
            title=f"Critical Responsibility Transferred: {complaint_id}",
            message=f"Handover acknowledged. {recv_name} now holds primary responsibility for {display_title}.",
            notification_type="INFO",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["COMPLETED"],
                "original_department": orig_name,
            },
        )

        # 3. Notify Super Admin: acknowledgement & transfer completion
        NotificationService.create_notification(
            role="ADMIN",
            title=f"Critical Handover Completed: {complaint_id}",
            message=f"{recv_name} acknowledged handover from {orig_name}. Primary responsibility transferred cleanly.",
            notification_type="SUCCESS",
            link=f"/admin/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["COMPLETED"],
                "original_department": orig_name,
                "receiving_department": recv_name,
            },
        )

        # 4. Inform Complaint Creator of department transfer
        NotificationService.notify_complaint_status_change(
            complaint=updated,
            previous_status=prev_status,
            new_status="ASSIGNED",
            updated_by=str(officer_id or receiving_dept_id),
            department_name=recv_name,
            remarks=f"Transferred from {orig_name} to {recv_name} for immediate Critical response.",
            allow_same_status_progress=True,
        )

        log_audit(
            action="CRITICAL_HANDOVER_COMPLETED",
            admin_id=None,
            target_id=complaint_id,
            old_value={"assigned_department": orig_name, "assigned_department_id": orig_dept_id},
            new_value={
                "handover_id": handover_id,
                "assigned_department": recv_name,
                "assigned_department_id": str(receiving_dept_id),
                "handover_status": HANDOVER_STATUSES["COMPLETED"],
            },
        )

        return serialize_doc(updated)

    @staticmethod
    def reject_handover(complaint_id: str, receiving_dept_id: str, reason: str, officer_id: str = None) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        clean_reason = (reason or "").strip()
        if len(clean_reason) < 3:
            raise ValueError("A rejection reason is required when unable to accept.")

        existing = db.complaints.find_one({
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE",
        })
        if not existing:
            raise ValueError("Complaint not found.")

        pending = existing.get("pending_handover")
        cur_ho_status = existing.get("handover_status")
        if not pending or cur_ho_status not in ACTIVE_HANDOVER_STATUSES:
            raise ValueError("No active pending handover exists for this complaint.")

        if str(pending.get("receiving_department_id")) != str(receiving_dept_id):
            raise PermissionError("Forbidden: only the proposed receiving department may reject this transfer.")

        handover_id = pending.get("handover_id")
        orig_dept_id = str(pending.get("original_department_id") or existing.get("assigned_department_id"))
        orig_name = pending.get("original_department_name") or existing.get("department")
        recv_name = pending.get("receiving_department_name") or "Receiving Department"
        now = datetime.datetime.now(datetime.timezone.utc)

        rejected_entry = {
            "handover_id": handover_id,
            "complaint_id": complaint_id,
            "event": "HANDOVER_REJECTED",
            "handover_status": HANDOVER_STATUSES["REJECTED"],
            "original_department_id": orig_dept_id,
            "original_department": orig_name,
            "proposed_receiving_department_id": str(receiving_dept_id),
            "proposed_receiving_department": recv_name,
            "initiated_by": pending.get("initiated_by"),
            "reason": pending.get("reason"),
            "notification_timestamp": pending.get("notification_timestamp"),
            "acknowledged_at": None,
            "acknowledged_by": None,
            "rejected_by": str(officer_id or receiving_dept_id),
            "rejection_reason": clean_reason,
            "escalation_timestamp": pending.get("escalated_at"),
            "transfer_completed_at": None,
            "super_admin_intervention": None,
            "timestamp": now,
        }

        reassignment_entry = {
            "handover_id": handover_id,
            "complaint_id": complaint_id,
            "event": "REASSIGNMENT_REQUIRED",
            "handover_status": HANDOVER_STATUSES["REASSIGNMENT_REQUIRED"],
            "original_department_id": orig_dept_id,
            "original_department": orig_name,
            "proposed_receiving_department_id": str(receiving_dept_id),
            "proposed_receiving_department": recv_name,
            "initiated_by": pending.get("initiated_by"),
            "reason": pending.get("reason"),
            "notification_timestamp": pending.get("notification_timestamp"),
            "acknowledged_at": None,
            "acknowledged_by": None,
            "rejection_reason": clean_reason,
            "escalation_timestamp": pending.get("escalated_at"),
            "transfer_completed_at": None,
            "super_admin_intervention": "Pending Super Admin reassessment",
            "timestamp": now,
        }

        updated_ho_history = list(existing.get("handover_history") or []) + [rejected_entry, reassignment_entry]

        # Original department strictly RETAINS assigned_department_id & active responsibility
        res = db.complaints.update_one(
            {
                "complaint_id": complaint_id,
                "pending_handover.handover_id": handover_id,
                "pending_handover.receiving_department_id": str(receiving_dept_id),
                "handover_status": {"$in": ACTIVE_HANDOVER_STATUSES},
            },
            {
                "$set": {
                    "assigned_department_id": orig_dept_id,
                    "department": orig_name,
                    "handover_status": HANDOVER_STATUSES["REASSIGNMENT_REQUIRED"],
                    "pending_handover": None,
                    "critical_responsibility_retained_by": orig_dept_id,
                    "last_handover_rejection": {
                        "handover_id": handover_id,
                        "rejected_by_department_id": str(receiving_dept_id),
                        "rejected_by_department": recv_name,
                        "reason": clean_reason,
                        "rejected_at": now,
                    },
                    "handover_history": updated_ho_history,
                    "updated_at": now,
                },
                "$push": {
                    "timeline": {
                        "event": "CRITICAL_HANDOVER_REJECTED",
                        "timestamp": now,
                        "actor": str(officer_id or receiving_dept_id),
                        "notes": f"{recv_name} unable to accept handover ({clean_reason}). {orig_name} retains responsibility; Super Admin reassessment required.",
                    }
                },
            },
        )
        if res.matched_count == 0:
            raise RuntimeError("Conflict: handover state changed concurrently.")

        updated = db.complaints.find_one({"complaint_id": complaint_id})

        # 1. Notify Original Department (retains responsibility)
        NotificationService.create_notification(
            user_id=orig_dept_id,
            role="DEPARTMENT",
            title=f"Handover Rejected (Responsibility Retained): {complaint_id}",
            message=(
                f"{recv_name} could not accept {complaint_id}. Reason: {clean_reason}. "
                f"{orig_name} remains actively responsible while Super Admin reassesses."
            ),
            notification_type="CRITICAL",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["REASSIGNMENT_REQUIRED"],
                "rejection_reason": clean_reason,
            },
        )

        # 2. Notify Super Admin immediately for reassessment
        NotificationService.create_notification(
            role="ADMIN",
            title=f"Critical Handover Rejected — Reassessment Required: {complaint_id}",
            message=(
                f"{recv_name} rejected handover from {orig_name}. Reason: {clean_reason}.\n"
                f"Status: {HANDOVER_STATUSES['REJECTED']} / {HANDOVER_STATUSES['REASSIGNMENT_REQUIRED']}. "
                f"{orig_name} retains responsibility until reassigned."
            ),
            notification_type="CRITICAL",
            link=f"/admin/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["REASSIGNMENT_REQUIRED"],
                "original_department": orig_name,
                "rejected_by_department": recv_name,
                "rejection_reason": clean_reason,
            },
        )

        log_audit(
            action="CRITICAL_HANDOVER_REJECTED",
            admin_id=None,
            target_id=complaint_id,
            old_value={"proposed_receiving_department": recv_name},
            new_value={
                "handover_id": handover_id,
                "handover_status": HANDOVER_STATUSES["REASSIGNMENT_REQUIRED"],
                "retained_department": orig_name,
                "rejection_reason": clean_reason,
            },
        )

        return serialize_doc(updated)

    @staticmethod
    def check_and_escalate_overdue_handovers() -> list:
        """
        Finds pending Critical handovers past their acknowledgement deadline, transitions them atomically
        to 'Acknowledgement Overdue', alerts Super Admin + Original Department, and NEVER releases
        the original department's active responsibility.
        """
        db = Database.get_db()
        if db is None:
            return []

        now = datetime.datetime.now(datetime.timezone.utc)
        candidates = list(db.complaints.find({
            "is_training_data": False,
            "record_type": "LIVE",
            "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
        }))

        escalated_ids = []
        for doc in candidates:
            pending = doc.get("pending_handover")
            if not isinstance(pending, dict):
                continue
            deadline_dt = _parse_dt(pending.get("deadline_at"))
            if not deadline_dt or deadline_dt > now:
                continue

            cid = doc.get("complaint_id")
            handover_id = pending.get("handover_id")
            orig_dept_id = str(pending.get("original_department_id") or doc.get("assigned_department_id"))
            orig_name = pending.get("original_department_name") or doc.get("department")
            recv_name = pending.get("receiving_department_name") or "Receiving Department"

            overdue_entry = {
                "handover_id": handover_id,
                "complaint_id": cid,
                "event": "ACKNOWLEDGEMENT_OVERDUE_ESCALATED",
                "handover_status": HANDOVER_STATUSES["OVERDUE"],
                "original_department_id": orig_dept_id,
                "original_department": orig_name,
                "proposed_receiving_department_id": pending.get("receiving_department_id"),
                "proposed_receiving_department": recv_name,
                "initiated_by": pending.get("initiated_by"),
                "reason": pending.get("reason"),
                "notification_timestamp": pending.get("notification_timestamp"),
                "deadline_at": deadline_dt,
                "acknowledged_at": None,
                "acknowledged_by": None,
                "rejection_reason": None,
                "escalation_timestamp": now,
                "transfer_completed_at": None,
                "super_admin_intervention": "Escalated due to acknowledgement timeout",
                "timestamp": now,
            }

            updated_pending = dict(pending)
            updated_pending["status"] = HANDOVER_STATUSES["OVERDUE"]
            updated_pending["escalated_at"] = now

            res = db.complaints.update_one(
                {
                    "complaint_id": cid,
                    "pending_handover.handover_id": handover_id,
                    "handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"],
                },
                {
                    "$set": {
                        "handover_status": HANDOVER_STATUSES["OVERDUE"],
                        "pending_handover": updated_pending,
                        "critical_responsibility_retained_by": orig_dept_id,
                        "updated_at": now,
                    },
                    "$push": {
                        "handover_history": overdue_entry,
                        "timeline": {
                            "event": "CRITICAL_HANDOVER_ACKNOWLEDGEMENT_OVERDUE",
                            "timestamp": now,
                            "actor": "ESCALATION_MONITOR",
                            "notes": f"Acknowledgement Overdue: {recv_name} did not acknowledge before deadline. {orig_name} retains responsibility; Super Admin alerted.",
                        },
                    },
                },
            )
            if res.matched_count == 0:
                continue

            escalated_ids.append(cid)

            NotificationService.create_notification(
                user_id=orig_dept_id,
                role="DEPARTMENT",
                title=f"ACKNOWLEDGEMENT OVERDUE: {cid}",
                message=(
                    f"{recv_name} did not acknowledge Critical handover before the deadline. "
                    f"Super Admin has been escalated. {orig_name} MUST retain emergency responsibility until transferred or resolved."
                ),
                notification_type="CRITICAL",
                link=f"/department/complaints/{cid}",
                complaint_id=cid,
                extra_fields={
                    "handover_id": handover_id,
                    "handover_status": HANDOVER_STATUSES["OVERDUE"],
                    "escalation_timestamp": now.isoformat(),
                },
            )

            NotificationService.create_notification(
                role="ADMIN",
                title=f"ESCALATION — Acknowledgement Overdue: {cid}",
                message=(
                    f"CRITICAL DELAY: {recv_name} failed to acknowledge handover from {orig_name} before deadline.\n"
                    f"Status: {HANDOVER_STATUSES['OVERDUE']}. {orig_name} remains responsible; Super Admin intervention required."
                ),
                notification_type="CRITICAL",
                link=f"/admin/complaints/{cid}",
                complaint_id=cid,
                extra_fields={
                    "handover_id": handover_id,
                    "handover_status": HANDOVER_STATUSES["OVERDUE"],
                    "original_department": orig_name,
                    "receiving_department": recv_name,
                    "escalation_timestamp": now.isoformat(),
                },
            )

            log_audit(
                action="CRITICAL_HANDOVER_ESCALATED",
                admin_id=None,
                target_id=cid,
                old_value={"handover_status": HANDOVER_STATUSES["TRANSFER_PENDING"]},
                new_value={
                    "handover_id": handover_id,
                    "handover_status": HANDOVER_STATUSES["OVERDUE"],
                    "retained_department": orig_name,
                    "receiving_department": recv_name,
                    "escalation_timestamp": now.isoformat(),
                },
            )

        return escalated_ids

    @staticmethod
    def get_department_handovers(dept_id: str) -> dict:
        """
        Returns incoming pending handovers addressed to this department,
        outgoing pending/overdue handovers initiated by this department,
        and historical read-only complaints previously handed over by this department.
        """
        db = Database.get_db()
        if db is None:
            return {"incoming": [], "outgoing": [], "historical": []}

        HandoverService.check_and_escalate_overdue_handovers()

        all_live = list(db.complaints.find({
            "is_training_data": False,
            "record_type": "LIVE",
        }))

        incoming = []
        outgoing = []
        historical = []
        did = str(dept_id)

        for doc in all_live:
            ho_status = doc.get("handover_status")
            pending = doc.get("pending_handover") or {}
            assigned_id = str(doc.get("assigned_department_id") or "")
            prev_ids = [str(x) for x in (doc.get("previous_responsible_department_ids") or [])]

            if (
                ho_status in ACTIVE_HANDOVER_STATUSES
                and str(pending.get("receiving_department_id") or "") == did
            ):
                incoming.append(serialize_doc(doc))
            elif ho_status in ACTIVE_HANDOVER_STATUSES and assigned_id == did:
                outgoing.append(serialize_doc(doc))
            elif did in prev_ids and assigned_id != did:
                historical.append(serialize_doc(doc))

        return {
            "incoming": incoming,
            "outgoing": outgoing,
            "historical": historical,
        }

    @staticmethod
    def initiate_urgency_aware_reroute(
        complaint_id: str,
        origin_dept_id: str,
        target_dept_id: str,
        reason: str,
        officer_id: str = None,
    ) -> dict:
        """
        Preserves all three existing urgency-based rerouting rules cleanly:
          - CRITICAL: Immediate handover with responsibility retention until explicit acknowledgement.
          - HIGH / VERY HIGH: Direct rerouting to suggested department without prior Super Admin approval.
          - LOW / MEDIUM: Reroute request sent to Super Admin for approval (responsibility preserved).
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False, "record_type": "LIVE"})
        if not existing:
            raise ValueError("Complaint not found.")

        if str(existing.get("assigned_department_id") or "") != str(origin_dept_id):
            raise PermissionError("Forbidden: only the currently responsible department can initiate re-routing.")

        if _is_critical_complaint(existing):
            return HandoverService.initiate_reroute(
                complaint_id=complaint_id,
                origin_dept_id=origin_dept_id,
                target_dept_id=target_dept_id,
                reason=reason,
                officer_id=officer_id,
            )

        clean_reason = (reason or "").strip()
        if len(clean_reason) < 3:
            raise ValueError("A clear re-routing reason is required.")
        if not target_dept_id or str(target_dept_id) == str(origin_dept_id):
            raise ValueError("Please select a valid distinct target department.")

        target_dept = DepartmentService.get_department_by_id(target_dept_id)
        origin_dept = DepartmentService.get_department_by_id(origin_dept_id)
        if not target_dept or target_dept.get("active") is False:
            raise ValueError("Selected receiving department is invalid or inactive.")

        orig_name = (origin_dept or {}).get("department_name") or existing.get("department")
        recv_name = target_dept.get("department_name")
        urgency_u = str(existing.get("urgency") or "").strip().upper()
        priority_u = str(existing.get("priority") or "").strip().upper()
        is_high_or_very_high = (
            urgency_u in {"VERY HIGH", "VERY_HIGH", "HIGH", "WITHIN 24 HOURS"}
            or priority_u in {"VERY HIGH", "VERY_HIGH", "HIGH"}
        )

        now = datetime.datetime.now(datetime.timezone.utc)
        if is_high_or_very_high:
            from backend.app.services.complaint_service import ComplaintService
            updated = ComplaintService.assign_department(
                complaint_id=complaint_id,
                department_id=str(target_dept_id),
                admin_id=f"DIRECT_HIGH_REROUTE:{origin_dept_id}",
                reason=f"Direct high-urgency reroute from {orig_name}: {clean_reason}",
            )
            NotificationService.create_notification(
                role="ADMIN",
                title=f"High-Urgency Direct Reroute: {complaint_id}",
                message=f"{orig_name} directly rerouted {complaint_id} to {recv_name}. Reason: {clean_reason}",
                notification_type="WARNING",
                link=f"/admin/complaints/{complaint_id}",
                complaint_id=complaint_id,
            )
            return updated

        req_doc = {
            "request_id": f"RR-{uuid.uuid4().hex[:8].upper()}",
            "complaint_id": complaint_id,
            "from_department_id": str(origin_dept_id),
            "from_department_name": orig_name,
            "suggested_department_id": str(target_dept_id),
            "suggested_department_name": recv_name,
            "reason": clean_reason,
            "status": "PENDING_ADMIN_APPROVAL",
            "requested_by": str(officer_id or origin_dept_id),
            "requested_at": now,
        }
        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": {
                    "pending_reroute_request": req_doc,
                    "reroute_request_status": "PENDING_ADMIN_APPROVAL",
                    "status": "UNDER_REVIEW",
                    "updated_at": now,
                },
                "$push": {
                    "timeline": {
                        "event": "REROUTE_REQUESTED_BY_DEPARTMENT",
                        "timestamp": now,
                        "actor": f"DEPT:{orig_name}",
                        "notes": f"Requested transfer to {recv_name}: {clean_reason}",
                    }
                },
            },
        )
        NotificationService.create_notification(
            role="ADMIN",
            title=f"Department Reroute Request: {complaint_id}",
            message=f"{orig_name} requested rerouting {complaint_id} to {recv_name}. Reason: {clean_reason}",
            notification_type="INFO",
            link=f"/admin/complaints/{complaint_id}",
            complaint_id=complaint_id,
        )
        log_audit(action="LOW_MEDIUM_REROUTE_REQUESTED", target_id=complaint_id, new_value=req_doc)
        return serialize_doc(db.complaints.find_one({"complaint_id": complaint_id}))
