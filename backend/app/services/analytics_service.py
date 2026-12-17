from backend.app.extensions import Database, serialize_doc

SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
STATUS_ORDER = [
    "SUBMITTED", "UNDER_REVIEW", "ASSIGNED", "ACCEPTED",
    "IN_PROGRESS", "ON_HOLD", "RESOLVED", "CLOSED"
]

class AnalyticsService:
    @staticmethod
    def get_dashboard_summary():
        """
        Retrieves top-level KPIs strictly filtering out training data.
        """
        db = Database.get_db()
        if db is None:
            return {
                "total": 0, "pending": 0, "under_review": 0, "assigned": 0,
                "in_progress": 0, "high_priority": 0, "critical": 0, "resolved": 0
            }

        live_base = {"is_training_data": False, "record_type": "LIVE"}

        total = db.complaints.count_documents(live_base)
        pending = db.complaints.count_documents({**live_base, "status": "SUBMITTED"})
        under_review = db.complaints.count_documents({**live_base, "status": "UNDER_REVIEW"})
        emergency_review = db.complaints.count_documents({**live_base, "status": "EMERGENCY_REVIEW"})
        assigned = db.complaints.count_documents({**live_base, "status": "ASSIGNED"})
        in_progress = db.complaints.count_documents({**live_base, "status": {"$in": ["ACCEPTED", "IN_PROGRESS"]}})
        awaiting_review = db.complaints.count_documents({**live_base, "status": "AWAITING_SUPER_ADMIN_REVIEW"})
        shared_count = db.complaints.count_documents({**live_base, "routing_strategy": "SHARED"})
        high_priority = db.complaints.count_documents({**live_base, "priority": {"$in": ["HIGH", "VERY HIGH", "CRITICAL"]}})
        critical = db.complaints.count_documents({**live_base, "severity": "CRITICAL"})
        resolved = db.complaints.count_documents({**live_base, "status": {"$in": ["RESOLVED", "CLOSED"]}})

        resolution_rate = round((resolved / total * 100) if total > 0 else 0, 1)

        return {
            "total": total,
            "pending": pending,
            "under_review": under_review,
            "emergency_review": emergency_review,
            "assigned": assigned,
            "in_progress": in_progress,
            "awaiting_review": awaiting_review,
            "shared_count": shared_count,
            "high_priority": high_priority,
            "critical": critical,
            "resolved": resolved,
            "resolution_rate": resolution_rate
        }

    @staticmethod
    def get_breakdowns():
        """
        Aggregates distribution metrics using MongoDB pipelines, strictly excluding training records.
        """
        db = Database.get_db()
        if db is None:
            return {}

        match_live = {"$match": {"is_training_data": False, "record_type": "LIVE"}}

        def aggregate_field(field_name):
            pipeline = [
                match_live,
                {"$group": {"_id": f"${field_name}", "count": {"$sum": 1}}},
                {"$sort": {"count": -1}}
            ]
            results = list(db.complaints.aggregate(pipeline))
            return [{"name": (r["_id"] or "Unclassified"), "value": r["count"]} for r in results]

        by_department = aggregate_field("department")
        by_category = aggregate_field("category")
        by_severity = aggregate_field("severity")
        by_priority = aggregate_field("priority")
        by_urgency = aggregate_field("urgency")
        by_status = aggregate_field("status")

        # Department performance (resolved vs active)
        dept_pipeline = [
            match_live,
            {
                "$group": {
                    "_id": "$department",
                    "total": {"$sum": 1},
                    "resolved": {"$sum": {"$cond": [{"$in": ["$status", ["RESOLVED", "CLOSED"]]}, 1, 0]}},
                    "active": {"$sum": {"$cond": [{"$in": ["$status", ["ASSIGNED", "ACCEPTED", "IN_PROGRESS"]]}, 1, 0]}}
                }
            },
            {"$sort": {"total": -1}}
        ]
        dept_performance = list(db.complaints.aggregate(dept_pipeline))
        formatted_dept_perf = [
            {
                "department": d["_id"] or "Unassigned",
                "total": d["total"],
                "resolved": d["resolved"],
                "active": d["active"],
                "resolution_pct": round((d["resolved"] / d["total"] * 100) if d["total"] > 0 else 0, 1)
            }
            for d in dept_performance
        ]

        # Location hotspots
        hotspot_pipeline = [
            match_live,
            {"$group": {"_id": "$location.area", "count": {"$sum": 1}, "city": {"$first": "$location.city"}}},
            {"$sort": {"count": -1}},
            {"$limit": 10}
        ]
        hotspots = list(db.complaints.aggregate(hotspot_pipeline))
        formatted_hotspots = [
            {"area": h["_id"] or "Central Zone", "city": h.get("city", ""), "complaints": h["count"]}
            for h in hotspots
        ]

        return {
            "by_department": by_department,
            "by_category": by_category,
            "by_severity": by_severity,
            "by_priority": by_priority,
            "by_urgency": by_urgency,
            "by_status": by_status,
            "department_performance": formatted_dept_perf,
            "location_hotspots": formatted_hotspots
        }

    @staticmethod
    def get_department_insights():
        """
        Returns department-wise live complaints along with per-department
        category, severity, and status distributions for graphing.
        Strictly filters out training data.
        """
        db = Database.get_db()
        if db is None:
            return {
                "departments": [],
                "severity_chart": [],
                "status_chart": [],
                "category_chart": [],
                "overall_status": [],
                "overall_severity": []
            }

        dept_docs = list(db.departments.find({}, {"department_name": 1}).sort("department_name", 1))
        dept_map = {}

        def _ensure_dept(name: str):
            key = name or "Unassigned"
            if key not in dept_map:
                dept_map[key] = {
                    "department": key,
                    "total": 0,
                    "categories": {},
                    "severities": {s: 0 for s in SEVERITY_ORDER},
                    "statuses": {st: 0 for st in STATUS_ORDER},
                    "complaints": []
                }
            return dept_map[key]

        for d in dept_docs:
            _ensure_dept(d.get("department_name"))

        live_filter = {"is_training_data": False, "record_type": "LIVE"}
        projection = {
            "complaint_id": 1,
            "title": 1,
            "translated_title_en": 1,
            "original_language": 1,
            "translated_text_en": 1,
            "department": 1,
            "category": 1,
            "subcategory": 1,
            "severity": 1,
            "priority": 1,
            "urgency": 1,
            "status": 1,
            "location.address": 1,
            "created_at": 1
        }
        complaints = list(db.complaints.find(live_filter, projection).sort("created_at", -1))

        overall_categories = {}
        overall_severities = {s: 0 for s in SEVERITY_ORDER}
        overall_statuses = {st: 0 for st in STATUS_ORDER}

        for c in complaints:
            dept_name = c.get("department") or "Unassigned"
            cat = c.get("category") or "Unclassified"
            sev = (c.get("severity") or "MEDIUM").upper()
            st = (c.get("status") or "SUBMITTED").upper()

            bucket = _ensure_dept(dept_name)
            bucket["total"] += 1
            bucket["categories"][cat] = bucket["categories"].get(cat, 0) + 1
            bucket["severities"][sev] = bucket["severities"].get(sev, 0) + 1
            bucket["statuses"][st] = bucket["statuses"].get(st, 0) + 1

            overall_categories[cat] = overall_categories.get(cat, 0) + 1
            overall_severities[sev] = overall_severities.get(sev, 0) + 1
            overall_statuses[st] = overall_statuses.get(st, 0) + 1

            if len(bucket["complaints"]) < 50:
                bucket["complaints"].append(serialize_doc(c))

        departments_list = []
        severity_chart = []
        status_chart = []

        for dept_name in sorted(dept_map.keys()):
            b = dept_map[dept_name]
            cat_list = sorted(
                [{"name": k, "value": v} for k, v in b["categories"].items()],
                key=lambda x: x["value"],
                reverse=True
            )
            sev_list = [{"name": k, "value": b["severities"].get(k, 0)} for k in SEVERITY_ORDER]
            st_list = [{"name": k, "value": b["statuses"].get(k, 0)} for k in STATUS_ORDER]

            departments_list.append({
                "department": dept_name,
                "total": b["total"],
                "by_category": cat_list,
                "by_severity": sev_list,
                "by_status": st_list,
                "complaints": b["complaints"]
            })

            severity_chart.append({
                "department": dept_name,
                "total": b["total"],
                **{k: b["severities"].get(k, 0) for k in SEVERITY_ORDER}
            })

            status_chart.append({
                "department": dept_name,
                "total": b["total"],
                **{k: b["statuses"].get(k, 0) for k in STATUS_ORDER}
            })

        category_chart = sorted(
            [{"name": k, "value": v} for k, v in overall_categories.items()],
            key=lambda x: x["value"],
            reverse=True
        )

        return {
            "departments": departments_list,
            "severity_chart": severity_chart,
            "status_chart": status_chart,
            "category_chart": category_chart,
            "overall_severity": [{"name": k, "value": overall_severities.get(k, 0)} for k in SEVERITY_ORDER],
            "overall_status": [{"name": k, "value": overall_statuses.get(k, 0)} for k in STATUS_ORDER]
        }
