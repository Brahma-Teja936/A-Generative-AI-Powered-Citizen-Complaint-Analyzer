import datetime
import re
from collections import Counter
from flask import Blueprint, request, jsonify, g
from bson import ObjectId
from backend.app.extensions import Database, serialize_doc
from backend.app.middleware.auth import roles_required
from backend.app.services.complaint_service import ComplaintService
from backend.app.services.notification_service import NotificationService
from backend.app.services.handover_service import HandoverService
from backend.app.services.task_service import DepartmentTaskService
from backend.app.services.department_officer_service import DepartmentOfficerService
from backend.app.utils.helpers import save_uploaded_file, parse_pagination

department_bp = Blueprint("department", __name__)


def _parse_dt(val):
    if isinstance(val, datetime.datetime):
        return val if val.tzinfo else val.replace(tzinfo=datetime.timezone.utc)
    if isinstance(val, str) and val:
        try:
            iso = val.replace("Z", "+00:00")
            parsed = datetime.datetime.fromisoformat(iso)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            return None
    return None


def _dept_owns_or_shares(doc: dict, dept_id: str) -> bool:
    did = str(dept_id)
    if str(doc.get("assigned_department_id") or "") == did:
        return True
    shared_ids = [str(x) for x in (doc.get("shared_department_ids") or [])]
    return did in shared_ids


def _is_urgent_queue_complaint(doc: dict) -> bool:
    urgency = str(doc.get("urgency") or "").strip().upper()
    priority = str(doc.get("priority") or "").strip().upper()
    tier = str(doc.get("auto_routed_urgency_tier") or "").strip().upper()
    sev = str(doc.get("severity") or "").strip().upper()
    return (
        tier in {"CRITICAL", "VERY_HIGH"}
        or urgency in {"CRITICAL", "IMMEDIATE", "VERY HIGH", "VERY_HIGH", "HIGH", "WITHIN 24 HOURS"}
        or priority in {"CRITICAL", "VERY HIGH", "VERY_HIGH", "HIGH"}
        or sev == "CRITICAL"
    )


