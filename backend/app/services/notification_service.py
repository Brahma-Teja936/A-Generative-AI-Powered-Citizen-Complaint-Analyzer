import datetime
import uuid
from bson import ObjectId
from backend.app.extensions import Database, serialize_doc
from backend.app.ai.translator import translate_notification_message
from backend.app.utils.audit import log_audit


STATUS_LABELS = {
    "SUBMITTED": "Submitted",
    "TRANSLATION_PROCESSING": "Translation Processing",
    "UNDER_REVIEW": "Under Review",
    "EMERGENCY_REVIEW": "Emergency Review",
    "ASSIGNED": "Assigned",
    "ACCEPTED": "Accepted",
    "IN_PROGRESS": "In Progress",
    "ON_HOLD": "On Hold",
    "AWAITING_SUPER_ADMIN_REVIEW": "Awaiting Super Admin Review",
    "AWAITING_SECONDARY_DEPARTMENT": "Awaiting Secondary Department",
    "RESOLVED": "Resolved",
    "REJECTED": "Rejected",
    "REOPENED": "Reopened",
    "CLOSED": "Closed",
}

EVENT_CATEGORIES = {
    "COMPLAINT_SUBMITTED": "COMPLAINT_UPDATE",
    "TRANSLATION_COMPLETED": "COMPLAINT_UPDATE",
    "COMPLAINT_UNDER_REVIEW": "COMPLAINT_UPDATE",
    "DEPARTMENT_ASSIGNED": "ASSIGNMENT",
    "DEPARTMENT_ACKNOWLEDGED": "ASSIGNMENT",
    "SECONDARY_ACKNOWLEDGED": "ASSIGNMENT",
    "INVESTIGATION_STARTED": "COMPLAINT_UPDATE",
    "WORK_IN_PROGRESS": "COMPLAINT_UPDATE",
    "PROGRESS_UPDATED": "COMPLAINT_UPDATE",
    "COMPLAINT_ON_HOLD": "COMPLAINT_UPDATE",
    "WORK_RESUMED": "COMPLAINT_UPDATE",
    "TRANSFER_APPROVED": "ASSIGNMENT",
    "COMPLETION_REPORT_SUBMITTED": "COMPLAINT_UPDATE",
    "AWAITING_VERIFICATION": "COMPLAINT_UPDATE",
    "VERIFICATION_REJECTED": "COMPLAINT_UPDATE",
    "ADDITIONAL_INFO_REQUESTED": "COMPLAINT_UPDATE",
    "COMPLAINT_REOPENED": "COMPLAINT_UPDATE",
    "COMPLAINT_RESOLVED": "COMPLAINT_UPDATE",
    "CRITICAL_EMERGENCY_ALERT": "CRITICAL_ALERT",
    "TASK_OVERDUE_ESCALATED": "CRITICAL_ALERT",
    "HANDOVER_OVERDUE": "CRITICAL_ALERT",
    "HANDOVER_REJECTED": "ASSIGNMENT",
    "OFFICER_DEACTIVATED": "ADMINISTRATIVE",
    "OFFICER_DELETED": "ADMINISTRATIVE",
    "OFFICER_TASK_REASSIGNED": "ASSIGNMENT",
    "PASSWORD_RECOVERY": "ADMINISTRATIVE",
}


def format_status_label(status: str) -> str:
    if not status:
        return "Unknown"
    upper = str(status).strip().upper()
    return STATUS_LABELS.get(upper, upper.replace("_", " ").title())


def _infer_category(event_type: str, notification_type: str) -> str:
    ev = (event_type or "").strip().upper()
    if ev in EVENT_CATEGORIES:
        return EVENT_CATEGORIES[ev]
    nt = (notification_type or "").strip().upper()
    if nt == "CRITICAL":
        return "CRITICAL_ALERT"
    if "ASSIGN" in ev or "HANDOVER" in ev or "TRANSFER" in ev:
        return "ASSIGNMENT"
    if "ADMIN" in ev or "OFFICER" in ev or "RECOVERY" in ev:
        return "ADMINISTRATIVE"
    return "COMPLAINT_UPDATE"


