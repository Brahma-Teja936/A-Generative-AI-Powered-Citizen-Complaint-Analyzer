import datetime
from bson import ObjectId
from backend.config import Config
from backend.app.extensions import Database, serialize_doc
from backend.app.utils.helpers import generate_complaint_id
from backend.app.utils.audit import log_audit
from backend.app.ai.pipeline import run_ai_complaint_pipeline
from backend.app.ai.translator import translate_to_english, detect_language, has_non_latin_script
from backend.app.ai.groq_client import GroqService
from backend.app.services.email_service import EmailService
from backend.app.services.notification_service import NotificationService
from backend.app.services.department_service import DepartmentService
from backend.app.services.task_service import DepartmentTaskService

VALID_COMPLAINT_STATUSES = {
    "SUBMITTED",
    "TRANSLATION_PROCESSING",
    "UNDER_REVIEW",
    "EMERGENCY_REVIEW",
    "ASSIGNED",
    "ACCEPTED",
    "IN_PROGRESS",
    "ON_HOLD",
    "AWAITING_SUPER_ADMIN_REVIEW",
    "AWAITING_SECONDARY_DEPARTMENT",
    "RESOLVED",
    "REJECTED",
    "REOPENED",
    "CLOSED",
}


def _classify_urgency_routing_tier(ai_report: dict):
    """
    Determines whether a complaint requires immediate automatic department routing
    for Critical or Very High urgency, while keeping High/Medium/Low in manual Super Admin review.
    Supports both explicit labels ('CRITICAL', 'VERY HIGH') and CivicAI ML urgency/priority labels.
    """
    if not isinstance(ai_report, dict):
        return None

    urgency = str(ai_report.get("urgency") or "").strip().upper()
    priority = str(ai_report.get("priority") or "").strip().upper()
    severity = str(ai_report.get("severity") or "").strip().upper()

    if (
        urgency in {"CRITICAL", "IMMEDIATE"}
        or (priority == "CRITICAL" and severity == "CRITICAL")
        or ai_report.get("is_critical_emergency") is True
    ):
        return "CRITICAL"

    if (
        urgency in {"VERY HIGH", "VERY_HIGH"}
        or (priority in {"VERY HIGH", "VERY_HIGH"} and urgency not in {"WITHIN 3 DAYS", "WITHIN 7 DAYS", "ROUTINE"})
        or (priority == "CRITICAL" and urgency == "WITHIN 24 HOURS")
    ):
        return "VERY_HIGH"

    return None


def _find_active_dept_by_name(db, dept_name: str):
    if not dept_name:
        return None
    target = str(dept_name).strip().lower()
    if target in {"", "unknown", "unassigned", "none", "null", "no secondary department"}:
        return None
    for candidate in db.departments.find({}):
        cand_name = str(candidate.get("department_name") or "").strip()
        if cand_name.lower() == target and candidate.get("active") is not False:
            return candidate
    return None


def _evaluate_auto_routing(ai_report: dict, db, trans: dict = None):
    """
    Evaluates the principal routing strategies & emergency fallback rules:
      - Critical + High/Critical Severity + 2 valid/distinct depts + independent responsibilities
        + simultaneous SHARED + primary & secondary confidence thresholds + certain translation -> AI_AUTOMATIC_SHARED (Workflow A)
      - Critical + SEQUENTIAL + valid primary + high conf + reliable translation -> AI_AUTOMATIC_SEQUENTIAL (Workflow B)
      - Critical / Very High + PRIMARY_ONLY + valid primary + high conf -> AI_AUTOMATIC
      - Critical + uncertain secondary department -> Emergency Primary Fallback + Super Admin Emergency Review (no blind 2nd dept)
      - Genuine Emergency + uncertain translation / low conf / invalid primary dept -> EMERGENCY_REVIEW fallback
      - High / Medium / Low -> SUPER_ADMIN_REVIEW (Workflow C/D/E)
    Returns a structured dict describing the routing decision.
    """
    tier = _classify_urgency_routing_tier(ai_report)
    is_emergency = bool(ai_report.get("is_critical_emergency"))

    overall_conf = float(ai_report.get("ai_confidence") or 0.0)
    per_target = ai_report.get("per_target_confidence") or {}
    primary_conf = float(
        ai_report.get(
            "primary_department_confidence",
            ai_report.get("primary_confidence_score", per_target.get("department", overall_conf)),
        )
    )
    sec_conf = float(
        ai_report.get(
            "secondary_department_confidence",
            ai_report.get("secondary_confidence_score", 0.0),
        )
        or 0.0
    )

    primary_name = str(ai_report.get("primary_department") or "").strip()
    secondary_name = str(ai_report.get("secondary_department") or "").strip()
    has_secondary = bool(ai_report.get("has_secondary_department", False)) or (
        bool(secondary_name) and secondary_name.lower() not in {"no secondary department", "no_secondary_department", "none", "null"}
    )
    rel = str(
        ai_report.get("responsibility_type")
        or ai_report.get("responsibility_relationship")
        or ("SHARED" if ai_report.get("simultaneous_work_required") else ("SEQUENTIAL" if has_secondary else "PRIMARY_ONLY"))
    ).strip().upper()
    if not has_secondary:
        rel = "PRIMARY_ONLY"

    primary_dept_doc = _find_active_dept_by_name(db, primary_name)
    secondary_dept_doc = _find_active_dept_by_name(db, secondary_name) if has_secondary else None
    distinct_secondary = bool(
        secondary_dept_doc and primary_dept_doc and str(secondary_dept_doc["_id"]) != str(primary_dept_doc["_id"])
    )

    trans_uncertain = bool(
        trans
        and (
            trans.get("translation_status") == "UNAVAILABLE"
            or trans.get("review_required") is True
            or float(trans.get("translation_confidence", 1.0)) < 0.65
        )
    )
    prim_thresh = float(getattr(Config, "SHARED_PRIMARY_CONFIDENCE_THRESHOLD", Config.AI_CONFIDENCE_THRESHOLD))
    is_low_conf = (
        bool(ai_report.get("is_low_confidence"))
        or overall_conf < Config.AI_CONFIDENCE_THRESHOLD
        or primary_conf < prim_thresh
    )

    # Normal / High / Medium / Low urgencies wait for Super Admin review (Workflow C, D, E)
    if not tier:
        if is_emergency and (trans_uncertain or is_low_conf or not primary_dept_doc):
            return {
                "auto_route": False,
                "routing_strategy": "PRIMARY_ONLY" if not has_secondary else rel,
                "routing_mode": "EMERGENCY_REVIEW",
                "assignment_strategy": "EMERGENCY_REVIEW",
                "status": "EMERGENCY_REVIEW",
                "emergency_review_required": True,
                "tier": "CRITICAL",
                "primary_dept_doc": primary_dept_doc,
                "secondary_dept_doc": secondary_dept_doc if distinct_secondary else None,
                "note": "Emergency indicators detected under uncertainty; placed in dedicated Emergency Review queue.",
            }
        return {
            "auto_route": False,
            "routing_strategy": rel,
            "routing_mode": "SUPER_ADMIN_REVIEW",
            "assignment_strategy": "PENDING_SUPER_ADMIN_REVIEW",
            "status": "SUBMITTED",
            "emergency_review_required": False,
            "tier": None,
            "primary_dept_doc": primary_dept_doc,
            "secondary_dept_doc": secondary_dept_doc if distinct_secondary else None,
            "note": "Standard urgency follows Super Admin assignment workflow.",
        }

    # Critical or Very High urgency: check safety & certainty prerequisites before auto-routing
    if is_low_conf or trans_uncertain or not primary_dept_doc:
        if not is_emergency:
            return {
                "auto_route": False,
                "routing_strategy": rel,
                "routing_mode": "SUPER_ADMIN_REVIEW",
                "assignment_strategy": "PENDING_SUPER_ADMIN_REVIEW",
                "status": "SUBMITTED",
                "emergency_review_required": False,
                "tier": None,
                "primary_dept_doc": primary_dept_doc,
                "secondary_dept_doc": secondary_dept_doc if distinct_secondary else None,
                "note": "Low-confidence non-critical complaint sent to standard Super Admin review queue.",
            }
        reason_parts = []
        if trans_uncertain:
            reason_parts.append("uncertain or failed translation")
        if is_low_conf:
            reason_parts.append("low AI prediction confidence")
        if not primary_dept_doc:
            reason_parts.append("invalid or inactive predicted primary department")
        return {
            "auto_route": False,
            "routing_strategy": rel,
            "routing_mode": "EMERGENCY_REVIEW",
            "assignment_strategy": "EMERGENCY_REVIEW",
            "status": "EMERGENCY_REVIEW",
            "emergency_review_required": True,
            "tier": tier,
            "primary_dept_doc": primary_dept_doc,
            "secondary_dept_doc": secondary_dept_doc if distinct_secondary else None,
            "note": f"Emergency Review required ({', '.join(reason_parts)}); blind auto-assignment prevented.",
        }

    # Workflow A: Critical – Automatic Shared Assignment (ALL 7 conditions must pass)
    urgency_upper = str(ai_report.get("urgency") or "").strip().upper()
    sev_upper = str(ai_report.get("severity") or "").strip().upper()
    allowed_sev = set(getattr(Config, "CRITICAL_SHARED_SEVERITY_LEVELS", ("HIGH", "CRITICAL")))
    urgency_is_critical = tier == "CRITICAL" and (urgency_upper in {"CRITICAL", "IMMEDIATE"} or ai_report.get("is_critical_emergency") is True)
    sev_meets_emergency = sev_upper in allowed_sev
    sec_conf_ok = sec_conf >= float(getattr(Config, "SHARED_SECONDARY_CONFIDENCE_THRESHOLD", 0.70))
    primary_conf_ok = primary_conf >= prim_thresh
    simultaneous_ok = (
        ai_report.get("simultaneous_work_required") is True
        if "simultaneous_work_required" in ai_report
        else (rel == "SHARED")
    )
    # Check both departments have non-empty independent responsibility explanations when provided
    p_resp_val = ai_report.get("primary_department_responsibility")
    s_resp_val = ai_report.get("secondary_department_responsibility")
    indep_resp_ok = True
    if p_resp_val is not None and not str(p_resp_val).strip():
        indep_resp_ok = False
    if s_resp_val is not None and not str(s_resp_val).strip():
        indep_resp_ok = False

    if (
        urgency_is_critical
        and sev_meets_emergency
        and distinct_secondary
        and indep_resp_ok
        and simultaneous_ok
        and primary_conf_ok
        and sec_conf_ok
        and rel == "SHARED"
    ):
        return {
            "auto_route": True,
            "routing_strategy": "SHARED",
            "routing_mode": "AI_AUTOMATIC_SHARED",
            "assignment_strategy": "AUTOMATIC_SHARED",
            "status": "ASSIGNED",
            "emergency_review_required": False,
            "tier": tier,
            "primary_dept_doc": primary_dept_doc,
            "secondary_dept_doc": secondary_dept_doc,
            "note": (
                f"Critical Automatic Shared Assignment to {primary_dept_doc.get('department_name')} and "
                f"{secondary_dept_doc.get('department_name')} ({round(overall_conf * 100, 1)}% confidence)."
            ),
        }

    # Critical Emergency Fallback when secondary department was proposed for SHARED but uncertain/invalid:
    # Initiate primary emergency response immediately without waiting, flag Emergency Review, and never blindly assign 2nd dept.
    if tier == "CRITICAL" and rel == "SHARED" and has_secondary and (not distinct_secondary or not sec_conf_ok):
        return {
            "auto_route": True,
            "routing_strategy": "PRIMARY_ONLY",
            "routing_mode": "EMERGENCY_FALLBACK",
            "assignment_strategy": "EMERGENCY_PRIMARY_FALLBACK",
            "status": "ASSIGNED",
            "emergency_review_required": True,
            "tier": tier,
            "primary_dept_doc": primary_dept_doc,
            "secondary_dept_doc": None,
            "note": (
                f"Emergency fallback: initiated immediate response with {primary_dept_doc.get('department_name')}; "
                f"secondary department uncertain or invalid, flagged for Super Admin Emergency Review."
            ),
        }

    # Workflow B: Critical – Sequential Assignment (immediate primary emergency assignment, secondary deferred)
    if tier == "CRITICAL" and rel == "SEQUENTIAL" and distinct_secondary:
        return {
            "auto_route": True,
            "routing_strategy": "SEQUENTIAL",
            "routing_mode": "AI_AUTOMATIC_SEQUENTIAL",
            "assignment_strategy": "AUTOMATIC_SEQUENTIAL",
            "status": "ASSIGNED",
            "emergency_review_required": False,
            "tier": tier,
            "primary_dept_doc": primary_dept_doc,
            "secondary_dept_doc": secondary_dept_doc,
            "note": (
                f"Critical Sequential Assignment initiated immediately for {primary_dept_doc.get('department_name')}; "
                f"{secondary_dept_doc.get('department_name')} awaits primary completion & Super Admin approval."
            ),
        }

    # Default Critical / Very High Single Primary Auto-Routing
    return {
        "auto_route": True,
        "routing_strategy": "PRIMARY_ONLY",
        "routing_mode": "AI_AUTOMATIC",
        "assignment_strategy": "AUTOMATIC_PRIMARY",
        "status": "ASSIGNED",
        "emergency_review_required": False,
        "tier": tier,
        "primary_dept_doc": primary_dept_doc,
        "secondary_dept_doc": None,
        "note": f"Automatically routed ({tier.replace('_', ' ')}) with {round(overall_conf * 100, 1)}% AI confidence.",
    }