def _build_department_analytics(db, dept_id, days=7):
    all_live = list(db.complaints.find({
        "is_training_data": False,
        "record_type": "LIVE",
    }).sort("created_at", -1))
    raw_docs = [d for d in all_live if _dept_owns_or_shares(d, dept_id)]
    now = datetime.datetime.now(datetime.timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    status_counts = Counter()
    severity_counts = Counter()
    category_counts = Counter()
    area_counts = Counter()

    today_count = 0
    high_priority = 0
    critical_open = 0
    resolution_hours = []
    map_points = []
    activities = []
    critical_alerts = []

    for doc in raw_docs:
        st = (doc.get("status") or "ASSIGNED").upper()
        sev = (doc.get("severity") or "MEDIUM").upper()
        pri = (doc.get("priority") or "MEDIUM").upper()
        status_counts[st] += 1
        severity_counts[sev] += 1

        cat_label = doc.get("subcategory") or doc.get("category") or "General Civic Issue"
        category_counts[cat_label] += 1

        loc = doc.get("location") if isinstance(doc.get("location"), dict) else {}
        area_label = loc.get("area") or loc.get("city") or "Central Zone"
        area_counts[area_label] += 1

        created_dt = _parse_dt(doc.get("created_at"))
        resolved_dt = _parse_dt(doc.get("resolved_at"))

        if created_dt and created_dt >= today_start:
            today_count += 1
        if pri in {"HIGH", "VERY HIGH", "CRITICAL"} and st not in {"RESOLVED", "CLOSED"}:
            high_priority += 1
        if sev == "CRITICAL" and st not in {"RESOLVED", "CLOSED"}:
            critical_open += 1
        if created_dt and resolved_dt and resolved_dt >= created_dt:
            resolution_hours.append((resolved_dt - created_dt).total_seconds() / 3600.0)

        lat = loc.get("latitude")
        lng = loc.get("longitude")
        coords = loc.get("coordinates")
        if (lat is None or lng is None) and isinstance(coords, (list, tuple)) and len(coords) >= 2:
            lng, lat = coords[0], coords[1]
        try:
            lat_f = float(lat) if lat is not None and lat != "" else None
            lng_f = float(lng) if lng is not None and lng != "" else None
        except (TypeError, ValueError):
            lat_f, lng_f = None, None

        translated_doc = ComplaintService.ensure_english_translation(dict(doc), db=db)
        display_title = translated_doc.get("translated_title_en") or doc.get("title") or "Civic Incident"

        if lat_f is not None and lng_f is not None:
            map_points.append({
                "complaint_id": doc.get("complaint_id"),
                "title": display_title,
                "status": st,
                "severity": sev,
                "urgency": doc.get("urgency") or "ROUTINE",
                "category": cat_label,
                "address": loc.get("address") or area_label,
                "area": area_label,
                "latitude": lat_f,
                "longitude": lng_f,
                "created_at": created_dt.isoformat() if created_dt else None,
            })

        is_urgent_alert = (
            sev in {"CRITICAL", "HIGH"}
            or str(doc.get("urgency") or "").strip().upper() in {"CRITICAL", "VERY HIGH", "VERY_HIGH", "IMMEDIATE"}
            or str(doc.get("priority") or "").strip().upper() in {"CRITICAL", "VERY HIGH", "VERY_HIGH"}
            or bool(doc.get("auto_routed"))
        )
        if is_urgent_alert and st not in {"RESOLVED", "CLOSED"} and len(critical_alerts) < 8:
            critical_alerts.append({
                "complaint_id": doc.get("complaint_id"),
                "title": display_title,
                "severity": sev,
                "priority": pri,
                "status": st,
                "urgency": doc.get("urgency") or "ROUTINE",
                "auto_routed": bool(doc.get("auto_routed")),
                "address": loc.get("address") or area_label,
                "created_at": created_dt.isoformat() if created_dt else None,
            })

        for ev in (doc.get("timeline") or [])[-3:]:
            ev_dt = _parse_dt(ev.get("timestamp"))
            activities.append({
                "complaint_id": doc.get("complaint_id"),
                "title": display_title,
                "event": ev.get("event") or st,
                "actor": ev.get("actor") or "System",
                "notes": ev.get("notes") or "",
                "status": st,
                "timestamp": ev_dt.isoformat() if ev_dt else None,
                "_sort": ev_dt.timestamp() if ev_dt else 0,
            })

    # Include recent work progress updates in activity timeline
    progress_docs = list(db.complaint_progress.find({"department_id": dept_id}).sort("created_at", -1).limit(12))
    for p in progress_docs:
        p_dt = _parse_dt(p.get("created_at"))
        activities.append({
            "complaint_id": p.get("complaint_id"),
            "title": f"Work Order {p.get('complaint_id')}",
            "event": f"PROGRESS_{p.get('status', 'IN_PROGRESS')}",
            "actor": "Operations Crew",
            "notes": p.get("description") or "",
            "status": p.get("status") or "IN_PROGRESS",
            "timestamp": p_dt.isoformat() if p_dt else None,
            "_sort": p_dt.timestamp() if p_dt else 0,
        })

    activities.sort(key=lambda x: x.get("_sort", 0), reverse=True)
    for item in activities:
        item.pop("_sort", None)

    assigned = status_counts["ASSIGNED"]
    accepted = status_counts["ACCEPTED"]
    in_progress = status_counts["IN_PROGRESS"]
    on_hold = status_counts["ON_HOLD"]
    resolved = status_counts["RESOLVED"] + status_counts["CLOSED"]
    total = len(raw_docs)
    avg_res = round(sum(resolution_hours) / len(resolution_hours), 1) if resolution_hours else None
    res_rate = round((resolved / total) * 100, 1) if total > 0 else 0.0

    # Daily trend over last N days (clamped 7..30)
    trend_days = max(7, min(int(days or 7), 30))
    daily_trend = []
    for offset in range(trend_days - 1, -1, -1):
        day_start = (now - datetime.timedelta(days=offset)).replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + datetime.timedelta(days=1)
        c_count = 0
        r_count = 0
        for d in raw_docs:
            cdt = _parse_dt(d.get("created_at"))
            rdt = _parse_dt(d.get("resolved_at"))
            if cdt and day_start <= cdt < day_end:
                c_count += 1
            if rdt and day_start <= rdt < day_end:
                r_count += 1
        daily_trend.append({
            "date": day_start.strftime("%Y-%m-%d"),
            "label": day_start.strftime("%b %d"),
            "complaints": c_count,
            "resolved": r_count,
        })

    # Weekly trend (last 4 weeks)
    weekly_trend = []
    for w_idx in range(3, -1, -1):
        w_end = today_start + datetime.timedelta(days=1) - datetime.timedelta(days=w_idx * 7)
        w_start = w_end - datetime.timedelta(days=7)
        c_count = 0
        r_count = 0
        for d in raw_docs:
            cdt = _parse_dt(d.get("created_at"))
            rdt = _parse_dt(d.get("resolved_at"))
            if cdt and w_start <= cdt < w_end:
                c_count += 1
            if rdt and w_start <= rdt < w_end:
                r_count += 1
        weekly_trend.append({
            "week": f"Wk {4 - w_idx}",
            "complaints": c_count,
            "resolved": r_count,
        })

    status_distribution = [
        {"name": st, "label": st.replace("_", " "), "value": status_counts[st]}
        for st in ["ASSIGNED", "ACCEPTED", "IN_PROGRESS", "ON_HOLD", "RESOLVED", "REJECTED", "REOPENED", "CLOSED"]
    ]
    severity_breakdown = [
        {"name": sev, "value": severity_counts[sev]}
        for sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    ]
    category_breakdown = [
        {"name": name, "value": cnt}
        for name, cnt in category_counts.most_common(8)
    ]
    area_breakdown = [
        {"name": name, "value": cnt}
        for name, cnt in area_counts.most_common(8)
    ]

    sorted_recent_source = sorted(raw_docs, key=_urgency_prominence_key, reverse=True)
    recent = [
        ComplaintService.ensure_english_translation(dict(c), db=db)
        for c in sorted_recent_source[:8]
    ]

    return {
        "stats": {
            "assigned": assigned,
            "pending": assigned + status_counts["SUBMITTED"] + status_counts["UNDER_REVIEW"],
            "accepted": accepted,
            "in_progress": in_progress,
            "on_hold": on_hold,
            "resolved": resolved,
            "rejected": status_counts["REJECTED"],
            "reopened": status_counts["REOPENED"],
            "critical": critical_open,
            "critical_queue_count": sum(1 for d in raw_docs if _is_urgent_queue_complaint(d) and (d.get("status") or "").upper() not in {"RESOLVED", "CLOSED"}),
            "shared_count": sum(1 for d in raw_docs if (d.get("routing_strategy") or "").upper() == "SHARED" and str(dept_id) in [str(x) for x in (d.get("shared_department_ids") or [])]),
            "total_workload": assigned + accepted + in_progress + on_hold,
            "total": total,
            "today_count": today_count,
            "high_priority": high_priority,
            "avg_resolution_hours": avg_res,
            "resolution_rate_pct": res_rate,
            "in_progress_work_orders": accepted + in_progress + on_hold,
            "active_areas_count": len(area_counts),
        },
        "charts": {
            "status_distribution": status_distribution,
            "severity_breakdown": severity_breakdown,
            "category_breakdown": category_breakdown,
            "area_breakdown": area_breakdown,
            "daily_trend": daily_trend,
            "weekly_trend": weekly_trend,
        },
        "map_points": map_points,
        "recent_activities": activities[:10],
        "critical_alerts": critical_alerts,
        "recent_complaints": serialize_doc(recent),
    }


def _urgency_prominence_key(doc: dict):
    """Places active Critical and Very High urgency complaints prominently at the top."""
    st = str(doc.get("status") or "").strip().upper()
    is_open = 0 if st in {"RESOLVED", "CLOSED", "REJECTED"} else 1
    urgency = str(doc.get("urgency") or "").strip().upper()
    priority = str(doc.get("priority") or "").strip().upper()
    severity = str(doc.get("severity") or "").strip().upper()
    tier_auto = str(doc.get("auto_routed_urgency_tier") or "").strip().upper()

    if tier_auto == "CRITICAL" or urgency in {"CRITICAL", "IMMEDIATE"} or severity == "CRITICAL":
        rank = 4
    elif tier_auto == "VERY_HIGH" or urgency in {"VERY HIGH", "VERY_HIGH"} or priority in {"VERY HIGH", "VERY_HIGH", "CRITICAL"}:
        rank = 3
    elif urgency == "WITHIN 24 HOURS" or priority == "HIGH" or severity == "HIGH":
        rank = 2
    else:
        rank = 1

    dt = _parse_dt(doc.get("created_at"))
    ts = dt.timestamp() if dt else 0.0
    return (is_open, rank, ts)


def _enforce_own_department_params(dept: dict):
    """
    Never trust frontend-supplied department identifiers.
    Reject attempts by department officers to query another department's scope.
    """
    dept_id = str(dept.get("id") or "")
    dept_name = (dept.get("department_name") or "").strip().lower()

    req_dept_id = (request.args.get("department_id") or "").strip()
    if req_dept_id and req_dept_id.upper() != "ALL" and req_dept_id != dept_id:
        raise PermissionError("Forbidden: cannot access complaints assigned to another department.")

    req_dept_name = (request.args.get("department") or "").strip()
    if req_dept_name and req_dept_name.upper() != "ALL":
        if req_dept_name.lower() != dept_name and req_dept_name != dept_id:
            raise PermissionError("Forbidden: cannot access complaints assigned to another department.")


@department_bp.route("/dashboard", methods=["GET"])
@roles_required("DEPARTMENT")
def get_dashboard():
    """
    Department dashboard summary, trends, hotspot coordinates, activities, and real metrics.
    Strictly isolated to this department's complaints.
    """
    dept = getattr(g, "current_user", {})
    try:
        _enforce_own_department_params(dept)
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    days = request.args.get("days", default=7, type=int)
    HandoverService.check_and_escalate_overdue_handovers()
    DepartmentTaskService.check_and_escalate_overdue_tasks()
    payload = _build_department_analytics(db, dept_id, days=days)
    ho_bundle = HandoverService.get_department_handovers(dept_id)
    my_tasks = list(db.department_tasks.find({"department_id": dept_id}))
    payload["stats"]["awaiting_ack_count"] = sum(
        1 for t in my_tasks if t.get("status") in {"AWAITING_ACKNOWLEDGEMENT", "ASSIGNED"}
    )

    notifs = NotificationService.get_user_notifications(user_id=dept_id, role="DEPARTMENT")
    unread_count = sum(1 for n in notifs if not n.get("is_read"))

    dept_doc = None
    try:
        dept_doc = db.departments.find_one({"_id": ObjectId(dept_id)})
    except Exception:
        dept_doc = None

    payload["unread_notifications"] = unread_count
    payload["notifications_preview"] = notifs[:5]
    payload["operational_settings"] = (dept_doc or {}).get("operational_settings") or {}
    payload["department_name"] = dept.get("department_name")
    payload["incoming_handovers"] = ho_bundle.get("incoming", [])
    payload["outgoing_handovers"] = ho_bundle.get("outgoing", [])

    return jsonify(payload), 200

@department_bp.route("/complaints", methods=["GET"])
@roles_required("DEPARTMENT")
def list_assigned_complaints():
    dept = getattr(g, "current_user", {})
    try:
        _enforce_own_department_params(dept)
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    dept_id = str(dept.get("id"))

    page, page_size = parse_pagination(request.args, default_page=1, default_size=20)
    status = request.args.get("status")
    severity = request.args.get("severity")
    priority = request.args.get("priority")
    urgency = request.args.get("urgency")
    search = (request.args.get("search") or "").strip()

    # STRICT ISOLATION: only complaints assigned to OR shared with dept_id (sequential secondary excluded until transferred)
    db = Database.get_db()
    if db is None:
        return jsonify({"items": [], "total": 0, "page": page, "pages": 0}), 200

    HandoverService.check_and_escalate_overdue_handovers()
    DepartmentTaskService.check_and_escalate_overdue_tasks()
    ho_bundle = HandoverService.get_department_handovers(dept_id)

    base_docs = list(db.complaints.find({
        "is_training_data": False,
        "record_type": "LIVE",
    }))
    search_low = search.lower()
    raw_docs = []
    for doc in base_docs:
        if not _dept_owns_or_shares(doc, dept_id):
            continue
        if status and status != "ALL" and doc.get("status") != status:
            continue
        if severity and severity != "ALL" and doc.get("severity") != severity:
            continue
        if priority and priority != "ALL" and doc.get("priority") != priority:
            continue
        if urgency and urgency != "ALL" and doc.get("urgency") != urgency:
            continue
        if search_low:
            loc = doc.get("location") if isinstance(doc.get("location"), dict) else {}
            haystack = " ".join([
                str(doc.get("complaint_id") or ""),
                str(doc.get("title") or ""),
                str(doc.get("translated_title_en") or ""),
                str(doc.get("translated_text_en") or ""),
                str(doc.get("category") or ""),
                str(doc.get("subcategory") or ""),
                str(loc.get("address") or ""),
            ]).lower()
            if search_low not in haystack:
                continue
        raw_docs.append(doc)
    raw_docs.sort(key=_urgency_prominence_key, reverse=True)

    total = len(raw_docs)
    pages = max(1, (total + page_size - 1) // page_size) if total > 0 else 0
    start = (page - 1) * page_size
    end = start + page_size
    items = [
        serialize_doc(ComplaintService.ensure_english_translation(dict(c), db=db))
        for c in raw_docs[start:end]
    ]
    return jsonify({
        "items": items,
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": page_size,
        "incoming_handovers": ho_bundle.get("incoming", []),
    }), 200


def _enrich_dept_complaint_view(doc: dict, dept_id: str, db) -> dict:
    translated = serialize_doc(ComplaintService.ensure_english_translation(dict(doc), db=db))
    tasks = DepartmentTaskService.sanitize_tasks_for_viewer(
        translated["complaint_id"], viewer_role="DEPARTMENT", viewer_dept_id=dept_id
    )
    own_task = next((t for t in tasks if t.get("is_own_task")), None)
    other_tasks = [t for t in tasks if not t.get("is_own_task")]
    ai_pred = translated.get("ai_prediction") if isinstance(translated.get("ai_prediction"), dict) else {}
    routing_mode = str(translated.get("routing_mode") or "").upper()
    assign_strat = str(translated.get("assignment_strategy") or "").upper()
    if str(translated.get("routing_strategy") or "").upper() == "SHARED":
        if routing_mode == "AI_AUTOMATIC_SHARED" or assign_strat == "AUTOMATIC_SHARED":
            assign_type_label = "Automatic Shared"
        else:
            assign_type_label = "Super Admin Shared"
    elif str(translated.get("routing_strategy") or "").upper() == "SEQUENTIAL":
        assign_type_label = "Sequential"
    else:
        assign_type_label = "Primary Only"

    primary_dept_name = (
        ai_pred.get("primary_department")
        or translated.get("predicted_department")
        or (tasks[0].get("department_name") if tasks else translated.get("department"))
    )
    secondary_dept_name = translated.get("secondary_department") or ai_pred.get("secondary_department") or "No Secondary Department"
    translated["tasks"] = tasks
    translated["own_task"] = own_task
    translated["other_department_tasks"] = other_tasks
    translated["participating_departments"] = [t.get("department_name") for t in tasks]
    translated["primary_department_name"] = primary_dept_name
    translated["secondary_department_name"] = secondary_dept_name
    translated["assignment_type_label"] = assign_type_label
    return translated


def _filter_progress_for_department(progress_list: list, complaint_doc: dict, dept_id: str) -> list:
    """For SHARED complaints, hide private work progress entries belonging to the partner department."""
    if str((complaint_doc or {}).get("routing_strategy") or "").upper() != "SHARED":
        return progress_list
    did = str(dept_id)
    return [
        p for p in progress_list
        if not p.get("department_id") or str(p.get("department_id")) == did
    ]


def _sanitize_cross_dept_complaint(doc: dict, current_dept_id: str, db, dept_name_map: dict = None) -> dict:
    translated = ComplaintService.ensure_english_translation(dict(doc), db=db)
    assigned_id = str(translated.get("assigned_department_id") or "")
    dept_name = translated.get("department")
    if (not dept_name or dept_name == "Unassigned") and dept_name_map and assigned_id in dept_name_map:
        dept_name = dept_name_map[assigned_id]
    sanitized = serialize_doc(translated)
    sanitized.pop("submitted_by", None)
    sanitized.pop("assigned_by", None)
    sanitized["department"] = dept_name or "Unassigned"
    sanitized["can_manage"] = _dept_owns_or_shares(translated, current_dept_id)
    return sanitized


@department_bp.route("/all-complaints", methods=["GET"])
@roles_required("DEPARTMENT")
def list_all_seven_dept_complaints():
    """
    Department full-lifecycle complaints view (Submitted/Assigned through Resolved/Rejected/Closed).
    Strictly scoped to the authenticated officer's department via assigned_department_id.
    """
    dept = getattr(g, "current_user", {})
    try:
        _enforce_own_department_params(dept)
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    page, page_size = parse_pagination(request.args, default_page=1, default_size=20)
    status = (request.args.get("status") or "ALL").strip().upper()
    severity = (request.args.get("severity") or "ALL").strip().upper()
    priority = (request.args.get("priority") or "ALL").strip().upper()
    sort_by = request.args.get("sort", "created_at")
    if sort_by not in {"created_at", "updated_at"}:
        sort_by = "created_at"
    search = (request.args.get("search") or "").strip().lower()

    dept_name_map = {dept_id: dept.get("department_name")}

    raw_docs = list(db.complaints.find({
        "is_training_data": False,
        "record_type": "LIVE",
    }).sort(sort_by, -1))
    raw_docs = [
        d for d in raw_docs
        if _dept_owns_or_shares(d, dept_id)
        and (not status or status == "ALL" or d.get("status") == status)
        and (not severity or severity == "ALL" or d.get("severity") == severity)
        and (not priority or priority == "ALL" or d.get("priority") == priority)
    ]
    if sort_by == "created_at":
        raw_docs.sort(key=_urgency_prominence_key, reverse=True)
    sanitized_list = []
    for doc in raw_docs:
        item = _sanitize_cross_dept_complaint(doc, dept_id, db, dept_name_map)
        if search:
            loc = item.get("location") if isinstance(item.get("location"), dict) else {}
            haystack = " ".join([
                str(item.get("complaint_id") or ""),
                str(item.get("title") or ""),
                str(item.get("translated_title_en") or ""),
                str(item.get("translated_text_en") or ""),
                str(item.get("department") or ""),
                str(item.get("category") or ""),
                str(item.get("subcategory") or ""),
                str(loc.get("address") or ""),
                str(loc.get("area") or ""),
            ]).lower()
            if search not in haystack:
                continue
        sanitized_list.append(item)

    total = len(sanitized_list)
    pages = max(1, (total + page_size - 1) // page_size)
    start = (page - 1) * page_size
    end = start + page_size

    return jsonify({
        "items": sanitized_list[start:end],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "department": dept.get("department_name"),
    }), 200


@department_bp.route("/all-complaints/<complaint_id>", methods=["GET"])
@roles_required("DEPARTMENT")
def get_cross_dept_complaint_detail(complaint_id):
    """
    Complaint inspection endpoint strictly enforced for the authenticated officer's department.
    """
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    doc = db.complaints.find_one({
        "complaint_id": complaint_id,
        "is_training_data": False,
        "record_type": "LIVE",
    })
    if not doc:
        return jsonify({"error": "Complaint not found"}), 404
    prev_ids = [str(x) for x in (doc.get("previous_responsible_department_ids") or [])]
    if not _dept_owns_or_shares(doc, dept_id) and dept_id not in prev_ids:
        return jsonify({"error": "Forbidden: complaint is assigned to another department"}), 403

    dept_name_map = {dept_id: dept.get("department_name")}
    sanitized = _sanitize_cross_dept_complaint(doc, dept_id, db, dept_name_map)
    progress_history = list(db.complaint_progress.find({"complaint_id": complaint_id}).sort("created_at", -1))
    progress_history = _filter_progress_for_department(progress_history, doc, dept_id)

    return jsonify({
        "complaint": sanitized,
        "progress_history": serialize_doc(progress_history),
    }), 200


@department_bp.route("/work-orders", methods=["GET"])
@roles_required("DEPARTMENT")
def list_work_orders():
    """
    Lists department operational work orders along with latest progress log per complaint.
    Strictly isolated to assigned_department_id.
    """
    dept = getattr(g, "current_user", {})
    try:
        _enforce_own_department_params(dept)
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    status = (request.args.get("status") or "ACTIVE").upper()
    all_live = list(db.complaints.find({"is_training_data": False, "record_type": "LIVE"}).sort("updated_at", -1))
    all_docs = [d for d in all_live if _dept_owns_or_shares(d, dept_id)]
    summary = Counter((d.get("status") or "ASSIGNED").upper() for d in all_docs)

    if status == "ACTIVE":
        orders = [d for d in all_docs if (d.get("status") or "").upper() in {"ASSIGNED", "ACCEPTED", "IN_PROGRESS", "ON_HOLD", "AWAITING_SUPER_ADMIN_REVIEW"}]
    elif status != "ALL":
        orders = [d for d in all_docs if (d.get("status") or "").upper() == status]
    else:
        orders = all_docs
    enriched = []
    for o in orders:
        translated = ComplaintService.ensure_english_translation(dict(o), db=db)
        prog_query = {"complaint_id": o.get("complaint_id")}
        if str(o.get("routing_strategy") or "").upper() == "SHARED":
            prog_query["department_id"] = dept_id
        latest_prog = list(db.complaint_progress.find(prog_query).sort("created_at", -1).limit(1))
        translated["latest_progress"] = serialize_doc(latest_prog[0]) if latest_prog else None
        enriched.append(translated)

    return jsonify({
        "items": serialize_doc(enriched),
        "summary": {
            "assigned": summary["ASSIGNED"],
            "accepted": summary["ACCEPTED"],
            "in_progress": summary["IN_PROGRESS"],
            "on_hold": summary["ON_HOLD"],
            "resolved": summary["RESOLVED"] + summary["CLOSED"],
            "total": len(all_docs),
        },
    }), 200


@department_bp.route("/analytics", methods=["GET"])
@roles_required("DEPARTMENT")
def get_department_analytics():
    """Returns extended department analytics across 7/14/30 days."""
    dept = getattr(g, "current_user", {})
    try:
        _enforce_own_department_params(dept)
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    days = request.args.get("days", default=30, type=int)
    payload = _build_department_analytics(db, dept_id, days=days)
    return jsonify(payload), 200

@department_bp.route("/shared-complaints", methods=["GET"])
@roles_required("DEPARTMENT")
def list_shared_complaints():
    """
    Lists complaints in which the logged-in department is an authorized active SHARED participant.
    Excludes non-transferred sequential complaints and strips private sibling remarks.
    """
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"items": [], "total": 0}), 503

    DepartmentTaskService.check_and_escalate_overdue_tasks()
    all_live = list(db.complaints.find({"is_training_data": False, "record_type": "LIVE"}))
    shared_docs = [
        d for d in all_live
        if str(d.get("routing_strategy") or "").upper() == "SHARED"
        and dept_id in [str(x) for x in (d.get("shared_department_ids") or [])]
    ]
    shared_docs.sort(key=_urgency_prominence_key, reverse=True)

    items = [_enrich_dept_complaint_view(doc, dept_id, db) for doc in shared_docs]

    return jsonify({"items": items, "total": len(items)}), 200


@department_bp.route("/critical-complaints", methods=["GET"])
@roles_required("DEPARTMENT")
def list_department_critical_complaints():
    """
    Lists assigned or shared complaints with CRITICAL, VERY HIGH, or HIGH urgency (strictly excludes Low & Medium).
    """
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"items": [], "total": 0}), 503

    HandoverService.check_and_escalate_overdue_handovers()
    DepartmentTaskService.check_and_escalate_overdue_tasks()

    all_live = list(db.complaints.find({"is_training_data": False, "record_type": "LIVE"}))
    urgent_docs = [
        d for d in all_live
        if _dept_owns_or_shares(d, dept_id) and _is_urgent_queue_complaint(d)
    ]
    urgent_docs.sort(key=_urgency_prominence_key, reverse=True)

    items = [_enrich_dept_complaint_view(c, dept_id, db) for c in urgent_docs]
    return jsonify({"items": items, "total": len(items)}), 200


