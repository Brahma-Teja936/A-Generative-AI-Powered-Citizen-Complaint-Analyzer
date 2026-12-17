import datetime
from backend.config import Config
from backend.app.extensions import Database
from backend.app.ml.predictor import MLPredictor
from backend.app.ai.translator import translate_to_english
from backend.app.ai.groq_client import GroqService, VALID_DEPARTMENTS, NO_SECONDARY_DEPARTMENT
from backend.app.ai.duplicate_detector import check_duplicate_complaints

SEVEN_DEPARTMENTS = set(VALID_DEPARTMENTS)
NO_SECONDARY_DEPT = NO_SECONDARY_DEPARTMENT
RAW_EMERGENCY_MARKERS = (
    "fire", "blast", "explosion", "live wire", "11kv", "cylinder", "trapped",
    "electrocution", "short circuit", "sparking", "building collapse",
    "మంటలు", "కరెంట్", "ప్రాణాపాయం", "ఆగ్", "आग", "बिजली", "धमाका",
)


def _normalize_dept_name(name: str):
    if not name:
        return None
    low = str(name).strip().lower()
    if low in {"", "none", "null", "n/a", "no secondary department", "no_secondary_department"}:
        return None
    for valid in SEVEN_DEPARTMENTS:
        if valid.lower() == low:
            return valid
    return None


def _compute_recommended_strategy(
    *,
    primary_dept: str,
    secondary_dept: str,
    has_secondary: bool,
    relationship: str,
    urgency: str,
    severity: str,
    primary_conf: float,
    sec_conf: float,
    is_low_confidence: bool,
) -> str:
    urg_up = str(urgency or "").strip().upper()
    sev_up = str(severity or "").strip().upper()
    is_crit_urg = urg_up in {"CRITICAL", "IMMEDIATE"}
    is_high_sev = sev_up in set(getattr(Config, "CRITICAL_SHARED_SEVERITY_LEVELS", ("HIGH", "CRITICAL")))
    prim_thresh = float(getattr(Config, "SHARED_PRIMARY_CONFIDENCE_THRESHOLD", Config.AI_CONFIDENCE_THRESHOLD))
    sec_thresh = float(getattr(Config, "SHARED_SECONDARY_CONFIDENCE_THRESHOLD", 0.70))

    if is_low_confidence or not primary_dept or primary_conf < prim_thresh:
        return "EMERGENCY_REVIEW" if is_crit_urg else "SUPER_ADMIN_REVIEW"

    if (
        relationship == "SHARED"
        and has_secondary
        and is_crit_urg
        and is_high_sev
        and sec_conf >= sec_thresh
    ):
        return "AUTOMATIC_SHARED"

    if relationship == "SHARED" and has_secondary:
        if is_crit_urg and is_high_sev and sec_conf < sec_thresh:
            return "EMERGENCY_REVIEW"
        return "SUPER_ADMIN_SHARED"

    if relationship == "SEQUENTIAL" and has_secondary and is_crit_urg:
        return "AUTOMATIC_SEQUENTIAL"

    if is_crit_urg or urg_up in {"VERY HIGH", "VERY_HIGH"}:
        return "AUTOMATIC_PRIMARY"

    return "SUPER_ADMIN_REVIEW"