def _make_status_history_entry(
    complaint_id: str,
    previous_status,
    new_status: str,
    updated_by: str,
    department_name: str = None,
    remarks: str = "",
    timestamp=None,
):
    return {
        "complaint_id": complaint_id,
        "previous_status": previous_status,
        "new_status": new_status,
        "updated_by": str(updated_by) if updated_by else None,
        "department": department_name,
        "remarks": (remarks or "").strip(),
        "timestamp": timestamp or datetime.datetime.now(datetime.timezone.utc),
    }


class ComplaintService:
    @staticmethod
    def create_complaint(user_id: str, data: dict, attachments: list = None) -> dict:
        """
        Creates a new LIVE citizen complaint.
        Executes language detection, AI classification (TF-IDF + XGBoost), Groq LLM enrichment,
        and duplicate detection.
        CRITICAL: Strictly sets record_type='LIVE' and is_training_data=False.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database connection unavailable")

        idempotency_key = (data.get("idempotency_key") or "").strip() or None
        if idempotency_key:
            existing_idemp = db.complaints.find_one({
                "idempotency_key": idempotency_key,
                "submitted_by": str(user_id),
                "is_training_data": False,
                "record_type": "LIVE",
            })
            if existing_idemp:
                return serialize_doc(existing_idemp)

        complaint_id = generate_complaint_id()
        raw_text = data.get("description", "").strip()
        title = data.get("title", "").strip()
        combined_text = f"{title}. {raw_text}" if title else raw_text

        # Location formatting
        try:
            raw_lat = data.get("latitude", 17.3850)
            raw_lng = data.get("longitude", 78.4867)
            lat = float(raw_lat) if str(raw_lat).strip() != "" else 17.3850
            lng = float(raw_lng) if str(raw_lng).strip() != "" else 78.4867
        except (TypeError, ValueError):
            raise ValueError("Invalid latitude or longitude format.")
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            raise ValueError("Coordinates out of valid GPS bounds.")
        location_obj = {
            "type": "Point",
            "coordinates": [lng, lat],
            "address": data.get("address", "").strip(),
            "area": data.get("area", "").strip(),
            "city": data.get("city", "Hyderabad").strip(),
            "state": data.get("state", "Telangana").strip(),
            "postal_code": data.get("postal_code", "").strip(),
            "landmark": data.get("landmark", "").strip(),
            "country": data.get("country", "India").strip()
        }

        # Run AI Pipeline
        ai_output = run_ai_complaint_pipeline(
            raw_text=raw_text,
            complaint_id=complaint_id,
            location=location_obj,
            title=title
        )

        trans = ai_output["translation"]
        ai_report = ai_output["ai_report"]

        now = datetime.datetime.now(datetime.timezone.utc)
        is_emergency = ai_report.get("is_critical_emergency", False)
        predicted_dept_name = ai_report.get("primary_department")

        routing = _evaluate_auto_routing(ai_report, db, trans=trans)
        should_auto_route = routing["auto_route"]
        routing_strategy = routing["routing_strategy"]
        routing_mode = routing["routing_mode"]
        assignment_strategy = routing.get("assignment_strategy") or routing_mode
        initial_status = routing["status"]
        emergency_review_required = routing["emergency_review_required"]
        routing_tier = routing["tier"]
        auto_dept_doc = routing["primary_dept_doc"]
        sec_dept_doc = routing["secondary_dept_doc"]
        routing_note = routing["note"]

        assigned_dept_id = str(auto_dept_doc["_id"]) if should_auto_route and auto_dept_doc else None
        is_auto_shared = should_auto_route and routing_strategy == "SHARED" and auto_dept_doc and sec_dept_doc
        sec_dept_id = str(sec_dept_doc["_id"]) if is_auto_shared else None
        planned_sec_id = str(sec_dept_doc["_id"]) if (should_auto_route and routing_strategy == "SEQUENTIAL" and sec_dept_doc) else None
        primary_dept_id_ref = str(auto_dept_doc["_id"]) if auto_dept_doc else None
        secondary_dept_id_ref = str(sec_dept_doc["_id"]) if sec_dept_doc else None

        if is_auto_shared:
            assigned_dept_name = f"{auto_dept_doc.get('department_name')} & {sec_dept_doc.get('department_name')}"
            shared_ids = [assigned_dept_id, sec_dept_id]
        else:
            assigned_dept_name = auto_dept_doc.get("department_name") if should_auto_route and auto_dept_doc else predicted_dept_name
            shared_ids = []

        timeline_entries = [
            {"event": "SUBMITTED", "timestamp": now, "actor": "CITIZEN", "notes": "Complaint filed"}
        ]
        status_history_entries = [
            _make_status_history_entry(
                complaint_id=complaint_id,
                previous_status=None,
                new_status="SUBMITTED",
                updated_by=user_id,
                department_name=predicted_dept_name,
                remarks="Complaint filed",
                timestamp=now,
            )
        ]
        assignment_history_entries = []

        if emergency_review_required:
            timeline_entries.append({
                "event": "PLACED_IN_EMERGENCY_REVIEW",
                "timestamp": now,
                "actor": "AI_SAFETY_FALLBACK",
                "notes": routing_note,
            })
            status_history_entries.append(
                _make_status_history_entry(
                    complaint_id=complaint_id,
                    previous_status="SUBMITTED",
                    new_status="EMERGENCY_REVIEW",
                    updated_by="AI_SAFETY_FALLBACK",
                    department_name=predicted_dept_name,
                    remarks=routing_note,
                    timestamp=now,
                )
            )

        if should_auto_route and auto_dept_doc:
            timeline_entries.append({
                "event": "AUTO_ASSIGNED_TO_DEPARTMENT" if not is_auto_shared else "AUTO_SHARED_ASSIGNED",
                "timestamp": now,
                "actor": "AI_AUTO_ROUTER",
                "notes": routing_note,
            })
            status_history_entries.append(
                _make_status_history_entry(
                    complaint_id=complaint_id,
                    previous_status="SUBMITTED",
                    new_status="ASSIGNED",
                    updated_by="AI_AUTO_ROUTER",
                    department_name=assigned_dept_name,
                    remarks=routing_note,
                    timestamp=now,
                )
            )
            assignment_history_entries.append({
                "complaint_id": complaint_id,
                "original_predicted_department": predicted_dept_name,
                "previous_department": None,
                "assigned_department": assigned_dept_name,
                "assigned_department_id": assigned_dept_id,
                "shared_department_ids": shared_ids,
                "routing_strategy": routing_strategy,
                "detected_urgency": ai_report.get("urgency"),
                "detected_priority": ai_report.get("priority"),
                "urgency_tier": routing_tier,
                "assignment_type": "AI_AUTOMATIC_SHARED" if is_auto_shared else "AI_AUTOMATIC",
                "assigned_by": "AI_AUTO_ROUTER",
                "admin_id": None,
                "reason": routing_note,
                "timestamp": now,
            })

        trans_metadata = {
            "source_language": trans.get("original_language", "en"),
            "english_translation": trans.get("translated_text_en"),
            "translation_timestamp": trans.get("translation_timestamp") or now.isoformat(),
            "translation_provider": trans.get("translation_provider") or trans.get("translation_source", "DIRECT"),
            "translation_confidence": trans.get("translation_confidence", 1.0),
            "is_ai_generated": bool(trans.get("is_ai_generated", trans.get("original_language", "en") != "en")),
            "review_required": bool(trans.get("review_required", False)),
            "translation_status": trans.get("translation_status", "SUCCESS"),
        }
        uncertainty_flags = {
            "translation_uncertain": bool(trans.get("review_required") or trans.get("translation_status") == "UNAVAILABLE"),
            "prediction_uncertain": bool(ai_report.get("is_low_confidence") or not auto_dept_doc),
            "raw_emergency_fallback": bool(ai_report.get("raw_emergency_detected")),
        }

        doc = {
            "complaint_id": complaint_id,
            "record_type": "LIVE",
            "is_training_data": False,
            "submitted_by": str(user_id),
            "title": title,
            "translated_title_en": trans.get("translated_title_en") or title,
            "original_text": trans.get("original_text"),
            "original_language": trans.get("original_language", "en"),
            "translated_text_en": trans.get("translated_text_en"),
            "translation_status": trans.get("translation_status"),
            "translation_source": trans.get("translation_source"),
            "translation_metadata": trans_metadata,
            "uncertainty_flags": uncertainty_flags,
            "input_method": data.get("input_method", "TEXT"),
            "incident_date": data.get("incident_date", now.strftime("%Y-%m-%d")),
            "incident_time": data.get("incident_time", now.strftime("%H:%M")),
            "attachments": attachments or [],
            "location": location_obj,
            "status": initial_status,
            "department": assigned_dept_name,
            "predicted_department": predicted_dept_name,
            "primary_department_id": primary_dept_id_ref,
            "secondary_department_id": secondary_dept_id_ref,
            "primary_confidence_score": ai_report.get("primary_department_confidence"),
            "secondary_confidence_score": ai_report.get("secondary_department_confidence"),
            "secondary_department": ai_report.get("secondary_department") or "No Secondary Department",
            "responsibility_type": routing_strategy,
            "responsibility_relationship": routing_strategy,
            "routing_strategy": routing_strategy,
            "assignment_strategy": assignment_strategy,
            "department_responsibility_explanations": {
                "primary": ai_report.get("primary_department_responsibility"),
                "secondary": ai_report.get("secondary_department_responsibility"),
            },
            "category": ai_report.get("complaint_category"),
            "subcategory": ai_report.get("subcategory"),
            "severity": ai_report.get("severity"),
            "priority": ai_report.get("priority"),
            "urgency": ai_report.get("urgency"),
            "ai_prediction": ai_report,
            "ai_classification_history": [
                {
                    "timestamp": now,
                    "source": ai_report.get("prediction_source"),
                    "model_version": ai_report.get("model_version"),
                    "classification": ai_report,
                }
            ],
            "final_admin_decision": None,
            "assigned_department_id": assigned_dept_id,
            "shared_department_ids": shared_ids,
            "assigned_department_ids": shared_ids if is_auto_shared else ([assigned_dept_id] if assigned_dept_id else []),
            "independent_task_ids": [],
            "assignment_approval": {
                "required": not should_auto_route,
                "approved": bool(should_auto_route),
                "mode": "AUTOMATIC" if should_auto_route else "MANUAL",
                "approved_at": now if should_auto_route else None,
            },
            "idempotency_key": idempotency_key,
            "planned_secondary_department_id": planned_sec_id,
            "planned_secondary_department": ai_report.get("secondary_department") if routing_strategy == "SEQUENTIAL" else None,
            "sequential_stage": "PRIMARY_ACTIVE" if (should_auto_route and routing_strategy == "SEQUENTIAL") else None,
            "assigned_by": "AI_AUTO_ROUTER" if should_auto_route else None,
            "assigned_at": now if should_auto_route else None,
            "auto_routed": bool(should_auto_route),
            "auto_routed_urgency_tier": routing_tier if should_auto_route else None,
            "auto_routing_status": "AUTO_ASSIGNED" if should_auto_route else ("EMERGENCY_REVIEW" if emergency_review_required else ("MANUAL_REVIEW_REQUIRED" if routing_tier else "MANUAL_QUEUE")),
            "auto_routing_note": routing_note,
            "routing_mode": routing_mode,
            "emergency_review_required": bool(emergency_review_required),
            "admin_assessment_status": "PENDING_ASSESSMENT" if should_auto_route else None,
            "assignment_history": assignment_history_entries,
            "emergency_status": "DETECTED" if is_emergency else None,
            "emergency_detected_at": now if is_emergency else None,
            "emergency_timeline": [
                {"event": "EMERGENCY_DETECTED_BY_AI", "timestamp": now, "actor": "AI_SYSTEM"}
            ] if is_emergency else [],
            "timeline": timeline_entries,
            "status_history": status_history_entries,
            "created_at": now,
            "updated_at": now
        }

        res = db.complaints.insert_one(doc)
        doc["_id"] = res.inserted_id

        # Notifications & Independent Tasks
        display_title = doc.get("translated_title_en") or title or "Civic Complaint"
        display_desc = doc.get("translated_text_en") or raw_text or ""
        loc_address = location_obj.get("address") or location_obj.get("area") or "GPS Coordinates Logged"

        user = db.users.find_one({"_id": ObjectId(user_id) if ObjectId.is_valid(user_id) else user_id})
        user_email = user.get("email") if user else None
        if user_email:
            EmailService.send_client_acknowledgement(doc, user_email)

        if is_auto_shared:
            shared_res = DepartmentTaskService.create_shared_tasks_with_recovery(
                complaint_doc=doc,
                primary_dept=auto_dept_doc,
                secondary_dept=sec_dept_doc,
                assigned_by="AI_AUTO_ROUTER",
                is_critical=(routing_tier == "CRITICAL"),
            )
            if shared_res.get("partial_failure"):
                # Refresh doc after partial failure state update
                doc = db.complaints.find_one({"complaint_id": complaint_id})
                # Keep primary emergency department notified so emergency response is uninterrupted
                p_email = DepartmentService.get_department_email(assigned_dept_id)
                if p_email:
                    EmailService.send_department_notification(doc, p_email)
                NotificationService.create_notification(
                    user_id=assigned_dept_id,
                    role="DEPARTMENT",
                    title=f"URGENT Emergency Assignment: {complaint_id}",
                    message=(
                        f"[CRITICAL] {display_title} | Location: {loc_address}\n"
                        f"Your department is assigned while co-shared task recovery is escalated to Super Admin."
                    ),
                    notification_type="CRITICAL",
                    link=f"/department/complaints/{complaint_id}",
                    complaint_id=complaint_id,
                )
                NotificationService.create_notification(
                    user_id=user_id,
                    role="CLIENT",
                    title="Emergency Response Initiated",
                    message=f"Emergency response for complaint {complaint_id} has been initiated immediately.",
                    notification_type="WARNING",
                    link=f"/client/complaints/{complaint_id}",
                    complaint_id=complaint_id,
                )
                return serialize_doc(doc)

            # Both tasks created atomically: record independent task IDs and notify both departments + Super Admin + Citizen
            task_ids = [
                t["task_id"]
                for t in [shared_res.get("primary_task"), shared_res.get("secondary_task")]
                if isinstance(t, dict) and t.get("task_id")
            ]
            if task_ids:
                db.complaints.update_one(
                    {"complaint_id": complaint_id},
                    {"$set": {"independent_task_ids": task_ids}},
                )
                doc["independent_task_ids"] = task_ids

            p_dept_name = auto_dept_doc.get("department_name")
            s_dept_name = sec_dept_doc.get("department_name")
            for did_str, d_doc, partner_name, t_role in [
                (assigned_dept_id, auto_dept_doc, s_dept_name, "Primary Shared Responder"),
                (sec_dept_id, sec_dept_doc, p_dept_name, "Co-Shared Responder"),
            ]:
                d_email = DepartmentService.get_department_email(did_str)
                if d_email:
                    EmailService.send_department_notification(doc, d_email, dept_id=did_str)
                NotificationService.create_notification(
                    user_id=did_str,
                    role="DEPARTMENT",
                    title=f"CRITICAL Shared Emergency Assigned: {complaint_id}",
                    message=(
                        f"Critical emergency complaint {complaint_id} has been automatically co-assigned to your department "
                        f"and {partner_name}. Begin your independent emergency response immediately.\n"
                        f"[{t_role}] {display_title} | Location: {loc_address}"
                    ),
                    notification_type="CRITICAL",
                    link=f"/department/complaints/{complaint_id}",
                    complaint_id=complaint_id,
                    extra_fields={
                        "complaint_title": display_title,
                        "department_name": d_doc.get("department_name"),
                        "partner_department": partner_name,
                        "routing_type": "AI_AUTOMATIC_SHARED",
                        "assignment_strategy": "AUTOMATIC_SHARED",
                        "location_address": loc_address,
                        "dedupe_key": f"auto_shared_dept:{complaint_id}:{did_str}",
                    },
                )

            NotificationService.create_notification(
                user_id=user_id,
                role="CLIENT",
                title="Emergency Response Initiated",
                message=(
                    f"Your emergency complaint {complaint_id} has been received and emergency response has started. "
                    f"Assigned emergency teams ({assigned_dept_name}) are coordinating action."
                ),
                notification_type="INFO",
                link=f"/client/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={"dedupe_key": f"auto_shared_client:{complaint_id}"},
            )

            NotificationService.create_notification(
                role="ADMIN",
                title=f"Critical Auto-Shared Emergency Routed: {complaint_id}",
                message=(
                    f"AI auto-routed {complaint_id} as CRITICAL SHARED emergency to {assigned_dept_name}.\n"
                    f"Two independent tasks created ({', '.join(task_ids)}). Monitoring active."
                ),
                notification_type="CRITICAL",
                link=f"/admin/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={
                    "routing_type": "AI_AUTOMATIC_SHARED",
                    "assignment_strategy": "AUTOMATIC_SHARED",
                    "dedupe_key": f"auto_shared_admin:{complaint_id}",
                },
            )

            log_audit(
                action="AI_AUTO_ROUTED_SHARED",
                target_id=complaint_id,
                new_value={
                    "shared_department_ids": shared_ids,
                    "assigned_department": assigned_dept_name,
                    "assignment_strategy": "AUTOMATIC_SHARED",
                    "independent_task_ids": task_ids,
                    "urgency": ai_report.get("urgency"),
                },
                metadata={"note": routing_note},
            )
            return serialize_doc(doc)

        if should_auto_route and assigned_dept_id:
            created_task = DepartmentTaskService.ensure_task_for_assignment(
                complaint_id=complaint_id,
                department_id=assigned_dept_id,
                department_name=assigned_dept_name,
                task_role="PRIMARY",
                routing_strategy=routing_strategy,
                assigned_by="AI_AUTO_ROUTER",
                is_critical=(routing_tier == "CRITICAL"),
                initial_status="AWAITING_ACKNOWLEDGEMENT",
            )
            if isinstance(created_task, dict) and created_task.get("task_id"):
                db.complaints.update_one(
                    {"complaint_id": complaint_id},
                    {"$set": {"independent_task_ids": [created_task["task_id"]]}},
                )
                doc["independent_task_ids"] = [created_task["task_id"]]
            routing_label = "Critical" if routing_tier == "CRITICAL" else "Very High"
            urgency_display = f"{ai_report.get('urgency') or routing_label} ({routing_label} Urgency)"

            # 1. Notify Complaint Creator
            NotificationService.create_notification(
                user_id=user_id,
                role="CLIENT",
                title=f"Urgent Complaint Routed to {assigned_dept_name}",
                message=(
                    f"Complaint {complaint_id} has been submitted and automatically routed to "
                    f"{assigned_dept_name}.\nCurrent Status: Assigned"
                ),
                notification_type="INFO",
                link=f"/client/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={
                    "complaint_title": display_title,
                    "department_name": assigned_dept_name,
                    "previous_status": "SUBMITTED",
                    "new_status": "ASSIGNED",
                    "routing_type": "AI_AUTOMATIC",
                },
            )

            # 2. Notify Assigned Department Officers (in-app + email)
            dept_email = DepartmentService.get_department_email(assigned_dept_id)
            if dept_email:
                EmailService.send_department_notification(doc, dept_email, dept_id=assigned_dept_id)

            NotificationService.create_notification(
                user_id=assigned_dept_id,
                role="DEPARTMENT",
                title=f"New {routing_label} Complaint Auto-Assigned: {complaint_id}",
                message=(
                    f"[{routing_label.upper()}{' - SEQUENTIAL STAGE 1' if routing_strategy == 'SEQUENTIAL' else ''}] {display_title}\n"
                    f"Urgency: {urgency_display} | Location: {loc_address}\n"
                    f"AI-Predicted Department: {predicted_dept_name}\n"
                    f"{display_desc[:160]}"
                ),
                notification_type="CRITICAL" if routing_tier == "CRITICAL" else "WARNING",
                link=f"/department/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={
                    "complaint_title": display_title,
                    "department_name": assigned_dept_name,
                    "predicted_department": predicted_dept_name,
                    "urgency": ai_report.get("urgency"),
                    "priority": ai_report.get("priority"),
                    "location_address": loc_address,
                    "routing_type": "AI_AUTOMATIC",
                    "routing_strategy": routing_strategy,
                },
            )

            # 3. Notify Super Admin for assessment & oversight (or Emergency Review if secondary fallback occurred)
            NotificationService.create_notification(
                role="ADMIN",
                title=(
                    f"EMERGENCY REVIEW (Primary Dispatched): {complaint_id}"
                    if emergency_review_required
                    else f"Auto-Routed Urgent Complaint: {complaint_id}"
                ),
                message=(
                    f"Urgency ({routing_label}): {display_title}\n"
                    f"AI-Predicted & Auto-Assigned Department: {assigned_dept_name}\n"
                    f"Strategy: {routing_strategy}. {routing_note}"
                ),
                notification_type="CRITICAL" if routing_tier == "CRITICAL" else "WARNING",
                link=f"/admin/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={
                    "predicted_department": predicted_dept_name,
                    "assigned_department": assigned_dept_name,
                    "urgency": ai_report.get("urgency"),
                    "priority": ai_report.get("priority"),
                    "routing_type": "AI_AUTOMATIC",
                    "routing_strategy": routing_strategy,
                    "emergency_review_required": bool(emergency_review_required),
                },
            )

            log_audit(
                action="AI_AUTO_ROUTED",
                admin_id=None,
                target_id=complaint_id,
                new_value={
                    "assigned_department_id": assigned_dept_id,
                    "assigned_department": assigned_dept_name,
                    "original_predicted_department": predicted_dept_name,
                    "routing_strategy": routing_strategy,
                    "assignment_strategy": assignment_strategy,
                    "urgency": ai_report.get("urgency"),
                    "priority": ai_report.get("priority"),
                    "urgency_tier": routing_tier,
                },
                metadata={"note": routing_note},
            )
        else:
            orig_lang = str(doc.get("original_language") or "en").strip().lower()
            lang_note = (
                f" Language processing ({orig_lang.upper()} -> EN) completed."
                if orig_lang and orig_lang != "en" and doc.get("translation_status") == "SUCCESS"
                else ""
            )
            NotificationService.create_notification(
                user_id=user_id,
                role="CLIENT",
                title="Emergency Response Alert Logged" if emergency_review_required else "Complaint Filed Successfully",
                message=(
                    f"Urgent complaint {complaint_id} has been logged for immediate emergency review and dispatch.{lang_note}"
                    if emergency_review_required
                    else f"Complaint {complaint_id} has been submitted successfully and is under AI analysis.{lang_note}"
                ),
                notification_type="WARNING" if emergency_review_required else "INFO",
                link=f"/client/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={
                    "event_type": "COMPLAINT_SUBMITTED",
                    "category": "COMPLAINT_UPDATE",
                    "language": orig_lang or "en",
                    "complaint_title": display_title,
                    "event_id": f"submitted_{complaint_id}",
                },
            )

            review_tag = " [EMERGENCY REVIEW REQUIRED]" if emergency_review_required else (" [Manual Review Needed]" if routing_tier else "")
            NotificationService.create_notification(
                role="ADMIN",
                title=f"{'EMERGENCY REVIEW' if emergency_review_required else 'New Complaint'}: {complaint_id}{review_tag}",
                message=(
                    f"{'🚨 EMERGENCY: ' if is_emergency else ''}{display_title} "
                    f"({predicted_dept_name or 'Needs Classification'}) - {routing_note}"
                ),
                notification_type="CRITICAL" if (is_emergency or emergency_review_required) else ("WARNING" if routing_tier else "INFO"),
                link=f"/admin/complaints/{complaint_id}",
                complaint_id=complaint_id
            )
            if emergency_review_required and auto_dept_doc:
                # Notify predicted emergency unit as an immediate standby alert without premature blind shared routing
                NotificationService.create_notification(
                    user_id=str(auto_dept_doc["_id"]),
                    role="DEPARTMENT",
                    title=f"Emergency Standby Alert (Admin Review Active): {complaint_id}",
                    message=(
                        f"Uncertain multilingual/low-confidence emergency flagged for {auto_dept_doc.get('department_name')}: "
                        f"{display_title[:120]}. Super Admin emergency review initiated."
                    ),
                    notification_type="CRITICAL",
                    link="/department/dashboard",
                    complaint_id=complaint_id,
                )

        return serialize_doc(doc)

    @staticmethod
    def ensure_english_translation(complaint: dict, db=None, force: bool = False) -> dict:
        """
        Ensures non-English complaint text/title have a valid English translation.
        Automatically backfills existing records whose previous translation was UNAVAILABLE/untranslated.
        """
        if not complaint:
            return complaint

        orig_text = (complaint.get("original_text") or "").strip()
        orig_title = (complaint.get("title") or "").strip()
        cur_en = (complaint.get("translated_text_en") or "").strip()
        cur_title_en = (complaint.get("translated_title_en") or "").strip()
        cur_lang = complaint.get("original_language") or "en"
        cur_status = complaint.get("translation_status")

        needs_text_trans = force or (
            orig_text and (
                cur_status != "SUCCESS"
                or not cur_en
                or has_non_latin_script(cur_en)
                or (cur_lang != "en" and cur_en == orig_text)
                or (detect_language(orig_text) != "en" and cur_en == orig_text)
            )
        )
        needs_title_trans = force or (
            orig_title and (
                not cur_title_en
                or has_non_latin_script(cur_title_en)
                or (detect_language(orig_title) != "en" and cur_title_en == orig_title)
            )
        )

        if not needs_text_trans and not needs_title_trans:
            return complaint

        updates = {}
        if needs_text_trans and orig_text:
            trans = translate_to_english(orig_text, GroqService.call_text)
            complaint["original_language"] = trans.get("original_language", cur_lang)
            complaint["translated_text_en"] = trans.get("translated_text_en") or orig_text
            complaint["translation_status"] = trans.get("translation_status")
            complaint["translation_source"] = trans.get("translation_source")
            updates.update({
                "original_language": complaint["original_language"],
                "translated_text_en": complaint["translated_text_en"],
                "translation_status": complaint["translation_status"],
                "translation_source": complaint["translation_source"],
            })

        if needs_title_trans and orig_title:
            t_trans = translate_to_english(orig_title, GroqService.call_text)
            complaint["translated_title_en"] = t_trans.get("translated_text_en") or orig_title
            updates["translated_title_en"] = complaint["translated_title_en"]
            if complaint.get("original_language") == "en" and t_trans.get("original_language") != "en":
                complaint["original_language"] = t_trans["original_language"]
                updates["original_language"] = complaint["original_language"]

        if updates and db is not None and complaint.get("complaint_id"):
            try:
                db.complaints.update_one(
                    {"complaint_id": complaint["complaint_id"]},
                    {"$set": updates}
                )
            except Exception as e:
                print(f"[CivicAI Translation Backfill Warning] {e}")

        return complaint

    @staticmethod
    def retranslate_complaint(complaint_id: str) -> dict:
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")
        complaint = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not complaint:
            raise ValueError("Live complaint not found")
        ComplaintService.ensure_english_translation(complaint, db=db, force=True)
        return serialize_doc(complaint)

    @staticmethod
    def get_complaints(filter_query: dict = None, page: int = 1, page_size: int = 20, sort_by: str = "created_at"):
        """
        Retrieves live complaints with strict training data exclusion.
        """
        db = Database.get_db()
        if db is None:
            return {"items": [], "total": 0, "page": page, "pages": 0}

        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 20), 100))

        # ALWAYS enforce live and non-training constraints
        q = {"is_training_data": False, "record_type": "LIVE"}
        if filter_query:
            q.update(filter_query)

        skip = (page - 1) * page_size
        total = db.complaints.count_documents(q)
        cursor = db.complaints.find(q).sort(sort_by, -1).skip(skip).limit(page_size)
        items = [serialize_doc(ComplaintService.ensure_english_translation(c, db=db)) for c in cursor]

        pages = (total + page_size - 1) // page_size
        return {
            "items": items,
            "total": total,
            "page": page,
            "pages": pages,
            "page_size": page_size
        }

    @staticmethod
    def get_complaint_by_id(complaint_id: str, viewer_role: str = "ADMIN", viewer_user_id: str = None):
        """
        Retrieves a single complaint with strict training data exclusion and role authorization.
        """
        db = Database.get_db()
        if db is None:
            return None

        query = {
            "complaint_id": complaint_id,
            "is_training_data": False,
            "record_type": "LIVE"
        }

        # CLIENT isolation: Only access own complaint
        if viewer_role == "CLIENT" and viewer_user_id:
            query["submitted_by"] = str(viewer_user_id)

        complaint = db.complaints.find_one(query)
        if not complaint:
            return None

        # DEPARTMENT isolation: currently responsible dept, active co-shared participant,
        # or proposed receiving dept with active pending handover (checked cleanly across PyMongo & MockDB)
        if viewer_role == "DEPARTMENT" and viewer_user_id:
            did = str(viewer_user_id)
            shared_list = [str(x) for x in (complaint.get("shared_department_ids") or [])]
            pending_ho = complaint.get("pending_handover") if isinstance(complaint.get("pending_handover"), dict) else {}
            is_pending_recv = (
                str(pending_ho.get("receiving_department_id") or "") == did
                and complaint.get("handover_status") in {"Transfer Pending Acknowledgement", "Acknowledgement Overdue"}
            )
            if str(complaint.get("assigned_department_id") or "") != did and did not in shared_list and not is_pending_recv:
                return None

        ComplaintService.ensure_english_translation(complaint, db=db)
        result = serialize_doc(complaint)
        result["tasks"] = DepartmentTaskService.sanitize_tasks_for_viewer(
            complaint_id, viewer_role=viewer_role, viewer_dept_id=viewer_user_id
        )

        if viewer_role == "DEPARTMENT" and viewer_user_id:
            did = str(viewer_user_id)
            shared_ids = [str(x) for x in (result.get("shared_department_ids") or [])]
            if str(result.get("assigned_department_id") or "") == did:
                result["handover_viewer_role"] = "RESPONSIBLE"
            elif did in shared_ids or any(str(t.get("department_id")) == did for t in result["tasks"]):
                result["handover_viewer_role"] = "SHARED_PARTICIPANT"
            else:
                result["handover_viewer_role"] = "RECEIVING_PENDING"

        # Sanitize internal AI reasoning / admin notes if citizen is viewing
        if viewer_role == "CLIENT":
            if "ai_prediction" in result and isinstance(result["ai_prediction"], dict):
                # Only expose user-friendly public fields
                result["ai_prediction"] = {
                    "category": result["ai_prediction"].get("complaint_category"),
                    "primary_department": result["ai_prediction"].get("primary_department"),
                    "summary": result["ai_prediction"].get("ai_summary"),
                    "response_time": result["ai_prediction"].get("recommended_response_time")
                }

        return result

    @staticmethod
    def admin_review_decision(complaint_id: str, decision_data: dict, admin_id: str):
        """
        Admin reviews complaint: accepts AI recommendations or overrides.
        Stores ai_prediction and final_admin_decision separately without overwriting.
        Logs corrections into model_corrections collection if modified.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        complaint = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not complaint:
            raise ValueError("Live complaint not found")

        previous_status = complaint.get("status", "SUBMITTED")
        now = datetime.datetime.now(datetime.timezone.utc)
        is_override = not decision_data.get("accepted_ai", True)
        already_in_dept_pipeline = bool(complaint.get("assigned_department_id")) and previous_status in {
            "ASSIGNED", "ACCEPTED", "IN_PROGRESS", "ON_HOLD"
        }
        next_status = previous_status if already_in_dept_pipeline else "UNDER_REVIEW"

        final_decision = {
            "accepted_ai": not is_override,
            "category": decision_data.get("category", complaint.get("category")),
            "subcategory": decision_data.get("subcategory", complaint.get("subcategory")),
            "department": decision_data.get("department", complaint.get("department")),
            "secondary_department": decision_data.get("secondary_department"),
            "severity": decision_data.get("severity", complaint.get("severity")),
            "priority": decision_data.get("priority", complaint.get("priority")),
            "urgency": decision_data.get("urgency", complaint.get("urgency")),
            "safety_risk": decision_data.get("safety_risk"),
            "public_impact": decision_data.get("public_impact"),
            "response_time": decision_data.get("response_time"),
            "admin_notes": decision_data.get("admin_notes", ""),
            "override_reason": decision_data.get("override_reason") if is_override else None,
            "overridden_by": admin_id if is_override else None,
            "overridden_at": now if is_override else None
        }

        update_fields = {
            "final_admin_decision": final_decision,
            "status": next_status,
            "category": final_decision["category"],
            "subcategory": final_decision["subcategory"],
            "department": complaint.get("department") if already_in_dept_pipeline else final_decision["department"],
            "severity": final_decision["severity"],
            "priority": final_decision["priority"],
            "urgency": final_decision["urgency"],
            "admin_assessment_status": "OVERRIDDEN" if is_override else "CONFIRMED",
            "assessed_by": admin_id,
            "assessed_at": now,
            "updated_at": now
        }

        # Check if severity or urgency was overridden to/from CRITICAL
        if final_decision["severity"] == "CRITICAL" or final_decision["urgency"] == "IMMEDIATE":
            if not complaint.get("emergency_status"):
                update_fields["emergency_status"] = "ADMIN_REVIEW"

        review_notes = "Accepted AI recommendations" if not is_override else f"Overrode AI: {final_decision.get('override_reason')}"
        push_payload = {
            "timeline": {
                "event": "ADMIN_REVIEWED",
                "timestamp": now,
                "actor": admin_id,
                "notes": review_notes,
            }
        }
        if not already_in_dept_pipeline and previous_status != "UNDER_REVIEW":
            push_payload["status_history"] = _make_status_history_entry(
                complaint_id=complaint_id,
                previous_status=previous_status,
                new_status="UNDER_REVIEW",
                updated_by=admin_id,
                department_name=final_decision.get("department"),
                remarks=final_decision.get("admin_notes") or review_notes,
                timestamp=now,
            )

        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": update_fields,
                "$push": push_payload,
            }
        )

        # If overridden, log to model_corrections collection for ML drift audit
        if is_override:
            db.model_corrections.insert_one({
                "complaint_id": complaint_id,
                "ai_prediction": complaint.get("ai_prediction"),
                "admin_correction": final_decision,
                "override_reason": final_decision.get("override_reason"),
                "overridden_by": admin_id,
                "created_at": now
            })

        log_audit(
            action="COMPLAINT_REVIEWED",
            admin_id=admin_id,
            target_id=complaint_id,
            old_value={"severity": complaint.get("severity"), "department": complaint.get("department")},
            new_value=final_decision
        )

        # If Super Admin overrode the department on an already auto-routed complaint, automatically reassign it cleanly
        target_dept_name = (final_decision.get("department") or "").strip()
        if (
            is_override
            and already_in_dept_pipeline
            and target_dept_name
            and target_dept_name.lower() != str(complaint.get("department") or "").strip().lower()
        ):
            for candidate in db.departments.find({}):
                if str(candidate.get("department_name") or "").strip().lower() == target_dept_name.lower() and candidate.get("active") is not False:
                    return ComplaintService.assign_department(
                        complaint_id=complaint_id,
                        department_id=str(candidate["_id"]),
                        admin_id=admin_id,
                        reason=final_decision.get("override_reason") or "Department corrected during Super Admin assessment.",
                    )

        updated = db.complaints.find_one({"complaint_id": complaint_id})
        if updated and not already_in_dept_pipeline and previous_status != "UNDER_REVIEW":
            NotificationService.notify_complaint_status_change(
                complaint=updated,
                previous_status=previous_status,
                new_status="UNDER_REVIEW",
                updated_by=admin_id,
                department_name=final_decision.get("department"),
                remarks=final_decision.get("admin_notes") or review_notes,
            )
        return serialize_doc(updated)

    @staticmethod
    def assign_department(complaint_id: str, department_id: str, admin_id: str, reason: str = ""):
        """
        Assigns or reassigns complaint to a verified department.
        Preserves AI prediction history, records assignment_history, dispatches notification & dynamic email.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        dept = DepartmentService.get_department_by_id(department_id)
        if not dept:
            raise ValueError("Invalid department ID")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not existing:
            raise ValueError("Live complaint not found")

        now = datetime.datetime.now(datetime.timezone.utc)
        target_dept_name = dept.get("department_name")
        prev_dept_id = str(existing.get("assigned_department_id") or "")
        prev_dept_name = existing.get("department")
        previous_status = existing.get("status", "SUBMITTED")
        clean_reason = (reason or "").strip()
        original_pred_dept = (
            existing.get("predicted_department")
            or (existing.get("ai_prediction") or {}).get("primary_department")
            or prev_dept_name
        )

        # Idempotent assessment confirmation when already assigned to the same department
        if prev_dept_id and prev_dept_id == str(department_id):
            confirm_note = clean_reason or f"Assignment to {target_dept_name} assessed and confirmed."
            db.complaints.update_one(
                {"complaint_id": complaint_id, "is_training_data": False},
                {
                    "$set": {
                        "admin_assessment_status": "CONFIRMED",
                        "assessed_by": admin_id,
                        "assessed_at": now,
                        "updated_at": now,
                    },
                    "$push": {
                        "timeline": {
                            "event": "ASSIGNMENT_CONFIRMED",
                            "timestamp": now,
                            "actor": admin_id,
                            "notes": confirm_note,
                        }
                    },
                },
            )
            log_audit(
                action="DEPARTMENT_ASSIGNMENT_CONFIRMED",
                admin_id=admin_id,
                target_id=complaint_id,
                new_value={"department_id": str(department_id), "department_name": target_dept_name, "reason": confirm_note},
            )
            confirmed = db.complaints.find_one({"complaint_id": complaint_id})
            return serialize_doc(confirmed)

        is_reassignment = bool(prev_dept_id)
        assignment_type = "SUPER_ADMIN_REASSIGNMENT" if is_reassignment else "SUPER_ADMIN_MANUAL"
        routing_mode = "SUPER_ADMIN_REASSIGNED" if is_reassignment else "SUPER_ADMIN_MANUAL"
        assign_note = (
            f"Reassigned from {prev_dept_name} to {target_dept_name}"
            + (f" ({clean_reason})" if clean_reason else "")
            if is_reassignment
            else f"Assigned to {target_dept_name}"
        )

        assignment_entry = {
            "complaint_id": complaint_id,
            "original_predicted_department": original_pred_dept,
            "previous_department": prev_dept_name if is_reassignment else None,
            "assigned_department": target_dept_name,
            "assigned_department_id": str(department_id),
            "detected_urgency": existing.get("urgency"),
            "detected_priority": existing.get("priority"),
            "assignment_type": assignment_type,
            "assigned_by": admin_id,
            "admin_id": admin_id,
            "reason": clean_reason or assign_note,
            "timestamp": now,
        }

        existing_ho_status = existing.get("handover_status")
        existing_pending = existing.get("pending_handover") if isinstance(existing.get("pending_handover"), dict) else None
        had_active_or_rejected_ho = existing_ho_status in {
            "Transfer Pending Acknowledgement",
            "Acknowledgement Overdue",
            "Reassignment Required",
            "Acceptance Rejected",
        }

        set_fields = {
            "assigned_department_id": str(department_id),
            "department": target_dept_name,
            "assigned_by": admin_id,
            "assigned_at": now,
            "status": "ASSIGNED",
            "routing_mode": routing_mode,
            "admin_assessment_status": "REASSIGNED" if is_reassignment else "CONFIRMED",
            "assessed_by": admin_id,
            "assessed_at": now,
            "updated_at": now,
        }

        updated_ho_history = list(existing.get("handover_history") or [])
        prev_hist_ids = list(existing.get("previous_responsible_department_ids") or [])

        if had_active_or_rejected_ho:
            if prev_dept_id and prev_dept_id not in prev_hist_ids:
                prev_hist_ids.append(prev_dept_id)
            ho_id = (existing_pending or {}).get("handover_id") or f"HO-SA-{complaint_id}"
            updated_ho_history.append({
                "handover_id": ho_id,
                "complaint_id": complaint_id,
                "event": "SUPER_ADMIN_INTERVENTION",
                "handover_status": "Transfer Completed",
                "original_department_id": prev_dept_id or None,
                "original_department": prev_dept_name,
                "proposed_receiving_department_id": str(department_id),
                "proposed_receiving_department": target_dept_name,
                "initiated_by": (existing_pending or {}).get("initiated_by"),
                "reason": (existing_pending or {}).get("reason"),
                "notification_timestamp": (existing_pending or {}).get("notification_timestamp"),
                "acknowledged_at": now,
                "acknowledged_by": admin_id,
                "rejection_reason": (existing.get("last_handover_rejection") or {}).get("reason"),
                "escalation_timestamp": (existing_pending or {}).get("escalated_at"),
                "transfer_completed_at": now,
                "super_admin_intervention": f"Super Admin {admin_id} reassigned to {target_dept_name}: {clean_reason or assign_note}",
                "timestamp": now,
            })
            set_fields.update({
                "handover_status": "Transfer Completed",
                "pending_handover": None,
                "critical_responsibility_retained_by": None,
                "last_transfer_completed_at": now,
                "previous_responsible_department_ids": prev_hist_ids,
                "handover_history": updated_ho_history,
            })

        res = db.complaints.update_one(
            {"complaint_id": complaint_id, "is_training_data": False},
            {
                "$set": set_fields,
                "$push": {
                    "timeline": {
                        "event": "REASSIGNED_TO_DEPARTMENT" if is_reassignment else "ASSIGNED_TO_DEPARTMENT",
                        "timestamp": now,
                        "actor": admin_id,
                        "notes": assign_note
                    },
                    "status_history": _make_status_history_entry(
                        complaint_id=complaint_id,
                        previous_status=previous_status,
                        new_status="ASSIGNED",
                        updated_by=admin_id,
                        department_name=target_dept_name,
                        remarks=assign_note,
                        timestamp=now,
                    ),
                    "assignment_history": assignment_entry,
                }
            }
        )
        if res.matched_count == 0:
            raise ValueError("Live complaint not found")

        complaint = db.complaints.find_one({"complaint_id": complaint_id})
        ComplaintService.ensure_english_translation(complaint, db=db)

        if is_reassignment and prev_dept_id and prev_dept_id != str(department_id):
            db.department_tasks.update_many(
                {"complaint_id": complaint_id, "department_id": prev_dept_id},
                {"$set": {"status": "TRANSFERRED", "updated_at": now}},
            )

        is_crit = str(complaint.get("severity") or "").upper() == "CRITICAL" or str(complaint.get("urgency") or "").upper() in {"CRITICAL", "IMMEDIATE"}
        created_task = DepartmentTaskService.ensure_task_for_assignment(
            complaint_id=complaint_id,
            department_id=str(department_id),
            department_name=target_dept_name,
            task_role="PRIMARY",
            routing_strategy="PRIMARY_ONLY",
            assigned_by=admin_id,
            is_critical=is_crit,
            initial_status="AWAITING_ACKNOWLEDGEMENT",
        )
        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {"$set": {
                "assigned_department_ids": [str(department_id)],
                "shared_department_ids": [],
                "primary_department_id": str(department_id),
                "secondary_department_id": None,
                "responsibility_type": "PRIMARY_ONLY",
                "responsibility_relationship": "PRIMARY_ONLY",
                "routing_strategy": "PRIMARY_ONLY",
                "assignment_strategy": assignment_type,
                "independent_task_ids": [created_task["task_id"]] if isinstance(created_task, dict) and created_task.get("task_id") else [],
                "assignment_approval": {
                    "required": True,
                    "approved": True,
                    "mode": "MANUAL",
                    "approved_by": admin_id,
                    "approved_at": now,
                },
                "emergency_review_required": False,
                "requires_admin_reassignment": False,
            }},
        )
        complaint = db.complaints.find_one({"complaint_id": complaint_id})

        if had_active_or_rejected_ho and prev_dept_id and prev_dept_id != str(department_id):
            NotificationService.create_notification(
                user_id=prev_dept_id,
                role="DEPARTMENT",
                title=f"Super Admin Reassigned Critical Complaint: {complaint_id}",
                message=(
                    f"Super Admin transferred {complaint_id} from {prev_dept_name} to {target_dept_name} "
                    f"(Transfer Completed). Reason: {clean_reason or assign_note}"
                ),
                notification_type="INFO",
                link=f"/department/all-complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={"handover_status": "Transfer Completed", "receiving_department": target_dept_name},
            )

        display_title = complaint.get("translated_title_en") or complaint.get("title") or ""
        display_desc = complaint.get("translated_text_en") or complaint.get("original_text") or ""
        loc_addr = (complaint.get("location") or {}).get("address") or "GPS Coordinates Logged"

        # Dynamic email retrieval directly from MongoDB for newly assigned department
        dept_email = DepartmentService.get_department_email(department_id)
        if dept_email:
            EmailService.send_department_notification(complaint, dept_email, dept_id=str(department_id))

        # In-app notification to newly assigned department
        NotificationService.create_notification(
            user_id=department_id,
            role="DEPARTMENT",
            title=f"{'Reassigned Complaint' if is_reassignment else 'New Task Assigned'}: {complaint_id}",
            message=(
                f"{display_title} — Urgency: {complaint.get('urgency') or 'Standard'} | "
                f"Location: {loc_addr}\n{display_desc[:160]}"
            ),
            notification_type="WARNING" if is_reassignment else "INFO",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "complaint_title": display_title,
                "department_name": target_dept_name,
                "predicted_department": original_pred_dept,
                "urgency": complaint.get("urgency"),
                "priority": complaint.get("priority"),
                "location_address": loc_addr,
                "routing_type": assignment_type,
            },
        )

        # Notify Citizen about Assignment / Reassignment
        NotificationService.notify_complaint_status_change(
            complaint=complaint,
            previous_status=previous_status,
            new_status="ASSIGNED",
            updated_by=admin_id,
            department_name=target_dept_name,
            remarks=assign_note,
            allow_same_status_progress=is_reassignment,
        )

        log_audit(
            action="DEPARTMENT_REASSIGNED" if is_reassignment else "DEPARTMENT_ASSIGNED",
            admin_id=admin_id,
            target_id=complaint_id,
            old_value={
                "department_id": prev_dept_id or None,
                "department_name": prev_dept_name,
                "original_predicted_department": original_pred_dept,
            },
            new_value={
                "department_id": str(department_id),
                "department_name": target_dept_name,
                "reason": clean_reason or assign_note,
                "assignment_type": assignment_type,
            }
        )

        return serialize_doc(complaint)

    @staticmethod
    def assign_shared_departments(
        complaint_id: str,
        primary_dept_id: str,
        secondary_dept_id: str,
        admin_id: str,
        reason: str = "",
    ):
        """
        Workflow C / Super Admin Shared Assignment: Assigns a complaint to BOTH distinct
        departments simultaneously, creating two independent task records under the same complaint_id.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        if not primary_dept_id or not secondary_dept_id or str(primary_dept_id) == str(secondary_dept_id):
            raise ValueError("Shared assignment requires two distinct active departments.")

        p_dept = DepartmentService.get_department_by_id(primary_dept_id)
        s_dept = DepartmentService.get_department_by_id(secondary_dept_id)
        if not p_dept or p_dept.get("active") is False or not s_dept or s_dept.get("active") is False:
            raise ValueError("Both selected departments must be valid and active.")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not existing:
            raise ValueError("Live complaint not found.")

        now = datetime.datetime.now(datetime.timezone.utc)
        p_id = str(p_dept.get("id") or p_dept.get("_id"))
        s_id = str(s_dept.get("id") or s_dept.get("_id"))
        p_name = p_dept.get("department_name")
        s_name = s_dept.get("department_name")
        combined_name = f"{p_name} & {s_name}"
        previous_status = existing.get("status", "SUBMITTED")
        clean_reason = (reason or "").strip() or f"Shared simultaneous assignment to {combined_name}"
        is_crit = str(existing.get("severity") or "").upper() == "CRITICAL" or str(existing.get("urgency") or "").upper() in {"CRITICAL", "IMMEDIATE"}

        # Ensure DB docs have '_id' for create_shared_tasks_with_recovery
        p_doc = {"_id": p_id, "department_name": p_name}
        s_doc = {"_id": s_id, "department_name": s_name}
        # Mark any previous unrelated department tasks as TRANSFERRED before creating the shared pair
        db.department_tasks.update_many(
            {"complaint_id": complaint_id, "department_id": {"$nin": [p_id, s_id]}},
            {"$set": {"status": "TRANSFERRED", "updated_at": now}},
        )
        shared_res = DepartmentTaskService.create_shared_tasks_with_recovery(
            complaint_doc=existing,
            primary_dept=p_doc,
            secondary_dept=s_doc,
            assigned_by=admin_id,
            is_critical=is_crit,
        )
        if shared_res.get("partial_failure"):
            raise RuntimeError(f"Partial shared assignment failure: {shared_res.get('error')}")

        task_ids = [
            t["task_id"]
            for t in [shared_res.get("primary_task"), shared_res.get("secondary_task")]
            if isinstance(t, dict) and t.get("task_id")
        ]

        assignment_entry = {
            "complaint_id": complaint_id,
            "original_predicted_department": existing.get("predicted_department"),
            "previous_department": existing.get("department"),
            "assigned_department": combined_name,
            "assigned_department_id": p_id,
            "shared_department_ids": [p_id, s_id],
            "routing_strategy": "SHARED",
            "detected_urgency": existing.get("urgency"),
            "detected_priority": existing.get("priority"),
            "assignment_type": "SUPER_ADMIN_SHARED",
            "assigned_by": admin_id,
            "admin_id": admin_id,
            "reason": clean_reason,
            "timestamp": now,
        }

        db.complaints.update_one(
            {"complaint_id": complaint_id, "is_training_data": False},
            {
                "$set": {
                    "assigned_department_id": p_id,
                    "primary_department_id": p_id,
                    "secondary_department_id": s_id,
                    "shared_department_ids": [p_id, s_id],
                    "assigned_department_ids": [p_id, s_id],
                    "independent_task_ids": task_ids,
                    "department": combined_name,
                    "secondary_department": s_name,
                    "responsibility_type": "SHARED",
                    "responsibility_relationship": "SHARED",
                    "routing_strategy": "SHARED",
                    "routing_mode": "SUPER_ADMIN_SHARED",
                    "assignment_strategy": "SUPER_ADMIN_SHARED",
                    "assignment_approval": {
                        "required": True,
                        "approved": True,
                        "mode": "MANUAL",
                        "approved_by": admin_id,
                        "approved_at": now,
                    },
                    "status": "ASSIGNED",
                    "assigned_by": admin_id,
                    "assigned_at": now,
                    "emergency_review_required": False,
                    "requires_admin_reassignment": False,
                    "all_shared_tasks_completed": False,
                    "admin_assessment_status": "CONFIRMED",
                    "assessed_by": admin_id,
                    "assessed_at": now,
                    "updated_at": now,
                },
                "$push": {
                    "timeline": {
                        "event": "SHARED_ASSIGNED_TO_DEPARTMENTS",
                        "timestamp": now,
                        "actor": admin_id,
                        "notes": clean_reason,
                    },
                    "status_history": _make_status_history_entry(
                        complaint_id=complaint_id,
                        previous_status=previous_status,
                        new_status="ASSIGNED",
                        updated_by=admin_id,
                        department_name=combined_name,
                        remarks=clean_reason,
                        timestamp=now,
                    ),
                    "assignment_history": assignment_entry,
                },
            },
        )

        complaint = db.complaints.find_one({"complaint_id": complaint_id})
        ComplaintService.ensure_english_translation(complaint, db=db)
        display_title = complaint.get("translated_title_en") or complaint.get("title") or ""
        loc_addr = (complaint.get("location") or {}).get("address") or "GPS Coordinates Logged"

        for did_str, d_name, partner_name in [(p_id, p_name, s_name), (s_id, s_name, p_name)]:
            d_email = DepartmentService.get_department_email(did_str)
            if d_email:
                EmailService.send_department_notification(complaint, d_email, dept_id=did_str)
            NotificationService.create_notification(
                user_id=did_str,
                role="DEPARTMENT",
                title=f"Shared Complaint Assigned: {complaint_id}",
                message=(
                    f"{display_title} — Shared with {partner_name} ({combined_name}) | Urgency: {complaint.get('urgency') or 'Standard'} | "
                    f"Location: {loc_addr}\nExplicit acknowledgement required."
                ),
                notification_type="WARNING" if not is_crit else "CRITICAL",
                link=f"/department/complaints/{complaint_id}",
                complaint_id=complaint_id,
                extra_fields={
                    "complaint_title": display_title,
                    "department_name": d_name,
                    "partner_department": partner_name,
                    "routing_type": "SUPER_ADMIN_SHARED",
                    "assignment_strategy": "SUPER_ADMIN_SHARED",
                },
            )

        NotificationService.notify_complaint_status_change(
            complaint=complaint,
            previous_status=previous_status,
            new_status="ASSIGNED",
            updated_by=admin_id,
            department_name=combined_name,
            remarks=f"Assigned simultaneously to {combined_name} for coordinated resolution.",
            allow_same_status_progress=True,
        )

        log_audit(
            action="DEPARTMENT_SHARED_ASSIGNED",
            admin_id=admin_id,
            target_id=complaint_id,
            new_value={"shared_department_ids": [p_id, s_id], "departments": combined_name, "reason": clean_reason},
        )
        return serialize_doc(complaint)

    @staticmethod
    def assign_sequential_departments(
        complaint_id: str,
        primary_dept_id: str,
        secondary_dept_id: str,
        admin_id: str,
        reason: str = "",
    ):
        """
        Assigns a complaint using SEQUENTIAL strategy: Primary department receives immediate active
        task; Secondary remains planned/inactive until Primary completes and Super Admin approves transfer.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        if not primary_dept_id or not secondary_dept_id or str(primary_dept_id) == str(secondary_dept_id):
            raise ValueError("Sequential assignment requires two distinct active departments.")

        p_dept = DepartmentService.get_department_by_id(primary_dept_id)
        s_dept = DepartmentService.get_department_by_id(secondary_dept_id)
        if not p_dept or p_dept.get("active") is False or not s_dept or s_dept.get("active") is False:
            raise ValueError("Both selected departments must be active.")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not existing:
            raise ValueError("Live complaint not found.")

        now = datetime.datetime.now(datetime.timezone.utc)
        p_id = str(p_dept.get("id") or p_dept.get("_id"))
        s_id = str(s_dept.get("id") or s_dept.get("_id"))
        p_name = p_dept.get("department_name")
        s_name = s_dept.get("department_name")
        previous_status = existing.get("status", "SUBMITTED")
        clean_reason = (reason or "").strip() or f"Sequential Stage 1 assigned to {p_name} (Stage 2 planned: {s_name})"
        is_crit = str(existing.get("severity") or "").upper() == "CRITICAL" or str(existing.get("urgency") or "").upper() in {"CRITICAL", "IMMEDIATE"}

        seq_task = DepartmentTaskService.ensure_task_for_assignment(
            complaint_id=complaint_id,
            department_id=p_id,
            department_name=p_name,
            task_role="PRIMARY",
            routing_strategy="SEQUENTIAL",
            assigned_by=admin_id,
            is_critical=is_crit,
            initial_status="AWAITING_ACKNOWLEDGEMENT",
        )

        db.complaints.update_one(
            {"complaint_id": complaint_id, "is_training_data": False},
            {
                "$set": {
                    "assigned_department_id": p_id,
                    "primary_department_id": p_id,
                    "secondary_department_id": s_id,
                    "assigned_department_ids": [p_id],
                    "shared_department_ids": [],
                    "independent_task_ids": [seq_task["task_id"]] if isinstance(seq_task, dict) and seq_task.get("task_id") else [],
                    "department": p_name,
                    "secondary_department": s_name,
                    "planned_secondary_department_id": s_id,
                    "planned_secondary_department": s_name,
                    "responsibility_type": "SEQUENTIAL",
                    "responsibility_relationship": "SEQUENTIAL",
                    "routing_strategy": "SEQUENTIAL",
                    "routing_mode": "SUPER_ADMIN_SEQUENTIAL",
                    "assignment_strategy": "SUPER_ADMIN_SEQUENTIAL",
                    "sequential_stage": "PRIMARY_ACTIVE",
                    "status": "ASSIGNED",
                    "assigned_by": admin_id,
                    "assigned_at": now,
                    "emergency_review_required": False,
                    "requires_admin_reassignment": False,
                    "updated_at": now,
                },
                "$push": {
                    "timeline": {
                        "event": "SEQUENTIAL_PRIMARY_ASSIGNED",
                        "timestamp": now,
                        "actor": admin_id,
                        "notes": clean_reason,
                    },
                    "status_history": _make_status_history_entry(
                        complaint_id=complaint_id,
                        previous_status=previous_status,
                        new_status="ASSIGNED",
                        updated_by=admin_id,
                        department_name=p_name,
                        remarks=clean_reason,
                        timestamp=now,
                    ),
                    "assignment_history": {
                        "complaint_id": complaint_id,
                        "original_predicted_department": existing.get("predicted_department"),
                        "previous_department": existing.get("department"),
                        "assigned_department": p_name,
                        "assigned_department_id": p_id,
                        "planned_secondary_department": s_name,
                        "routing_strategy": "SEQUENTIAL",
                        "assignment_type": "SUPER_ADMIN_SEQUENTIAL",
                        "assigned_by": admin_id,
                        "admin_id": admin_id,
                        "reason": clean_reason,
                        "timestamp": now,
                    },
                },
            },
        )

        updated = db.complaints.find_one({"complaint_id": complaint_id})
        ComplaintService.ensure_english_translation(updated, db=db)

        p_email = DepartmentService.get_department_email(p_id)
        if p_email:
            EmailService.send_department_notification(updated, p_email)
        NotificationService.create_notification(
            user_id=p_id,
            role="DEPARTMENT",
            title=f"Sequential Stage 1 Assigned: {complaint_id}",
            message=f"Complete primary stage for {complaint_id} and submit completion report to Super Admin. (Planned Stage 2: {s_name})",
            notification_type="CRITICAL" if is_crit else "INFO",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
        )
        NotificationService.notify_complaint_status_change(
            complaint=updated,
            previous_status=previous_status,
            new_status="ASSIGNED",
            updated_by=admin_id,
            department_name=p_name,
            remarks=f"Primary department ({p_name}) assigned for Stage 1 work.",
            allow_same_status_progress=True,
        )
        log_audit(
            action="DEPARTMENT_SEQUENTIAL_ASSIGNED",
            admin_id=admin_id,
            target_id=complaint_id,
            new_value={"primary": p_name, "planned_secondary": s_name, "reason": clean_reason},
        )
        return serialize_doc(updated)

    @staticmethod
    def process_sequential_decision(
        complaint_id: str,
        action: str,
        admin_id: str,
        reason: str = "",
        secondary_dept_id: str = None,
    ) -> dict:
        """
        Workflow B Super Admin Sequential Review Decision after Primary completion:
          - TRANSFER_TO_SECONDARY: creates Secondary task + sets critical handover safeguard (Primary retains responsibility until acknowledged!)
          - COMPLETE_WITHOUT_SECONDARY: resolves overall complaint with required reason
          - RETURN_TO_PRIMARY: returns task to Primary department for additional work
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not existing:
            raise ValueError("Live complaint not found.")

        act = (action or "").strip().upper()
        if act not in {"TRANSFER_TO_SECONDARY", "COMPLETE_WITHOUT_SECONDARY", "RETURN_TO_PRIMARY"}:
            raise ValueError("Invalid sequential decision action.")

        clean_reason = (reason or "").strip()
        now = datetime.datetime.now(datetime.timezone.utc)
        primary_dept_id = str(existing.get("assigned_department_id") or "")
        primary_dept_name = existing.get("department") or "Primary Department"

        if act == "COMPLETE_WITHOUT_SECONDARY":
            if len(clean_reason) < 5:
                raise ValueError("Reason (at least 5 characters) is required to complete without secondary department.")
            db.complaints.update_one(
                {"complaint_id": complaint_id},
                {
                    "$set": {
                        "sequential_stage": "COMPLETED_WITHOUT_SECONDARY",
                        "sequential_completion_reason": clean_reason,
                        "updated_at": now,
                    }
                },
            )
            return ComplaintService.resolve_complaint(
                complaint_id=complaint_id,
                resolver_id=admin_id,
                resolution_desc=clean_reason,
                actor_role="SUPER_ADMIN",
            )

        if act == "RETURN_TO_PRIMARY":
            if len(clean_reason) < 5:
                raise ValueError("Reason (at least 5 characters) is required when returning report to primary department.")
            db.department_tasks.update_one(
                {"complaint_id": complaint_id, "department_id": primary_dept_id},
                {
                    "$set": {"status": "IN_PROGRESS", "updated_at": now},
                    "$inc": {"version": 1},
                    "$push": {
                        "task_history": {
                            "event": "RETURNED_FOR_ADDITIONAL_WORK",
                            "status": "IN_PROGRESS",
                            "reason": clean_reason,
                            "actor": admin_id,
                            "timestamp": now,
                        }
                    },
                },
            )
            db.complaints.update_one(
                {"complaint_id": complaint_id},
                {
                    "$set": {
                        "status": "IN_PROGRESS",
                        "sequential_stage": "PRIMARY_ACTIVE",
                        "updated_at": now,
                    },
                    "$push": {
                        "timeline": {
                            "event": "SEQUENTIAL_RETURNED_TO_PRIMARY",
                            "timestamp": now,
                            "actor": admin_id,
                            "notes": f"Returned to {primary_dept_name}: {clean_reason}",
                        },
                        "status_history": _make_status_history_entry(
                            complaint_id=complaint_id,
                            previous_status=existing.get("status"),
                            new_status="IN_PROGRESS",
                            updated_by=admin_id,
                            department_name=primary_dept_name,
                            remarks=f"Returned for rework: {clean_reason}",
                            timestamp=now,
                        ),
                    },
                },
            )
            NotificationService.create_notification(
                user_id=primary_dept_id,
                role="DEPARTMENT",
                title=f"Report Returned for Rework: {complaint_id}",
                message=f"Super Admin returned {complaint_id} to {primary_dept_name}. Reason: {clean_reason}",
                notification_type="WARNING",
                link=f"/department/complaints/{complaint_id}",
                complaint_id=complaint_id,
            )
            updated = db.complaints.find_one({"complaint_id": complaint_id})
            log_audit(action="SEQUENTIAL_RETURNED_TO_PRIMARY", admin_id=admin_id, target_id=complaint_id, metadata={"reason": clean_reason})
            return serialize_doc(updated)

        # TRANSFER_TO_SECONDARY
        sec_id = str(secondary_dept_id or existing.get("planned_secondary_department_id") or "")
        if not sec_id:
            sec_doc_guess = _find_active_dept_by_name(db, existing.get("planned_secondary_department") or existing.get("secondary_department"))
            sec_id = str(sec_doc_guess["_id"]) if sec_doc_guess else ""
        if not sec_id or sec_id == primary_dept_id:
            raise ValueError("A valid distinct secondary department ID is required for sequential transfer.")

        sec_dept = DepartmentService.get_department_by_id(sec_id)
        if not sec_dept or sec_dept.get("active") is False:
            raise ValueError("Target secondary department is invalid or inactive.")
        sec_name = sec_dept.get("department_name")

        is_crit = (
            str(existing.get("severity") or "").upper() == "CRITICAL"
            or str(existing.get("urgency") or "").upper() in {"CRITICAL", "IMMEDIATE"}
            or bool((existing.get("ai_prediction") or {}).get("is_critical_emergency"))
        )

        # Create independent Secondary departmental task (AWAITING_ACKNOWLEDGEMENT)
        DepartmentTaskService.ensure_task_for_assignment(
            complaint_id=complaint_id,
            department_id=sec_id,
            department_name=sec_name,
            task_role="SECONDARY",
            routing_strategy="SEQUENTIAL",
            assigned_by=admin_id,
            is_critical=is_crit,
            initial_status="AWAITING_ACKNOWLEDGEMENT",
        )

        # Enforce Critical Transfer Safeguard: Primary RETAINS responsibility until Secondary explicitly acknowledges!
        timeout_mins = max(1, int(getattr(Config, "HANDOVER_ACK_TIMEOUT_MINUTES", 10)))
        deadline_at = now + datetime.timedelta(minutes=timeout_mins)
        ho_id = f"HO-SEQ-{complaint_id}"
        pending_handover = {
            "handover_id": ho_id,
            "complaint_id": complaint_id,
            "original_department_id": primary_dept_id,
            "original_department_name": primary_dept_name,
            "receiving_department_id": sec_id,
            "receiving_department_name": sec_name,
            "initiated_by": admin_id,
            "initiated_at": now,
            "notification_timestamp": now,
            "deadline_at": deadline_at,
            "reason": clean_reason or f"Primary stage ({primary_dept_name}) verified; transferring Stage 2 to {sec_name}.",
            "status": "Transfer Pending Acknowledgement",
            "transfer_kind": "SEQUENTIAL_STAGE_2",
            "escalated_at": None,
        }
        ho_audit = {
            "handover_id": ho_id,
            "complaint_id": complaint_id,
            "event": "SEQUENTIAL_TRANSFER_INITIATED",
            "handover_status": "Transfer Pending Acknowledgement",
            "original_department_id": primary_dept_id,
            "original_department": primary_dept_name,
            "proposed_receiving_department_id": sec_id,
            "proposed_receiving_department": sec_name,
            "initiated_by": admin_id,
            "reason": pending_handover["reason"],
            "notification_timestamp": now,
            "deadline_at": deadline_at,
            "timestamp": now,
        }

        prev_status = existing.get("status", "AWAITING_SUPER_ADMIN_REVIEW")
        # IMPORTANT: Do NOT overwrite assigned_department_id yet! Primary retains accountability until explicit acknowledgement!
        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": {
                    "status": "AWAITING_SECONDARY_DEPARTMENT",
                    "sequential_stage": "AWAITING_SECONDARY_ACK",
                    "planned_secondary_department_id": sec_id,
                    "planned_secondary_department": sec_name,
                    "secondary_department": sec_name,
                    "handover_status": "Transfer Pending Acknowledgement",
                    "pending_handover": pending_handover,
                    "critical_responsibility_retained_by": primary_dept_id,
                    "updated_at": now,
                },
                "$push": {
                    "handover_history": ho_audit,
                    "timeline": {
                        "event": "SEQUENTIAL_TRANSFER_INITIATED",
                        "timestamp": now,
                        "actor": admin_id,
                        "notes": f"Super Admin authorized Stage 2 transfer from {primary_dept_name} to {sec_name}. Awaiting explicit acknowledgement.",
                    },
                    "status_history": _make_status_history_entry(
                        complaint_id=complaint_id,
                        previous_status=prev_status,
                        new_status="AWAITING_SECONDARY_DEPARTMENT",
                        updated_by=admin_id,
                        department_name=sec_name,
                        remarks=f"Authorized transfer to {sec_name}; primary ({primary_dept_name}) retains responsibility until acknowledged.",
                        timestamp=now,
                    ),
                },
            },
        )

        updated = db.complaints.find_one({"complaint_id": complaint_id})
        ComplaintService.ensure_english_translation(updated, db=db)

        primary_report = existing.get("primary_completion_report") or {}
        sec_email = DepartmentService.get_department_email(sec_id)
        if sec_email:
            EmailService.send_department_notification(updated, sec_email)

        NotificationService.create_notification(
            user_id=sec_id,
            role="DEPARTMENT",
            title=f"Sequential Stage 2 Transfer (Ack Required): {complaint_id}",
            message=(
                f"{updated.get('translated_title_en') or updated.get('title')}\n"
                f"Original ({updated.get('original_language', 'en').upper()}): {(updated.get('original_text') or '')[:120]}\n"
                f"Primary ({primary_dept_name}) Report: {primary_report.get('work_summary') or 'Completed Stage 1'}\n"
                f"Explicit acknowledgement is required before primary responsibility transfers."
            ),
            notification_type="CRITICAL" if is_crit else "WARNING",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
            extra_fields={
                "handover_id": ho_id,
                "primary_report": primary_report.get("work_summary"),
                "action_required": True,
            },
        )
        NotificationService.create_notification(
            user_id=primary_dept_id,
            role="DEPARTMENT",
            title=f"Stage 2 Transfer Sent to {sec_name}: {complaint_id}",
            message=(
                f"Super Admin initiated sequential transfer to {sec_name}. "
                f"{primary_dept_name} retains responsibility until {sec_name} explicitly acknowledges."
            ),
            notification_type="INFO",
            link=f"/department/complaints/{complaint_id}",
            complaint_id=complaint_id,
        )
        NotificationService.notify_complaint_status_change(
            complaint=updated,
            previous_status=prev_status,
            new_status="AWAITING_SECONDARY_DEPARTMENT",
            updated_by=admin_id,
            department_name=sec_name,
            remarks=f"Primary stage verified; transferring to {sec_name} for secondary work.",
        )

        log_audit(
            action="SEQUENTIAL_TRANSFER_TO_SECONDARY",
            admin_id=admin_id,
            target_id=complaint_id,
            new_value={"primary": primary_dept_name, "secondary": sec_name, "reason": pending_handover["reason"]},
        )
        return serialize_doc(updated)

    @staticmethod
    def admin_final_resolve(
        complaint_id: str,
        admin_id: str,
        resolution_description: str = "",
        approve: bool = True,
        rework_reason: str = "",
    ) -> dict:
        """
        Super Admin final completion review across all workflows:
          - If approve=True: checks shared/sequential completion prerequisites, marks complaint RESOLVED, notifies citizen.
          - If approve=False: returns complaint to IN_PROGRESS for additional departmental work.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not existing:
            raise ValueError("Live complaint not found.")

        strategy = str(existing.get("routing_strategy") or "PRIMARY_ONLY").upper()
        tasks = list(db.department_tasks.find({"complaint_id": complaint_id}))
        now = datetime.datetime.now(datetime.timezone.utc)

        if not approve:
            clean_rework = (rework_reason or "").strip()
            if len(clean_rework) < 5:
                raise ValueError("Rework reason (at least 5 characters) is required when rejecting completion.")
            for t in tasks:
                if t.get("status") == "COMPLETED":
                    db.department_tasks.update_one(
                        {"task_id": t["task_id"]},
                        {
                            "$set": {"status": "IN_PROGRESS", "updated_at": now},
                            "$inc": {"version": 1},
                            "$push": {
                                "task_history": {
                                    "event": "FINAL_REVIEW_REWORK_REQUESTED",
                                    "status": "IN_PROGRESS",
                                    "reason": clean_rework,
                                    "actor": admin_id,
                                    "timestamp": now,
                                }
                            },
                        },
                    )
                    NotificationService.create_notification(
                        user_id=str(t["department_id"]),
                        role="DEPARTMENT",
                        title=f"Final Review Rework Required: {complaint_id}",
                        message=f"Super Admin returned {complaint_id} to {t['department_name']}. Reason: {clean_rework}",
                        notification_type="WARNING",
                        link=f"/department/complaints/{complaint_id}",
                        complaint_id=complaint_id,
                    )
            db.complaints.update_one(
                {"complaint_id": complaint_id},
                {
                    "$set": {"status": "IN_PROGRESS", "all_shared_tasks_completed": False, "updated_at": now},
                    "$push": {
                        "timeline": {
                            "event": "FINAL_REVIEW_RETURNED",
                            "timestamp": now,
                            "actor": admin_id,
                            "notes": clean_rework,
                        }
                    },
                },
            )
            updated_cmp = db.complaints.find_one({"complaint_id": complaint_id})
            if updated_cmp:
                NotificationService.notify_complaint_status_change(
                    complaint=updated_cmp,
                    previous_status=existing.get("status", "AWAITING_SUPER_ADMIN_REVIEW"),
                    new_status="IN_PROGRESS",
                    updated_by=admin_id,
                    department_name=existing.get("department"),
                    remarks=f"Super Admin requested additional work from the responsible department: {clean_rework}",
                    allow_same_status_progress=True,
                    event_type_override="VERIFICATION_REJECTED",
                )
            log_audit(action="FINAL_REVIEW_REWORK", admin_id=admin_id, target_id=complaint_id, metadata={"reason": clean_rework})
            return serialize_doc(updated_cmp)

        # Approve final resolution: enforce shared completeness check
        if strategy == "SHARED":
            incomplete = [t["department_name"] for t in tasks if t.get("status") != "COMPLETED"]
            if len(tasks) < 2 or incomplete:
                raise ValueError(
                    f"Shared complaint cannot be resolved until all participating departments complete their tasks. "
                    f"Pending: {', '.join(incomplete) if incomplete else 'Shared tasks missing'}"
                )
        elif strategy == "SEQUENTIAL":
            pending_seq = [t["department_name"] for t in tasks if t.get("status") != "COMPLETED"]
            if pending_seq:
                raise ValueError(f"Sequential task(s) still incomplete: {', '.join(pending_seq)}")

        final_desc = (resolution_description or "").strip()
        if not final_desc:
            summaries = [
                f"{t['department_name']}: {(t.get('completion_report') or {}).get('work_summary') or 'Completed'}"
                for t in tasks if t.get("completion_report")
            ]
            final_desc = "; ".join(summaries) if summaries else "All assigned departmental work verified and approved by Super Admin."

        return ComplaintService.resolve_complaint(
            complaint_id=complaint_id,
            resolver_id=admin_id,
            resolution_desc=final_desc,
            actor_role="SUPER_ADMIN",
        )

    @staticmethod
    def add_progress(complaint_id: str, dept_id: str, description: str, 
                     new_status: str = "IN_PROGRESS", evidence: list = None, estimated_completion = None):
        """
        Department user logs work progress and optional photo/document evidence.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not existing:
            raise ValueError("Live complaint not found")

        previous_status = existing.get("status", "ASSIGNED")
        clean_desc = (description or "").strip()
        last_hist = (existing.get("status_history") or [])[-1:]
        if (
            previous_status == new_status
            and not evidence
            and last_hist
            and last_hist[0].get("new_status") == new_status
            and (last_hist[0].get("remarks") or "").strip() == clean_desc
        ):
            latest_prog = list(db.complaint_progress.find({"complaint_id": complaint_id}).sort("created_at", -1).limit(1))
            if latest_prog:
                return serialize_doc(latest_prog[0])

        now = datetime.datetime.now(datetime.timezone.utc)
        res = db.complaints.update_one(
            {"complaint_id": complaint_id, "is_training_data": False},
            {
                "$set": {
                    "status": new_status,
                    "estimated_completion": estimated_completion,
                    "updated_at": now
                },
                "$push": {
                    "timeline": {
                        "event": f"PROGRESS_{new_status}",
                        "timestamp": now,
                        "actor": str(dept_id),
                        "notes": description
                    },
                    "status_history": _make_status_history_entry(
                        complaint_id=complaint_id,
                        previous_status=previous_status,
                        new_status=new_status,
                        updated_by=dept_id,
                        department_name=existing.get("department"),
                        remarks=description,
                        timestamp=now,
                    ),
                }
            }
        )
        if res.matched_count == 0:
            raise ValueError("Live complaint not found")

        progress_entry = {
            "complaint_id": complaint_id,
            "department_id": str(dept_id),
            "description": description,
            "status": new_status,
            "previous_status": previous_status,
            "evidence": evidence or [],
            "estimated_completion": estimated_completion,
            "created_at": now
        }

        db.complaint_progress.insert_one(progress_entry)

        complaint = db.complaints.find_one({"complaint_id": complaint_id})

        # In-app notification to Citizen (handles status transition AND meaningful same-status remarks)
        NotificationService.notify_complaint_status_change(
            complaint=complaint,
            previous_status=previous_status,
            new_status=new_status,
            updated_by=dept_id,
            department_name=complaint.get("department"),
            remarks=description,
            allow_same_status_progress=True,
        )

        return serialize_doc(progress_entry)

    @staticmethod
    def resolve_complaint(complaint_id: str, resolver_id: str, resolution_desc: str, evidence: list = None, actor_role: str = None):
        """
        Marks complaint as RESOLVED for completed single-department workflows or Super Admin final approval.
        For SHARED / SEQUENTIAL workflows, enforces independent task completion and Super Admin final review.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        if not resolution_desc or len(resolution_desc.strip()) < 5:
            raise ValueError("Detailed resolution description is required.")

        existing = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not existing:
            raise ValueError("Live complaint not found")

        strategy = str(existing.get("routing_strategy") or "PRIMARY_ONLY").upper()
        if actor_role == "DEPARTMENT" and strategy in {"SHARED", "SEQUENTIAL"}:
            res = DepartmentTaskService.submit_task_completion(
                complaint_id=complaint_id,
                dept_id=str(resolver_id),
                work_summary=resolution_desc,
                evidence=evidence,
                officer_id=str(resolver_id),
            )
            return res["complaint"]

        if strategy == "SHARED":
            tasks = list(db.department_tasks.find({"complaint_id": complaint_id}))
            incomplete = [t.get("department_name") for t in tasks if t.get("status") != "COMPLETED"]
            if len(tasks) >= 2 and incomplete:
                raise ValueError(
                    f"Cannot resolve shared complaint while task(s) remain incomplete: {', '.join(incomplete)}"
                )

        previous_status = existing.get("status", "IN_PROGRESS")
        now = datetime.datetime.now(datetime.timezone.utc)
        clean_desc = resolution_desc.strip()
        res = db.complaints.update_one(
            {"complaint_id": complaint_id, "is_training_data": False},
            {
                "$set": {
                    "status": "RESOLVED",
                    "resolution_description": clean_desc,
                    "resolution_evidence": evidence or [],
                    "resolved_by": str(resolver_id),
                    "resolved_at": now,
                    "updated_at": now
                },
                "$push": {
                    "timeline": {
                        "event": "RESOLVED",
                        "timestamp": now,
                        "actor": str(resolver_id),
                        "notes": clean_desc
                    },
                    "status_history": _make_status_history_entry(
                        complaint_id=complaint_id,
                        previous_status=previous_status,
                        new_status="RESOLVED",
                        updated_by=resolver_id,
                        department_name=existing.get("department"),
                        remarks=clean_desc,
                        timestamp=now,
                    ),
                }
            }
        )
        if res.matched_count == 0:
            raise ValueError("Live complaint not found")

        complaint = db.complaints.find_one({"complaint_id": complaint_id})

        # Citizen email (strictly once via idempotency; skip cleanly if owner deactivated)
        citizen = None
        try:
            sub_by = complaint.get("submitted_by")
            if sub_by:
                citizen = db.users.find_one({"_id": ObjectId(sub_by) if ObjectId.is_valid(str(sub_by)) else sub_by})
        except Exception:
            citizen = None
        from backend.app.services.account_service import is_user_account_active
        if citizen and is_user_account_active(citizen) and citizen.get("email"):
            EmailService.send_resolution_email(complaint, citizen.get("email"), clean_desc)

        # Citizen in-app notification
        NotificationService.notify_complaint_status_change(
            complaint=complaint,
            previous_status=previous_status,
            new_status="RESOLVED",
            updated_by=resolver_id,
            department_name=complaint.get("department"),
            remarks=clean_desc,
        )

        log_audit(
            action="COMPLAINT_RESOLVED",
            admin_id=resolver_id,
            target_id=complaint_id,
            new_value={"resolution": clean_desc}
        )

        return serialize_doc(complaint)

    @staticmethod
    def update_complaint_status(
        complaint_id: str,
        new_status: str,
        actor_id: str,
        actor_role: str,
        department_name: str = None,
        remarks: str = "",
    ):
        """
        Unified status transition handler supporting all civic complaint statuses
        (Submitted, Under Review, Assigned, Accepted, In Progress, On Hold, Resolved, Rejected, Reopened, Closed).
        Records chronological status_history and notifies the complaint creator without duplicates.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        target_status = (new_status or "").strip().upper().replace(" ", "_")
        if target_status not in VALID_COMPLAINT_STATUSES:
            raise ValueError(
                f"Invalid status '{new_status}'. Allowed: {', '.join(sorted(VALID_COMPLAINT_STATUSES))}"
            )

        complaint = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not complaint:
            raise ValueError("Live complaint not found")

        if actor_role == "DEPARTMENT":
            dept_ids = {str(complaint.get("assigned_department_id") or "")} | {
                str(x) for x in (complaint.get("shared_department_ids") or [])
            }
            if str(actor_id) not in dept_ids:
                raise PermissionError("Complaint not assigned to your department")

            if str(complaint.get("routing_strategy") or "").upper() in {"SHARED", "SEQUENTIAL"} and target_status in {"RESOLVED", "CLOSED"}:
                raise PermissionError("Shared and sequential complaints require independent task completion and Super Admin final review before final resolution.")

        clean_remarks = (remarks or "").strip()
        if target_status in {"REJECTED", "ON_HOLD"} and not clean_remarks:
            raise ValueError(f"Remarks are required when marking a complaint as {target_status}.")

        previous_status = (complaint.get("status") or "SUBMITTED").upper()
        last_hist = (complaint.get("status_history") or [])[-1:]
        if previous_status == target_status:
            if not clean_remarks or (
                last_hist
                and last_hist[0].get("new_status") == target_status
                and (last_hist[0].get("remarks") or "").strip() == clean_remarks
            ):
                return {"complaint": serialize_doc(complaint), "changed": False}

        now = datetime.datetime.now(datetime.timezone.utc)
        dept_label = department_name or complaint.get("department") or "Municipal Operations"

        set_fields = {
            "status": target_status,
            "updated_at": now,
        }
        if target_status == "RESOLVED":
            set_fields["resolved_by"] = str(actor_id)
            set_fields["resolved_at"] = now
            if clean_remarks:
                set_fields["resolution_description"] = clean_remarks
        elif target_status == "REJECTED":
            set_fields["rejection_reason"] = clean_remarks
        elif target_status == "REOPENED":
            set_fields["reopened_at"] = now
            set_fields["reopen_reason"] = clean_remarks or "Complaint reopened for follow-up"
            set_fields["resolved_at"] = None

        history_entry = _make_status_history_entry(
            complaint_id=complaint_id,
            previous_status=previous_status,
            new_status=target_status,
            updated_by=actor_id,
            department_name=dept_label,
            remarks=clean_remarks or f"Status updated from {previous_status} to {target_status}",
            timestamp=now,
        )

        db.complaints.update_one(
            {"complaint_id": complaint_id},
            {
                "$set": set_fields,
                "$push": {
                    "timeline": {
                        "event": target_status,
                        "timestamp": now,
                        "actor": str(actor_id),
                        "notes": clean_remarks or f"Status transitioned to {target_status}",
                    },
                    "status_history": history_entry,
                },
            },
        )

        updated = db.complaints.find_one({"complaint_id": complaint_id})

        if clean_remarks:
            db.complaint_progress.insert_one({
                "complaint_id": complaint_id,
                "department_id": str(actor_id),
                "description": clean_remarks,
                "status": target_status,
                "previous_status": previous_status,
                "evidence": [],
                "created_at": now,
            })

        NotificationService.notify_complaint_status_change(
            complaint=updated,
            previous_status=previous_status,
            new_status=target_status,
            updated_by=actor_id,
            department_name=dept_label,
            remarks=clean_remarks,
            allow_same_status_progress=bool(clean_remarks),
        )

        if target_status == "RESOLVED" and previous_status != "RESOLVED":
            try:
                sub_by = updated.get("submitted_by")
                citizen = db.users.find_one({"_id": ObjectId(sub_by) if ObjectId.is_valid(str(sub_by)) else sub_by}) if sub_by else None
                from backend.app.services.account_service import is_user_account_active
                if citizen and is_user_account_active(citizen) and citizen.get("email"):
                    EmailService.send_resolution_email(updated, citizen.get("email"), clean_remarks or "Resolved by operations.")
            except Exception as email_err:
                print(f"[CivicAI Email Notification Warning] {email_err}")

        log_audit(
            action="COMPLAINT_STATUS_UPDATED",
            admin_id=actor_id if actor_role in {"ADMIN", "SUPER_ADMIN"} else None,
            target_id=complaint_id,
            old_value={"status": previous_status},
            new_value={"status": target_status, "remarks": clean_remarks},
        )

        return {"complaint": serialize_doc(updated), "changed": previous_status != target_status}

    @staticmethod
    def submit_feedback(complaint_id: str, user_id: str, rating: int, comment: str = ""):
        """
        Submits citizen feedback after resolution. Only complaint owner can submit.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        complaint = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
        if not complaint:
            raise ValueError("Complaint not found")

        if str(complaint.get("submitted_by")) != str(user_id):
            raise PermissionError("Only the complaint submitter can provide feedback.")

        if complaint.get("status") not in ["RESOLVED", "CLOSED"]:
            raise ValueError("Feedback can only be provided for resolved complaints.")

        feedback_doc = {
            "complaint_id": complaint_id,
            "submitted_by": str(user_id),
            "rating": max(1, min(5, int(rating))),
            "comment": comment.strip(),
            "created_at": datetime.datetime.now(datetime.timezone.utc)
        }

        db.feedback.update_one(
            {"complaint_id": complaint_id},
            {"$set": feedback_doc},
            upsert=True
        )

        return serialize_doc(feedback_doc)

    @staticmethod
    def delete_complaint(complaint_id: str, user_id: str, user_role: str) -> bool:
        """
        Deletes a complaint and cascades deletion of all progress records,
        associated notifications, feedback, and emergency alerts.
        Enforces RBAC: Admins/SuperAdmins can delete any complaint.
        Citizens can only delete their own complaints.
        Departments can delete complaints assigned to them.
        """
        db = Database.get_db()
        if db is None:
            raise RuntimeError("Database unavailable")

        complaint = db.complaints.find_one({"complaint_id": complaint_id})
        if not complaint:
            return False

        # Access check
        if user_role not in ["ADMIN", "SUPER_ADMIN"]:
            if user_role == "CLIENT":
                if str(complaint.get("submitted_by")) != str(user_id):
                    raise PermissionError("You can only delete complaints that you submitted.")
            elif user_role == "DEPARTMENT":
                if str(complaint.get("assigned_department_id")) != str(user_id):
                    raise PermissionError("You can only delete complaints assigned to your department.")

        # Cascade deletes
        db.complaints.delete_one({"complaint_id": complaint_id})
        db.department_tasks.delete_many({"complaint_id": complaint_id})
        db.complaint_progress.delete_many({"complaint_id": complaint_id})
        db.notifications.delete_many({"complaint_id": complaint_id})
        db.emergency_actions.delete_many({"complaint_id": complaint_id})
        db.model_predictions.delete_many({"complaint_id": complaint_id})
        db.model_corrections.delete_many({"complaint_id": complaint_id})
        db.email_logs.delete_many({"complaint_id": complaint_id})
        db.feedback.delete_many({"complaint_id": complaint_id})

        log_audit(
            action="COMPLAINT_DELETED",
            admin_id=user_id if user_role in ["ADMIN", "SUPER_ADMIN"] else None,
            target_id=complaint_id,
            metadata={"deleted_by_role": user_role, "deleted_by_user": user_id}
        )

        return True