@department_bp.route("/complaints/<complaint_id>", methods=["GET"])
@roles_required("DEPARTMENT")
def get_complaint_detail(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))

    HandoverService.check_and_escalate_overdue_handovers()
    complaint = ComplaintService.get_complaint_by_id(
        complaint_id, viewer_role="DEPARTMENT", viewer_user_id=dept_id
    )
    if not complaint:
        return jsonify({"error": "Complaint not found or not assigned to your department"}), 404

    # Get work progress history & available re-routing target departments
    db = Database.get_db()
    raw_progress = list(db.complaint_progress.find({"complaint_id": complaint_id}).sort("created_at", -1)) if db is not None else []
    progress_history = _filter_progress_for_department(raw_progress, complaint, dept_id)
    # Also attach assignment_type_label cleanly on complaint detail
    routing_mode = str(complaint.get("routing_mode") or "").upper()
    assign_strat = str(complaint.get("assignment_strategy") or "").upper()
    if str(complaint.get("routing_strategy") or "").upper() == "SHARED":
        complaint["assignment_type_label"] = (
            "Automatic Shared"
            if (routing_mode == "AI_AUTOMATIC_SHARED" or assign_strat == "AUTOMATIC_SHARED")
            else "Super Admin Shared"
        )
    elif str(complaint.get("routing_strategy") or "").upper() == "SEQUENTIAL":
        complaint["assignment_type_label"] = "Sequential"
    else:
        complaint["assignment_type_label"] = "Primary Only"
    reroute_targets = []
    if db is not None:
        for d in db.departments.find({"active": True}):
            if str(d.get("_id")) != dept_id:
                reroute_targets.append({
                    "id": str(d.get("_id")),
                    "department_name": d.get("department_name"),
                })

    return jsonify({
        "complaint": complaint,
        "progress_history": serialize_doc(progress_history),
        "reroute_targets": reroute_targets,
    }), 200