def run_ai_complaint_pipeline(raw_text: str, complaint_id: str = None, location: dict = None, title: str = "") -> dict:
    """
    Complete AI Analysis Pipeline:
    1. Language Detection & English Translation (Original text preserved immutably)
    2. ML Classification (TF-IDF + XGBoost) across 6 targets
    3. Generative AI Contextual Enrichment & Multi-Department Responsibility Classification (Groq LLM + dynamic fallback)
    4. Duplicate Complaint Similarity Analysis
    5. Emergency, Uncertainty & Risk Identification
    6. Prediction persistence to model_predictions collection
    """
    # Step 1: Multilingual Translation (translate description & title independently)
    trans_result = translate_to_english(raw_text, GroqService.call_text)
    desc_en = trans_result.get("translated_text_en") or raw_text

    title_en = title
    title_review_req = False
    if title and title.strip():
        title_trans = translate_to_english(title, GroqService.call_text)
        title_en = title_trans.get("translated_text_en") or title
        title_review_req = bool(title_trans.get("review_required", False))
        if trans_result.get("original_language") == "en" and title_trans.get("original_language") not in ("en", None):
            trans_result["original_language"] = title_trans["original_language"]
            if trans_result.get("translation_source") == "DIRECT":
                trans_result["translation_source"] = title_trans.get("translation_source", "DIRECT")
                trans_result["translation_status"] = title_trans.get("translation_status", "SUCCESS")
                trans_result["translation_provider"] = title_trans.get("translation_provider", "DIRECT")
                trans_result["translation_confidence"] = title_trans.get("translation_confidence", 0.85)
                trans_result["is_ai_generated"] = title_trans.get("is_ai_generated", True)
    trans_result["translated_title_en"] = title_en
    trans_result["review_required"] = bool(trans_result.get("review_required") or title_review_req)

    processed_text = f"{title_en}. {desc_en}".strip(". ") if title_en else desc_en
    orig_combined = f"{title}. {raw_text}".strip(". ") if title else raw_text
    orig_lang = trans_result.get("original_language", "en")

    # Step 2: TF-IDF + XGBoost Classification
    predictor = MLPredictor.get_instance()
    ml_res = predictor.predict(processed_text)

    # Step 3: Groq LLM / Dynamic Responsibility Analysis
    llm_res = GroqService.analyze_complaint(
        processed_text,
        ml_res,
        original_text=orig_combined,
        original_language=orig_lang,
    )

    # Step 4: Reconcile Primary & Secondary Department + Confidence + Severity/Urgency
    ml_primary = _normalize_dept_name(ml_res.get("department"))
    llm_primary = _normalize_dept_name(llm_res.get("primary_department"))
    per_target = dict(ml_res.get("per_target_confidence") or {})
    ml_dept_conf = float(per_target.get("department", ml_res.get("confidence", 0.5)) or 0.5)

    try:
        llm_prim_conf = float(llm_res.get("primary_department_confidence") or 0.0)
    except (TypeError, ValueError):
        llm_prim_conf = 0.0

    # Prefer contextual/LLM primary department when ML confidence is weak or contextual signal is authoritative
    if llm_primary and (llm_prim_conf >= 0.72 or ml_dept_conf < Config.AI_CONFIDENCE_THRESHOLD or not ml_primary):
        primary_dept = llm_primary
        primary_conf = round(max(llm_prim_conf, ml_dept_conf if ml_primary == llm_primary else llm_prim_conf), 4)
    elif ml_primary:
        primary_dept = ml_primary
        primary_conf = round(ml_dept_conf, 4)
    else:
        primary_dept = ml_res.get("department") or "Public Safety & Police"
        primary_conf = round(min(ml_dept_conf, 0.55), 4)

    # Secondary department evaluation
    raw_secondary = llm_res.get("secondary_department")
    sec_norm = _normalize_dept_name(raw_secondary)
    if not sec_norm or (primary_dept and sec_norm.lower() == str(primary_dept).lower()):
        secondary_dept = NO_SECONDARY_DEPT
        has_secondary = False
        sec_conf = 0.0
    else:
        secondary_dept = sec_norm
        has_secondary = True
        try:
            sec_conf = round(float(llm_res.get("secondary_department_confidence") or 0.0), 4)
        except (TypeError, ValueError):
            sec_conf = 0.0
        if sec_conf <= 0.0:
            sec_conf = 0.75

    rel_raw = str(
        llm_res.get("responsibility_type")
        or llm_res.get("responsibility_relationship")
        or ""
    ).strip().upper()

    if not has_secondary:
        relationship = "PRIMARY_ONLY"
        simultaneous_work = False
    elif rel_raw in {"SHARED", "SEQUENTIAL", "PRIMARY_ONLY"}:
        relationship = rel_raw if rel_raw != "PRIMARY_ONLY" else "SEQUENTIAL"
        simultaneous_work = (relationship == "SHARED")
    else:
        simultaneous_work = bool(llm_res.get("simultaneous_work_required"))
        relationship = "SHARED" if simultaneous_work else "SEQUENTIAL"

    # Reconcile category, severity, priority, urgency
    category = llm_res.get("complaint_category") or ml_res.get("category")
    severity = str(llm_res.get("severity") or ml_res.get("severity") or "MEDIUM").strip().upper()
    priority = str(llm_res.get("priority") or ml_res.get("priority") or "MEDIUM").strip().upper()
    urgency = str(llm_res.get("urgency") or ml_res.get("urgency") or "WITHIN 3 DAYS").strip().upper()

    # Step 5: Duplicate Detection (using reconciled category)
    coords = location.get("coordinates") if isinstance(location, dict) else None
    duplicates = check_duplicate_complaints(
        complaint_text=processed_text,
        location_coords=coords,
        category=category
    )

    # Reconcile overall confidence & low-confidence flag
    per_target["department"] = primary_conf
    if llm_res.get("primary_confident") is False:
        overall_conf = round(min(float(ml_res.get("confidence", 0.5)), primary_conf), 4)
        is_low_conf = True
    elif llm_prim_conf >= 0.75 and primary_conf >= Config.AI_CONFIDENCE_THRESHOLD:
        overall_conf = round(max(float(ml_res.get("confidence", 0.65)), primary_conf), 4)
        is_low_conf = overall_conf < Config.AI_CONFIDENCE_THRESHOLD
    else:
        overall_conf = round(float(ml_res.get("confidence", primary_conf)), 4)
        is_low_conf = bool(ml_res.get("is_low_confidence", overall_conf < Config.AI_CONFIDENCE_THRESHOLD))

    raw_combined_lower = f"{title} {raw_text} {processed_text}".lower()
    explicit_non_emergency = any(
        cue in raw_combined_lower
        for cue in ("no immediate emergency", "not an emergency", "non-emergency", "without immediate danger")
    )
    raw_emergency_hit = (not explicit_non_emergency) and any(
        marker in raw_combined_lower for marker in RAW_EMERGENCY_MARKERS
    )

    is_emergency = (not explicit_non_emergency) and (
        (severity == "CRITICAL")
        or (llm_res.get("safety_risk") == "CRITICAL")
        or raw_emergency_hit
        or (urgency in {"IMMEDIATE", "CRITICAL"} and severity != "LOW" and not is_low_conf)
    )

    primary_resp = llm_res.get("primary_department_responsibility") or (
        f"{primary_dept} holds primary operational responsibility for this complaint."
    )
    secondary_resp = (
        llm_res.get("secondary_department_responsibility")
        if has_secondary
        else None
    )
    if has_secondary and not secondary_resp:
        secondary_resp = f"{secondary_dept} holds independent {relationship.lower()} responsibility."

    recommended_strategy = llm_res.get("recommended_assignment_strategy") or _compute_recommended_strategy(
        primary_dept=primary_dept,
        secondary_dept=secondary_dept,
        has_secondary=has_secondary,
        relationship=relationship,
        urgency=urgency,
        severity=severity,
        primary_conf=primary_conf,
        sec_conf=sec_conf,
        is_low_confidence=is_low_conf,
    )
    # Recompute strategy deterministically so backend conditions stay strictly aligned
    recommended_strategy = _compute_recommended_strategy(
        primary_dept=primary_dept,
        secondary_dept=secondary_dept,
        has_secondary=has_secondary,
        relationship=relationship,
        urgency=urgency,
        severity=severity,
        primary_conf=primary_conf,
        sec_conf=sec_conf,
        is_low_confidence=is_low_conf,
    )

    # Combine structured report
    ai_report = {
        "complaint_category": category,
        "subcategory": ml_res.get("subcategory"),
        "primary_department": primary_dept,
        "primary_department_confidence": round(primary_conf, 4),
        "primary_confidence_score": round(primary_conf, 4),
        "primary_department_responsibility": primary_resp,
        "secondary_department": secondary_dept,
        "secondary_department_confidence": sec_conf,
        "secondary_confidence_score": sec_conf,
        "secondary_department_responsibility": secondary_resp,
        "has_secondary_department": has_secondary,
        "responsibility_type": relationship,
        "responsibility_relationship": relationship,
        "simultaneous_work_required": simultaneous_work,
        "recommended_assignment_strategy": recommended_strategy,
        "relationship_explanation": llm_res.get("relationship_explanation") or llm_res.get("multi_issue_explanation") or (
            f"Primary responsibility rests with {primary_dept}." if not has_secondary
            else f"{primary_dept} and {secondary_dept} ({relationship.title()} responsibility)."
        ),
        "multiple_issues_detected": bool(llm_res.get("multiple_issues_detected") and has_secondary),
        "multi_issue_explanation": llm_res.get("multi_issue_explanation") if has_secondary else None,
        "severity": severity,
        "priority": priority,
        "urgency": urgency,
        "safety_risk": "CRITICAL" if raw_emergency_hit and llm_res.get("safety_risk") != "CRITICAL" else llm_res.get("safety_risk", "LOW"),
        "public_impact": llm_res.get("public_impact", "LOW"),
        "potentially_affected_people": llm_res.get("affected_people_estimate", "Unknown"),
        "affected_groups": llm_res.get("affected_groups", "General Public"),
        "issue_type": ml_res.get("subcategory"),
        "recommended_action": llm_res.get("recommended_action"),
        "recommended_response_time": llm_res.get("recommended_response_time"),
        "ai_summary": llm_res.get("summary"),
        "ai_confidence": overall_conf,
        "per_target_confidence": per_target,
        "is_low_confidence": is_low_conf,
        "confidence_warning": "AI classification confidence is low. Manual review recommended." if is_low_conf else ml_res.get("warning"),
        "translation_review_required": bool(trans_result.get("review_required")),
        "translation_confidence": trans_result.get("translation_confidence", 1.0),
        "complaint_validity": "VALID",
        "duplicate_score": duplicates[0]["similarity_score"] if duplicates else 0.0,
        "possible_duplicates": duplicates,
        "escalation_risk": "HIGH" if is_emergency else "LOW",
        "citizen_impact": llm_res.get("citizen_impact"),
        "infrastructure_impact": llm_res.get("infrastructure_impact"),
        "health_risk": llm_res.get("health_risk"),
        "environmental_risk": llm_res.get("environmental_risk"),
        "sentiment": llm_res.get("sentiment", "NEUTRAL"),
        "is_critical_emergency": is_emergency,
        "raw_emergency_detected": raw_emergency_hit,
        "model_version": ml_res.get("model_version"),
        "prediction_source": f"{ml_res.get('prediction_source')} + CivicAI Responsibility Engine",
    }

    # Step 6: Persist into model_predictions collection if complaint_id is provided
    db = Database.get_db()
    if db is not None and complaint_id:
        try:
            db.model_predictions.insert_one({
                "complaint_id": complaint_id,
                "model_name": "XGBoost + Groq Multi-Agent Pipeline",
                "model_version": ml_res.get("model_version"),
                "prediction": ai_report,
                "confidence": overall_conf,
                "created_at": datetime.datetime.now(datetime.timezone.utc)
            })
        except Exception as e:
            print(f"[CivicAI Model Predictions Log Error] {e}")

    return {
        "translation": trans_result,
        "ai_report": ai_report
    }