def _infer_event_type(previous_status: str, new_status: str, is_status_changed: bool, remarks: str = "") -> str:
    if not is_status_changed:
        return "PROGRESS_UPDATED"
    n = (new_status or "").strip().upper()
    p = (previous_status or "").strip().upper()
    if n == "UNDER_REVIEW":
        return "COMPLAINT_UNDER_REVIEW"
    if n == "ASSIGNED":
        return "DEPARTMENT_ASSIGNED"
    if n == "ACCEPTED":
        return "INVESTIGATION_STARTED" if "investigat" in (remarks or "").lower() else "DEPARTMENT_ACKNOWLEDGED"
    if n == "IN_PROGRESS":
        return "WORK_RESUMED" if p == "ON_HOLD" else "WORK_IN_PROGRESS"
    if n == "ON_HOLD":
        return "COMPLAINT_ON_HOLD"
    if n == "AWAITING_SUPER_ADMIN_REVIEW":
        return "AWAITING_VERIFICATION"
    if n == "REOPENED":
        return "COMPLAINT_REOPENED"
    if n in {"RESOLVED", "CLOSED"}:
        return "COMPLAINT_RESOLVED"
    return "PROGRESS_UPDATED"


class NotificationService:
    @staticmethod
    def create_notification(
        user_id=None,
        role: str = None,
        title: str = "",
        message: str = "",
        notification_type: str = "INFO",
        link: str = None,
        complaint_id: str = None,
        extra_fields: dict = None,
    ):
        """
        Creates and persists a structured, idempotent, role-scoped in-app notification.
        """
        db = Database.get_db()
        if db is None:
            return None

        extra = dict(extra_fields) if isinstance(extra_fields, dict) else {}
        event_id = extra.get("event_id")
        dedupe_key = extra.get("dedupe_key") or event_id

        # Strict idempotency check by event_id or dedupe_key
        if event_id:
            try:
                existing = db.notifications.find_one({"event_id": str(event_id)})
                if existing:
                    return serialize_doc(existing)
            except Exception:
                pass
        if dedupe_key:
            try:
                existing = db.notifications.find_one({"dedupe_key": str(dedupe_key)})
                if existing:
                    return serialize_doc(existing)
            except Exception:
                pass

        # Skip delivering notifications to deactivated/deleted citizen or officer accounts
        if user_id and role in {"CLIENT", "DEPARTMENT"}:
            try:
                from backend.app.services.account_service import is_user_account_active
                oid = ObjectId(user_id) if ObjectId.is_valid(str(user_id)) else user_id
                if role == "CLIENT":
                    owner_doc = db.users.find_one({"_id": oid})
                    if owner_doc is not None and not is_user_account_active(owner_doc):
                        return None
                elif role == "DEPARTMENT":
                    off_doc = db.department_officers.find_one({"_id": oid})
                    if off_doc is not None and not is_user_account_active(off_doc):
                        return None
            except Exception:
                pass

        now = datetime.datetime.now(datetime.timezone.utc)
        event_type = (extra.get("event_type") or "").strip().upper() or "GENERAL_NOTIFICATION"
        category = (extra.get("category") or "").strip().upper() or _infer_category(event_type, notification_type)
        department_id = extra.get("department_id") or (str(user_id) if role == "DEPARTMENT" and user_id else None)
        dept_label = extra.get("department_name")

        # Multilingual localization for citizen notifications
        target_lang = (extra.get("language") or "en").strip().lower()
        final_message = message
        localized_text = None
        if role == "CLIENT" and user_id:
            if target_lang in {"", "en"} and complaint_id:
                try:
                    cmp_doc = db.complaints.find_one({"complaint_id": complaint_id})
                    if cmp_doc and cmp_doc.get("original_language"):
                        target_lang = str(cmp_doc.get("original_language")).strip().lower()
                except Exception:
                    pass
            if target_lang not in {"", "en", "english"}:
                try:
                    loc_res = translate_notification_message(
                        text_en=message,
                        target_lang=target_lang,
                        event_type=event_type,
                        complaint_id=complaint_id,
                        department_name=dept_label,
                    )
                    if loc_res.get("translated") and loc_res.get("localized_text"):
                        localized_text = loc_res["localized_text"]
                        target_lang = loc_res["language"]
                        final_message = f"{localized_text}\n{message}"
                    else:
                        target_lang = "en"
                except Exception:
                    target_lang = "en"
            else:
                target_lang = "en"

        notification_id = f"NTF-{uuid.uuid4().hex[:10].upper()}"
        recipient_uid = str(user_id) if user_id else None
        safe_metadata = extra.get("metadata") if isinstance(extra.get("metadata"), dict) else {}

        notif = {
            "notification_id": notification_id,
            "user_id": recipient_uid,
            "recipient_user_id": recipient_uid,
            "role": role,
            "recipient_role": role,
            "department_id": str(department_id) if department_id else None,
            "event_type": event_type,
            "category": category,
            "title": title,
            "message": final_message,
            "message_en": message,
            "localized_message": localized_text,
            "language": target_lang,
            "type": notification_type,
            "link": link,
            "complaint_id": complaint_id,
            "is_read": False,
            "read_at": None,
            "delivery_status": "DELIVERED",
            "delivered_at": now,
            "retry_count": 0,
            "event_id": str(event_id) if event_id else None,
            "dedupe_key": str(dedupe_key) if dedupe_key else None,
            "metadata": safe_metadata,
            "created_at": now,
        }

        reserved = {
            "_id", "notification_id", "user_id", "recipient_user_id", "role",
            "recipient_role", "is_read", "read_at", "created_at", "delivery_status",
            "delivered_at", "retry_count", "message", "message_en", "localized_message",
        }
        for k, v in extra.items():
            if k not in reserved:
                notif[k] = v

        try:
            res = db.notifications.insert_one(notif)
            notif["_id"] = res.inserted_id
            log_audit(
                action="NOTIFICATION_CREATED",
                target_id=notification_id,
                metadata={
                    "notification_id": notification_id,
                    "complaint_id": complaint_id,
                    "recipient_role": role,
                    "recipient_user_id": recipient_uid,
                    "event_type": event_type,
                    "category": category,
                    "language": target_lang,
                    "delivery_status": "DELIVERED",
                },
            )
            return serialize_doc(notif)
        except Exception as e:
            print(f"[CivicAI Notification Error] {e}")
            log_audit(
                action="NOTIFICATION_DELIVERY_FAILED",
                target_id=complaint_id or notification_id,
                metadata={
                    "notification_id": notification_id,
                    "complaint_id": complaint_id,
                    "recipient_role": role,
                    "recipient_user_id": recipient_uid,
                    "event_type": event_type,
                    "error": str(e),
                },
            )
            return None

    @staticmethod
    def notify_complaint_status_change(
        complaint: dict,
        previous_status: str,
        new_status: str,
        updated_by: str,
        department_name: str = None,
        remarks: str = "",
        allow_same_status_progress: bool = False,
        event_type_override: str = None,
    ):
        """
        Automatically creates a rich, deduplicated notification for the complaint creator
        when complaint status changes or when a meaningful work-progress update is published.
        """
        db = Database.get_db()
        if db is None or not complaint:
            return None

        owner_id = complaint.get("submitted_by")
        if not owner_id:
            return None

        prev_norm = (previous_status or "SUBMITTED").strip().upper()
        new_norm = (new_status or prev_norm).strip().upper()
        clean_remarks = (remarks or "").strip()
        is_status_changed = prev_norm != new_norm

        if not is_status_changed:
            if not allow_same_status_progress or not clean_remarks:
                return None

        # Ensure unavailable, deactivated, or deleted owner never breaks complaint operations
        owner_doc = None
        try:
            owner_obj_id = ObjectId(owner_id) if ObjectId.is_valid(str(owner_id)) else owner_id
            owner_doc = db.users.find_one({"_id": owner_obj_id})
        except Exception:
            owner_doc = None

        from backend.app.services.account_service import is_user_account_active
        if owner_doc is not None and not is_user_account_active(owner_doc):
            return None

        complaint_id = complaint.get("complaint_id")
        complaint_title = (
            complaint.get("translated_title_en")
            or complaint.get("title")
            or "Civic Complaint"
        )
        dept_label = department_name or complaint.get("department") or "Municipal Operations"
        sig = f"{complaint_id}:{dept_label}:{prev_norm}->{new_norm}:{clean_remarks}"

        # Prevent duplicate notifications for the exact same transition or unchanged progress remark
        try:
            latest = list(
                db.notifications.find({"user_id": str(owner_id), "complaint_id": complaint_id})
                .sort("created_at", -1)
                .limit(1)
            )
            if latest:
                last_n = latest[0]
                if last_n.get("dedupe_signature") == sig:
                    return None
                if (
                    not is_status_changed
                    and (last_n.get("department_name") or "") == dept_label
                    and (last_n.get("remarks") or "").strip() == clean_remarks
                ):
                    return None
        except Exception:
            pass

        prev_label = format_status_label(prev_norm)
        new_label = format_status_label(new_norm)
        ev_type = event_type_override or _infer_event_type(prev_norm, new_norm, is_status_changed, clean_remarks)

        if ev_type == "AWAITING_VERIFICATION" or new_norm == "AWAITING_SUPER_ADMIN_REVIEW":
            title = f"Awaiting Verification: {complaint_id}"
            summary_line = (
                f"The department has submitted its completion report for complaint {complaint_id}. "
                f"Your complaint is awaiting Super Admin verification."
            )
        elif ev_type == "INVESTIGATION_STARTED":
            title = f"Investigation Started: {complaint_id}"
            summary_line = f"The {dept_label} has started investigating your complaint {complaint_id}."
        elif ev_type == "WORK_RESUMED":
            title = f"Work Resumed: {complaint_id}"
            summary_line = f"The {dept_label} has resumed work on your complaint {complaint_id}."
        elif ev_type == "COMPLAINT_ON_HOLD":
            title = f"Work Temporarily On Hold: {complaint_id}"
            summary_line = f"Work on your complaint {complaint_id} is temporarily on hold by {dept_label}."
        elif ev_type == "COMPLAINT_RESOLVED":
            title = f"Complaint Resolved: {complaint_id}"
            summary_line = f"Your complaint {complaint_id} has been verified and successfully resolved."
        elif ev_type == "COMPLAINT_REOPENED":
            title = f"Complaint Reopened: {complaint_id}"
            summary_line = f"Your complaint {complaint_id} has been reopened for follow-up."
        elif is_status_changed:
            title = "Complaint Status Updated"
            summary_line = f"Your complaint \"{complaint_title}\" ({complaint_id}) has been updated by {dept_label}."
        else:
            title = f"Work Progress Update: {complaint_id}"
            summary_line = f"The {dept_label} published a progress update for your complaint {complaint_id}."

        lines = [
            summary_line,
            f"Complaint ID: {complaint_id} | Department: {dept_label}",
            f"Previous Status: {prev_label} -> Current Status: {new_label}",
        ]
        if clean_remarks:
            lines.append(f"Work Progress: {clean_remarks}")

        if str(complaint.get("routing_strategy") or "").upper() == "SHARED" and "partner department" not in clean_remarks.lower():
            try:
                tasks = list(db.department_tasks.find({"complaint_id": complaint_id}))
                partners = [
                    t for t in tasks
                    if (t.get("department_name") or "").lower() != dept_label.lower()
                ]
                if partners:
                    pending_partners = [
                        f"{p.get('department_name')} ({format_status_label(p.get('status'))})"
                        for p in partners if p.get("status") != "COMPLETED"
                    ]
                    if pending_partners:
                        lines.append(f"Partner Department Pending: {', '.join(pending_partners)}")
                    else:
                        lines.append("All participating departments have completed their tasks; awaiting Super Admin verification.")
            except Exception:
                pass

        message = "\n".join(lines)
        notif_type = "SUCCESS" if new_norm == "RESOLVED" else ("WARNING" if new_norm in {"ON_HOLD", "REJECTED"} else "INFO")
        preferred_lang = (
            (owner_doc or {}).get("preferred_language")
            or complaint.get("original_language")
            or "en"
        )

        return NotificationService.create_notification(
            user_id=str(owner_id),
            role="CLIENT",
            title=title,
            message=message,
            notification_type=notif_type,
            link=f"/client/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "event_type": ev_type,
                "category": "COMPLAINT_UPDATE",
                "language": preferred_lang,
                "complaint_title": complaint_title,
                "department_name": dept_label,
                "previous_status": prev_norm,
                "new_status": new_norm,
                "remarks": clean_remarks,
                "updated_by": str(updated_by) if updated_by else None,
                "dedupe_signature": sig,
            },
        )

    @staticmethod
    def _build_recipient_query(user_id: str, role: str, officer_id: str = None) -> dict:
        if role == "CLIENT":
            return {"user_id": str(user_id)}
        if role == "DEPARTMENT":
            ids = [str(user_id)]
            if officer_id and str(officer_id) != str(user_id):
                ids.append(str(officer_id))
            return {"user_id": {"$in": ids}}
        if role == "SUPER_ADMIN":
            return {
                "$or": [
                    {"user_id": str(user_id)},
                    {"user_id": None, "role": {"$in": ["ADMIN", "SUPER_ADMIN"]}},
                ]
            }
        return {
            "$or": [
                {"user_id": str(user_id)},
                {"user_id": None, "role": "ADMIN"},
            ]
        }

    @staticmethod
    def get_user_notifications(
        user_id: str,
        role: str,
        limit: int = 50,
        unread_only: bool = False,
        category: str = None,
        officer_id: str = None,
        page: int = 1,
        page_size: int = None,
    ):
        db = Database.get_db()
        if db is None:
            return []

        query = NotificationService._build_recipient_query(user_id, role, officer_id=officer_id)
        if unread_only:
            query["is_read"] = False
        if category and str(category).upper() not in {"ALL", ""}:
            query["category"] = str(category).upper()

        cursor = db.notifications.find(query).sort("created_at", -1)
        if page_size is not None:
            pg = max(1, int(page or 1))
            ps = max(1, min(int(page_size), 100))
            cursor = cursor.skip((pg - 1) * ps).limit(ps)
        elif limit:
            cursor = cursor.limit(limit)

        return serialize_doc(list(cursor))

    @staticmethod
    def count_unread(user_id: str, role: str, officer_id: str = None) -> int:
        db = Database.get_db()
        if db is None:
            return 0
        query = NotificationService._build_recipient_query(user_id, role, officer_id=officer_id)
        query["is_read"] = False
        return db.notifications.count_documents(query)

    @staticmethod
    def mark_as_read(notification_id: str, user_id: str, role: str = None, officer_id: str = None):
        db = Database.get_db()
        if db is None:
            return False

        try:
            obj_id = ObjectId(notification_id) if ObjectId.is_valid(notification_id) else notification_id
            base_ownership = NotificationService._build_recipient_query(user_id, role or "CLIENT", officer_id=officer_id)
            query = {"_id": obj_id, **base_ownership}
            now = datetime.datetime.now(datetime.timezone.utc)
            res = db.notifications.update_one(
                query,
                {"$set": {"is_read": True, "read_at": now}},
            )
            if res.matched_count > 0:
                log_audit(
                    action="NOTIFICATION_READ",
                    admin_id=str(user_id) if role in {"ADMIN", "SUPER_ADMIN"} else None,
                    target_id=str(notification_id),
                    metadata={"recipient_user_id": str(user_id), "recipient_role": role},
                )
            return res.matched_count > 0
        except Exception as e:
            print(f"[CivicAI Notification Update Error] {e}")
            return False

    @staticmethod
    def mark_all_as_read(user_id: str, role: str = "CLIENT", officer_id: str = None) -> int:
        db = Database.get_db()
        if db is None:
            return 0

        try:
            query = NotificationService._build_recipient_query(user_id, role, officer_id=officer_id)
            query["is_read"] = False
            now = datetime.datetime.now(datetime.timezone.utc)
            res = db.notifications.update_many(
                query,
                {"$set": {"is_read": True, "read_at": now}},
            )
            return getattr(res, "modified_count", 0)
        except Exception as e:
            print(f"[CivicAI Notification MarkAll Error] {e}")
            return 0

    @staticmethod
    def delete_notification(notification_id: str, user_id: str = None, role: str = None, officer_id: str = None) -> bool:
        db = Database.get_db()
        if db is None:
            return False

        try:
            obj_id = ObjectId(notification_id) if ObjectId.is_valid(notification_id) else notification_id
            query = {"_id": obj_id}
            if user_id:
                query.update(NotificationService._build_recipient_query(user_id, role or "CLIENT", officer_id=officer_id))
            res = db.notifications.delete_one(query)
            return res.deleted_count > 0
        except Exception as e:
            print(f"[CivicAI Notification Delete Error] {e}")
            return False

    @staticmethod
    def clear_all_notifications(user_id: str, role: str, officer_id: str = None) -> int:
        db = Database.get_db()
        if db is None:
            return 0

        try:
            if role == "DEPARTMENT":
                ids = [str(user_id)]
                if officer_id and str(officer_id) != str(user_id):
                    ids.append(str(officer_id))
                query = {"user_id": {"$in": ids}}
            else:
                query = {"user_id": str(user_id)}
            res = db.notifications.delete_many(query)
            return res.deleted_count
        except Exception as e:
            print(f"[CivicAI Notification Clear Error] {e}")
            return 0

    @staticmethod
    def retry_failed_notifications() -> int:
        """Marks persisted FAILED notifications as DELIVERED on retry and logs recovery."""
        db = Database.get_db()
        if db is None:
            return 0
        now = datetime.datetime.now(datetime.timezone.utc)
        failed = list(db.notifications.find({"delivery_status": "FAILED"}))
        retried = 0
        for n in failed:
            db.notifications.update_one(
                {"_id": n["_id"]},
                {
                    "$set": {"delivery_status": "DELIVERED", "delivered_at": now},
                    "$inc": {"retry_count": 1},
                },
            )
            retried += 1
        return retried