@department_bp.route("/handovers", methods=["GET"])
@roles_required("DEPARTMENT")
def get_department_handovers_endpoint():
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    bundle = HandoverService.get_department_handovers(dept_id)
    db = Database.get_db()
    targets = []
    if db is not None:
        for d in db.departments.find({"active": True}):
            if str(d.get("_id")) != dept_id:
                targets.append({
                    "id": str(d.get("_id")),
                    "department_name": d.get("department_name"),
                })
    bundle["reroute_targets"] = targets
    return jsonify(bundle), 200


@department_bp.route("/complaints/<complaint_id>/reroute", methods=["POST"])
@roles_required("DEPARTMENT")
def initiate_critical_reroute(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    data = request.get_json(silent=True) or {}
    target_dept_id = data.get("target_department_id") or data.get("department_id") or data.get("suggested_department_id")
    reason = data.get("reason") or ""

    try:
        updated = HandoverService.initiate_urgency_aware_reroute(
            complaint_id=complaint_id,
            origin_dept_id=dept_id,
            target_dept_id=target_dept_id,
            reason=reason,
            officer_id=str(dept.get("officer_id") or dept_id),
        )
        return jsonify(updated), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400


@department_bp.route("/complaints/<complaint_id>/handover/acknowledge", methods=["POST"])
@roles_required("DEPARTMENT")
def acknowledge_critical_handover(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    try:
        updated = HandoverService.acknowledge_handover(
            complaint_id=complaint_id,
            receiving_dept_id=dept_id,
            officer_id=str(dept.get("officer_id") or dept_id),
        )
        return jsonify(updated), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400


@department_bp.route("/complaints/<complaint_id>/handover/reject", methods=["POST"])
@roles_required("DEPARTMENT")
def reject_critical_handover(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    data = request.get_json(silent=True) or {}
    reason = data.get("reason") or ""
    try:
        updated = HandoverService.reject_handover(
            complaint_id=complaint_id,
            receiving_dept_id=dept_id,
            reason=reason,
            officer_id=str(dept.get("officer_id") or dept_id),
        )
        return jsonify(updated), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400

@department_bp.route("/complaints/<complaint_id>/tasks/acknowledge", methods=["POST"])
@roles_required("DEPARTMENT")
def acknowledge_department_task(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    try:
        res = DepartmentTaskService.acknowledge_task(
            complaint_id=complaint_id,
            dept_id=dept_id,
            officer_id=str(dept.get("officer_id") or dept_id),
        )
        return jsonify(res), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400


@department_bp.route("/complaints/<complaint_id>/tasks/reject", methods=["POST"])
@roles_required("DEPARTMENT")
def reject_department_task(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    data = request.get_json(silent=True) or {}
    try:
        res = DepartmentTaskService.reject_task(
            complaint_id=complaint_id,
            dept_id=dept_id,
            reason=data.get("reason", ""),
            unable=bool(data.get("unable", False)),
            officer_id=str(dept.get("officer_id") or dept_id),
        )
        return jsonify(res), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400


@department_bp.route("/complaints/<complaint_id>/tasks/progress", methods=["POST"])
@roles_required("DEPARTMENT")
def update_department_task_progress(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))

    if request.is_json:
        data = request.get_json(silent=True) or {}
        description = (data.get("description") or data.get("remarks") or "").strip()
        new_status = (data.get("status") or "IN_PROGRESS").strip().upper()
        est_completion = data.get("estimated_completion")
        expected_version = data.get("version")
        evidence_files = []
    else:
        description = (request.form.get("description") or request.form.get("remarks") or "").strip()
        new_status = (request.form.get("status") or "IN_PROGRESS").strip().upper()
        est_completion = request.form.get("estimated_completion")
        expected_version = request.form.get("version")
        evidence_files = []
        if "evidence" in request.files:
            for f in request.files.getlist("evidence"):
                if f and f.filename:
                    p = save_uploaded_file(f, subfolder="department_evidence")
                    if p:
                        evidence_files.append(p)

    try:
        res = DepartmentTaskService.update_task_progress(
            complaint_id=complaint_id,
            dept_id=dept_id,
            new_status=new_status,
            remarks=description,
            evidence=evidence_files,
            estimated_completion=est_completion,
            officer_id=str(dept.get("officer_id") or dept_id),
            expected_version=int(expected_version) if expected_version is not None else None,
        )
        return jsonify(res), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400


@department_bp.route("/complaints/<complaint_id>/tasks/complete", methods=["POST"])
@department_bp.route("/complaints/<complaint_id>/complete-primary", methods=["POST"])
@roles_required("DEPARTMENT")
def complete_department_task(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))

    if request.is_json:
        data = request.get_json(silent=True) or {}
        work_summary = data.get("work_summary") or data.get("resolution_description") or ""
        remarks = data.get("remarks", "")
        comp_status = data.get("completion_status", "COMPLETED")
        evidence_files = data.get("evidence", []) if isinstance(data.get("evidence"), list) else []
    else:
        work_summary = request.form.get("work_summary") or request.form.get("resolution_description") or ""
        remarks = request.form.get("remarks", "")
        comp_status = request.form.get("completion_status", "COMPLETED")
        evidence_files = []
        if "evidence" in request.files:
            for f in request.files.getlist("evidence"):
                if f and f.filename:
                    p = save_uploaded_file(f, subfolder="resolutions")
                    if p:
                        evidence_files.append(p)

    try:
        res = DepartmentTaskService.submit_task_completion(
            complaint_id=complaint_id,
            dept_id=dept_id,
            work_summary=work_summary,
            remarks=remarks,
            evidence=evidence_files,
            completion_status=comp_status,
            officer_id=str(dept.get("officer_id") or dept_id),
        )
        return jsonify(res), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except RuntimeError as re_err:
        return jsonify({"error": str(re_err)}), 409
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400


@department_bp.route("/complaints/<complaint_id>/accept", methods=["POST"])
@roles_required("DEPARTMENT")
def accept_complaint(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    try:
        if db is not None:
            cmp_doc = db.complaints.find_one({"complaint_id": complaint_id, "is_training_data": False})
            if cmp_doc and str(cmp_doc.get("routing_strategy") or "").upper() == "SHARED":
                ack_res = DepartmentTaskService.acknowledge_task(
                    complaint_id=complaint_id, dept_id=dept_id, officer_id=str(dept.get("officer_id") or dept_id)
                )
                return jsonify({"message": "Shared complaint acknowledged", **ack_res}), 200

        res = ComplaintService.update_complaint_status(
            complaint_id=complaint_id,
            new_status="ACCEPTED",
            actor_id=dept_id,
            actor_role="DEPARTMENT",
            department_name=dept.get("department_name"),
            remarks=f"{dept.get('department_name')} accepted work order and scheduled inspection.",
        )
        return jsonify({"message": "Complaint status updated to ACCEPTED", **res}), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@department_bp.route("/complaints/<complaint_id>/status", methods=["PUT"])
@roles_required("DEPARTMENT")
def update_complaint_status_dept(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    remarks = data.get("remarks", "")
    if not new_status:
        return jsonify({"error": "status is required"}), 400

    try:
        res = ComplaintService.update_complaint_status(
            complaint_id=complaint_id,
            new_status=new_status,
            actor_id=dept_id,
            actor_role="DEPARTMENT",
            department_name=dept.get("department_name"),
            remarks=remarks,
        )
        return jsonify(res), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@department_bp.route("/complaints/<complaint_id>/progress", methods=["POST"])
@roles_required("DEPARTMENT")
def add_progress(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    complaint = db.complaints.find_one({
        "complaint_id": complaint_id,
        "is_training_data": False
    })
    if not complaint or not _dept_owns_or_shares(complaint, dept_id):
        return jsonify({"error": "Complaint not assigned to your department"}), 403

    description = request.form.get("description", "").strip()
    new_status = request.form.get("status", "IN_PROGRESS").strip().upper()
    est_completion = request.form.get("estimated_completion")

    allowed_statuses = {"ACCEPTED", "IN_PROGRESS", "ON_HOLD"}
    if new_status not in allowed_statuses:
        return jsonify({"error": f"Invalid progress status. Allowed: {', '.join(sorted(allowed_statuses))}"}), 400

    try:
        evidence_files = []
        if "evidence" in request.files:
            files = request.files.getlist("evidence")
            for f in files:
                if f and f.filename:
                    path = save_uploaded_file(f, subfolder="department_evidence")
                    if path:
                        evidence_files.append(path)

        if str(complaint.get("routing_strategy") or "").upper() == "SHARED":
            task_res = DepartmentTaskService.update_task_progress(
                complaint_id=complaint_id,
                dept_id=dept_id,
                new_status=new_status,
                remarks=description,
                evidence=evidence_files,
                estimated_completion=est_completion,
                officer_id=dept_id,
            )
            return jsonify(task_res.get("progress") or task_res), 201

        entry = ComplaintService.add_progress(
            complaint_id=complaint_id,
            dept_id=dept_id,
            description=description,
            new_status=new_status,
            evidence=evidence_files,
            estimated_completion=est_completion
        )
        return jsonify(entry), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@department_bp.route("/complaints/<complaint_id>/resolve", methods=["POST"])
@roles_required("DEPARTMENT")
def resolve_complaint(complaint_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    complaint = db.complaints.find_one({
        "complaint_id": complaint_id,
        "is_training_data": False
    })
    if not complaint or not _dept_owns_or_shares(complaint, dept_id):
        return jsonify({"error": "Complaint not assigned to your department"}), 403

    desc = request.form.get("resolution_description", "")

    try:
        evidence_files = []
        if "evidence" in request.files:
            files = request.files.getlist("evidence")
            for f in files:
                if f and f.filename:
                    path = save_uploaded_file(f, subfolder="resolutions")
                    if path:
                        evidence_files.append(path)

        resolved = ComplaintService.resolve_complaint(
            complaint_id=complaint_id,
            resolver_id=dept_id,
            resolution_desc=desc,
            evidence=evidence_files,
            actor_role="DEPARTMENT",
        )
        return jsonify(resolved), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@department_bp.route("/complaints/<complaint_id>", methods=["DELETE"])
@roles_required("DEPARTMENT")
def delete_department_complaint(complaint_id):
    """
    Allows a department to remove a complaint assigned to its queue.
    """
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    try:
        success = ComplaintService.delete_complaint(
            complaint_id=complaint_id,
            user_id=dept_id,
            user_role="DEPARTMENT"
        )
        if not success:
            return jsonify({"error": "Complaint not found or not assigned to your department"}), 404
        return jsonify({"message": f"Complaint {complaint_id} deleted successfully."}), 200
    except PermissionError as pe:
        return jsonify({"error": str(pe)}), 403
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@department_bp.route("/notifications", methods=["GET"])
@roles_required("DEPARTMENT")
def get_notifications():
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    unread_only = str(request.args.get("unread_only", "")).lower() in {"1", "true", "yes"}
    category = (request.args.get("category") or "").strip().upper() or None
    page, page_size = parse_pagination(request.args, default_page=1, default_size=50)
    notifs = NotificationService.get_user_notifications(
        user_id=dept_id,
        role="DEPARTMENT",
        unread_only=unread_only,
        category=category,
        officer_id=officer_id,
        page=page,
        page_size=page_size,
    )
    unread_count = NotificationService.count_unread(user_id=dept_id, role="DEPARTMENT", officer_id=officer_id)
    return jsonify({"notifications": notifs, "unread_count": unread_count}), 200

@department_bp.route("/notifications/read-all", methods=["PUT"])
@roles_required("DEPARTMENT")
def mark_all_notifications_read():
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    updated = NotificationService.mark_all_as_read(dept_id, role="DEPARTMENT", officer_id=officer_id)
    return jsonify({"message": "All notifications marked as read", "updated_count": updated}), 200

@department_bp.route("/notifications/<notif_id>/read", methods=["PUT"])
@roles_required("DEPARTMENT")
def mark_notification_read(notif_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    ok = NotificationService.mark_as_read(notif_id, dept_id, role="DEPARTMENT", officer_id=officer_id)
    if not ok:
        return jsonify({"error": "Notification not found or unauthorized"}), 404
    return jsonify({"message": "Marked as read"}), 200

@department_bp.route("/notifications/<notif_id>", methods=["DELETE"])
@roles_required("DEPARTMENT")
def delete_notification_endpoint(notif_id):
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    success = NotificationService.delete_notification(
        notification_id=notif_id,
        user_id=dept_id,
        role="DEPARTMENT",
        officer_id=officer_id,
    )
    if not success:
        return jsonify({"error": "Notification not found"}), 404
    return jsonify({"message": "Notification deleted"}), 200

@department_bp.route("/notifications", methods=["DELETE"])
@roles_required("DEPARTMENT")
def clear_all_notifications_endpoint():
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    count = NotificationService.clear_all_notifications(
        user_id=dept_id,
        role="DEPARTMENT",
        officer_id=officer_id,
    )
    return jsonify({"message": f"Cleared {count} notifications.", "deleted_count": count}), 200

@department_bp.route("/profile", methods=["GET"])
@roles_required("DEPARTMENT")
def get_profile():
    dept = getattr(g, "current_user", {})
    safe = serialize_doc(dept)
    safe.pop("password_hash", None)
    safe.pop("latest_password_plain", None)
    return jsonify({"profile": safe}), 200


@department_bp.route("/account/active-assignments", methods=["GET"])
@roles_required("DEPARTMENT")
def get_my_active_assignments():
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    data = DepartmentOfficerService.get_active_assignments(officer_id=officer_id, department_id=dept_id)
    return jsonify(data), 200


@department_bp.route("/account/deactivate", methods=["POST"])
@roles_required("DEPARTMENT")
def deactivate_my_officer_account():
    dept = getattr(g, "current_user", {})
    claims = getattr(g, "jwt_claims", {}) or {}
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    actor_type = dept.get("actor_type") or "DEPARTMENT"
    data = request.get_json(silent=True) or {}

    req_officer_id = data.get("officer_id") or data.get("user_id")
    if req_officer_id is not None and str(req_officer_id) != officer_id:
        DepartmentOfficerService.record_audit(
            action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            officer_id=str(req_officer_id),
            department_id=dept_id,
            actor_id=officer_id,
            actor_role="DEPARTMENT",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "SELF_DEACTIVATE_IDOR"},
        )
        return jsonify({"error": "Forbidden: you can only deactivate your own account."}), 403

    req_dept_id = data.get("department_id")
    if req_dept_id is not None and str(req_dept_id) != dept_id:
        return jsonify({"error": "Forbidden: department mismatch."}), 403

    if data.get("confirm") is not True:
        return jsonify({"error": "Explicit confirmation is required to deactivate your account."}), 400

    if actor_type == "DEPARTMENT_OFFICER":
        res, code = DepartmentOfficerService.deactivate_officer(
            target_officer_id=officer_id,
            actor_id=officer_id,
            actor_role="DEPARTMENT",
            reason=data.get("reason", ""),
            password=data.get("password", ""),
            require_password=True,
            current_jti=claims.get("jti"),
            ip_address=request.remote_addr,
        )
        return jsonify(res), code

    # Unit-level department account self-deactivation
    from backend.app.extensions import verify_password
    from backend.app.services.account_service import AccountService, normalize_account_status
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    obj_id = ObjectId(dept_id) if ObjectId.is_valid(dept_id) else dept_id
    dept_doc = db.departments.find_one({"_id": obj_id})
    if not dept_doc or not verify_password(data.get("password", ""), dept_doc.get("password_hash", "")):
        return jsonify({"error": "Password verification failed. Please enter your current password."}), 401
    prev_status = normalize_account_status(dept_doc)
    if prev_status != "ACTIVE":
        return jsonify({"error": "Account is already inactive or deleted."}), 409

    now = datetime.datetime.now(datetime.timezone.utc)
    next_tv = int(dept_doc.get("token_version", 0) or 0) + 1
    db.departments.update_one(
        {"_id": obj_id},
        {"$set": {
            "account_status": "INACTIVE",
            "active": False,
            "deactivated_at": now,
            "deactivated_by": dept_id,
            "deactivation_reason": (data.get("reason") or "").strip() or None,
            "token_version": next_tv,
            "tokens_revoked_before": now,
            "updated_at": now,
        }},
    )
    AccountService.revoke_all_user_sessions(dept_id, current_jti=claims.get("jti"), reason="DEPT_SELF_DEACTIVATED")
    NotificationService.create_notification(
        user_id=None,
        role="SUPER_ADMIN",
        title=f"Department Account Deactivated: {dept_doc.get('department_name')}",
        message=f"Department account {dept_doc.get('department_name')} self-deactivated. Complaint records remain preserved.",
        notification_type="WARNING",
        link="/admin/departments",
        extra_fields={"event_type": "OFFICER_DEACTIVATED", "category": "ADMINISTRATIVE", "department_id": dept_id},
    )
    DepartmentOfficerService.record_audit(
        action="OFFICER_ACCOUNT_SELF_DEACTIVATED",
        officer_id=dept_id,
        department_id=dept_id,
        actor_id=dept_id,
        actor_role="DEPARTMENT",
        previous_status=prev_status,
        new_status="INACTIVE",
        reason=data.get("reason", ""),
        ip_address=request.remote_addr,
    )
    return jsonify({"message": "Department account deactivated. All active sessions have been revoked."}), 200


@department_bp.route("/account/delete", methods=["POST"])
@department_bp.route("/account", methods=["DELETE"])
@roles_required("DEPARTMENT")
def delete_my_officer_account():
    dept = getattr(g, "current_user", {})
    claims = getattr(g, "jwt_claims", {}) or {}
    dept_id = str(dept.get("id"))
    officer_id = str(dept.get("officer_id") or dept_id)
    actor_type = dept.get("actor_type") or "DEPARTMENT"
    data = request.get_json(silent=True) or {}

    req_officer_id = data.get("officer_id") or data.get("user_id")
    if req_officer_id is not None and str(req_officer_id) != officer_id:
        DepartmentOfficerService.record_audit(
            action="OFFICER_ACCOUNT_UNAUTHORIZED_ATTEMPT",
            officer_id=str(req_officer_id),
            department_id=dept_id,
            actor_id=officer_id,
            actor_role="DEPARTMENT",
            reason=data.get("reason", ""),
            ip_address=request.remote_addr,
            details={"attempted_action": "SELF_DELETE_IDOR"},
        )
        return jsonify({"error": "Forbidden: you can only delete your own account."}), 403

    req_dept_id = data.get("department_id")
    if req_dept_id is not None and str(req_dept_id) != dept_id:
        return jsonify({"error": "Forbidden: department mismatch."}), 403

    if data.get("confirm") is not True:
        return jsonify({"error": "Explicit confirmation is required to delete your account."}), 400

    if "confirmation_text" in data and str(data.get("confirmation_text") or "").strip().upper() != "DELETE":
        return jsonify({"error": "Please type DELETE to confirm account deletion."}), 400

    reason = (data.get("reason") or "").strip()
    if not reason:
        reason = "Officer self-deletion requested"

    if actor_type == "DEPARTMENT_OFFICER":
        res, code = DepartmentOfficerService.delete_officer(
            target_officer_id=officer_id,
            actor_id=officer_id,
            actor_role="DEPARTMENT",
            reason=reason,
            password=data.get("password", ""),
            require_password=True,
            move_to_unassigned_queue=True,
            current_jti=claims.get("jti"),
            ip_address=request.remote_addr,
        )
        return jsonify(res), code

    from backend.app.extensions import verify_password
    from backend.app.services.account_service import AccountService, normalize_account_status
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503
    obj_id = ObjectId(dept_id) if ObjectId.is_valid(dept_id) else dept_id
    dept_doc = db.departments.find_one({"_id": obj_id})
    if not dept_doc or not verify_password(data.get("password", ""), dept_doc.get("password_hash", "")):
        return jsonify({"error": "Password verification failed. Please enter your current password."}), 401
    prev_status = normalize_account_status(dept_doc)
    if prev_status == "DELETED":
        return jsonify({"error": "Account is already deleted."}), 409

    now = datetime.datetime.now(datetime.timezone.utc)
    next_tv = int(dept_doc.get("token_version", 0) or 0) + 1
    db.departments.update_one(
        {"_id": obj_id},
        {"$set": {
            "account_status": "DELETED",
            "active": False,
            "deleted_at": now,
            "deleted_by": dept_id,
            "deletion_reason": reason,
            "token_version": next_tv,
            "tokens_revoked_before": now,
            "updated_at": now,
        }},
    )
    AccountService.revoke_all_user_sessions(dept_id, current_jti=claims.get("jti"), reason="DEPT_SELF_DELETED")
    NotificationService.create_notification(
        user_id=None,
        role="SUPER_ADMIN",
        title=f"Department Account Deleted: {dept_doc.get('department_name')}",
        message=f"Department account {dept_doc.get('department_name')} was soft-deleted. Complaint records remain preserved.",
        notification_type="WARNING",
        link="/admin/departments",
        extra_fields={"event_type": "OFFICER_DELETED", "category": "ADMINISTRATIVE", "department_id": dept_id},
    )
    DepartmentOfficerService.record_audit(
        action="OFFICER_ACCOUNT_SELF_DELETED",
        officer_id=dept_id,
        department_id=dept_id,
        actor_id=dept_id,
        actor_role="DEPARTMENT",
        previous_status=prev_status,
        new_status="DELETED",
        reason=reason,
        ip_address=request.remote_addr,
    )
    return jsonify({"message": "Department account soft-deleted. All sessions revoked and historical records preserved."}), 200


@department_bp.route("/settings", methods=["GET", "PUT"])
@roles_required("DEPARTMENT")
def department_settings():
    """
    Reads or persists operational resource counts, stations/zones, and alert preferences
    for the logged-in department in MongoDB.
    """
    dept = getattr(g, "current_user", {})
    dept_id = str(dept.get("id"))
    db = Database.get_db()
    if db is None:
        return jsonify({"error": "Database unavailable"}), 503

    try:
        obj_id = ObjectId(dept_id)
    except Exception:
        return jsonify({"error": "Invalid department identifier"}), 400

    if request.method == "GET":
        doc = db.departments.find_one({"_id": obj_id}) or {}
        return jsonify({
            "settings": doc.get("operational_settings") or {},
            "department_name": doc.get("department_name") or dept.get("department_name"),
        }), 200

    data = request.get_json(silent=True) or {}
    existing = (db.departments.find_one({"_id": obj_id}) or {}).get("operational_settings") or {}

    allowed_int_keys = ["personnel_on_duty", "vehicles_available", "operational_units", "active_zones"]
    updated = dict(existing)

    for key in allowed_int_keys:
        if key in data:
            val = data[key]
            if val is None or val == "":
                updated.pop(key, None)
            else:
                try:
                    updated[key] = max(0, int(val))
                except (TypeError, ValueError):
                    return jsonify({"error": f"Invalid numeric value for {key}"}), 400

    if "service_zones" in data and isinstance(data["service_zones"], list):
        updated["service_zones"] = [str(z).strip() for z in data["service_zones"] if str(z).strip()][:20]

    if "facilities" in data and isinstance(data["facilities"], list):
        updated["facilities"] = [str(f).strip() for f in data["facilities"] if str(f).strip()][:20]

    if "email_notifications" in data:
        updated["email_notifications"] = bool(data["email_notifications"])

    if "critical_escalation_alerts" in data:
        updated["critical_escalation_alerts"] = bool(data["critical_escalation_alerts"])

    if "auto_refresh_seconds" in data:
        try:
            updated["auto_refresh_seconds"] = max(15, min(300, int(data["auto_refresh_seconds"])))
        except (TypeError, ValueError):
            pass

    now = datetime.datetime.now(datetime.timezone.utc)
    db.departments.update_one(
        {"_id": obj_id},
        {"$set": {"operational_settings": updated, "updated_at": now}},
    )
    return jsonify({"message": "Department settings saved", "settings": updated}), 200
