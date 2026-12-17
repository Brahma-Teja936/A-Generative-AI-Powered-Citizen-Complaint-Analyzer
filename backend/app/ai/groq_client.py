import json
import re
from backend.config import Config

try:
    from groq import Groq
except ImportError:
    Groq = None

VALID_DEPARTMENTS = (
    "Fire & Emergency Services",
    "Electricity & Power",
    "Public Safety & Police",
    "Roads & Infrastructure",
    "Water Supply & Sewerage",
    "Public Health & Sanitation",
    "Town Planning & Parks",
)

NO_SECONDARY_DEPARTMENT = "No Secondary Department"

# Address-only tokens that should not trigger road-repair responsibility by themselves
_ADDRESS_ROAD_PATTERN = re.compile(
    r"\b(?:road\s*(?:no\.?|number|#)?\s*\d+|main\s+road|cross\s+road|x\s+roads?|ring\s+road)\b",
    re.IGNORECASE,
)

# Phrases indicating explicit non-emergency status
_NON_EMERGENCY_CUES = (
    "no immediate emergency",
    "not an emergency",
    "non-emergency",
    "no danger to life",
    "routine maintenance",
    "no urgent hazard",
    "without immediate danger",
)

# Phrases indicating a single department has sole responsibility
_EXCLUSIVITY_CUES = (
    "isolated area",
    "no other department",
    "only one department",
    "no secondary department",
    "sole operational responsibility",
)

# Phrases indicating sequential dependency between departments
_SEQUENTIAL_CUES = (
    "before ",
    "after ",
    "first ",
    " then ",
    "once ",
    "prior to",
    "subsequently",
    "followed by",
    "stage 1",
    "stage 2",
)

_DEPARTMENT_PROFILES = {
    "Fire & Emergency Services": {
        "category": "Fire & Disaster",
        "strong_patterns": [
            r"\b(?:building|house|residential|commercial|warehouse|factory|shop|apartment|vehicle|transformer)\s+(?:has\s+)?(?:caught\s+)?fire\b",
            r"\bcaught\s+fire\b",
            r"\bfire\s+(?:is\s+)?(?:spreading|raging|broke\s+out|engulfing)\b",
            r"\b(?:explosion|blast|lpg|gas\s+leak(?:age)?|cylinder\s+leak|chemical\s+spill)\b",
            r"\b(?:fire\s+rescue|firefighters?|flames|blaze|building\s+collapse)\b",
        ],
        "moderate_patterns": [
            r"\bfire\b",
            r"\bsmoke\b",
            r"\bburning\b",
            r"\btrapped\s+inside\b",
        ],
        "responsibility": (
            "Control and extinguish the fire, rescue any trapped individuals, "
            "prevent fire spread, and coordinate emergency hazard containment."
        ),
        "action": "Dispatch fire suppression and emergency rescue units immediately.",
    },
    "Public Safety & Police": {
        "category": "Civic Safety & Law",
        "strong_patterns": [
            r"\bsurrounding\s+residents\s+(?:are\s+)?in\s+danger\b",
            r"\bresidents\s+(?:are\s+)?in\s+danger\b",
            r"\bpeople\s+(?:may\s+be\s+|are\s+)?trapped\b",
            r"\b(?:evacuat(?:e|ion)|crowd\s+control|traffic\s+control|perimeter\s+security|cordon\s+off)\b",
            r"\b(?:violent|mob|riot|robbery|theft|thefts|assault|crime|law\s+and\s+order|stampede)\b",
            r"\bpublic\s+(?:safety|order|access\s+restriction|panic)\b",
            r"\b(?:blocking\s+(?:emergency|hospital)|ambulance\s+access)\b",
        ],
        "moderate_patterns": [
            r"\bpolice\b",
            r"\bcrowded\b",
            r"\bsurrounding\s+(?:residents|buildings|houses|public|area)\b",
            r"\b(?:danger\s+to\s+(?:life|public|residents|citizens)|major\s+accident)\b",
        ],
        "responsibility": (
            "Secure the surrounding perimeter, manage crowds and traffic, assist with "
            "evacuation and public access restrictions, and maintain public safety."
        ),
        "action": "Deploy public safety officers to secure the perimeter, manage crowds/traffic, and assist evacuation.",
    },
    "Electricity & Power": {
        "category": "Power Infrastructure",
        "strong_patterns": [
            r"\b(?:underground|overhead|electrical|power|feeder)\s+cable\b",
            r"\b(?:live\s+wire|high\s+voltage|11\s*kv|440\s*v|short\s+circuit|electrocution)\b",
            r"\b(?:transformer|substation|electric\s+pole|power\s+(?:line|outage|grid)|meter\s+box)\b",
            r"\bstreetlights?\b",
        ],
        "moderate_patterns": [
            r"\belectric(?:al|ity)?\b",
            r"\bsparking\b",
            r"\barcing\b",
            r"\bblackout\b",
            r"\bwire\s+snapped\b",
        ],
        "responsibility": (
            "Isolate affected electrical circuits, de-energize hazardous power lines, "
            "and repair damaged cables, transformers, or lighting infrastructure."
        ),
        "action": "Dispatch electrical line crew to isolate the circuit and repair damaged power infrastructure.",
    },
    "Roads & Infrastructure": {
        "category": "Road Maintenance",
        "strong_patterns": [
            r"\broad\s+excavation\b",
            r"\b(?:damaged|erod(?:ed|ing)|caved\s+in|collapsed|restor(?:e|es|ing))\s+(?:the\s+|a\s+|an\s+arterial\s+)?road\b",
            r"\bpotholes?\b",
            r"\b(?:asphalt|pavement|road\s+(?:collapse|surface|divider|repair)|footpath|bridge|speed\s+breaker|traffic\s+signal)\b",
            r"\bexcavation\b",
        ],
        "moderate_patterns": [
            r"\btrench(?:ing)?\b",
            r"\bcrater\b",
            r"\bsignage\s+damage\b",
            r"\bblocked\s+road\b",
        ],
        "responsibility": (
            "Secure civil roadway/excavation hazards, inspect structural surface damage, "
            "and restore road pavement and infrastructure safely."
        ),
        "action": "Deploy civil engineering crew to secure the roadway/excavation and restore damaged surfaces.",
    },
    "Water Supply & Sewerage": {
        "category": "Water & Drainage",
        "strong_patterns": [
            r"\b(?:water\s+pipeline|pipeline\s+(?:leak|burst)|pipe\s+burst|water\s+main)\b",
            r"\b(?:drinking\s+water|potable\s+water|water\s+(?:shortage|supply)|low\s+pressure)\b",
            r"\b(?:sewage|sewerage|open\s+manhole|manhole\s+cover|open\s+borewell)\b",
        ],
        "moderate_patterns": [
            r"\bpipeline\b",
            r"\bdrain(?:age)?\b",
            r"\bleak(?:ing|age)?\b",
            r"\bwater\s+flooding\b",
        ],
        "responsibility": (
            "Shut off and isolate affected pipeline valves, repair water or sewerage line "
            "leaks/blockages, and restore safe water and drainage flow."
        ),
        "action": "Dispatch pipeline maintenance unit to isolate valves and repair water/sewerage infrastructure.",
    },
    "Public Health & Sanitation": {
        "category": "Sanitation & Hygiene",
        "strong_patterns": [
            r"\b(?:garbage|trash|solid\s+waste|biomedical\s+waste|hospital\s+waste|animal\s+carcass)\b",
            r"\b(?:mosquito\s+breeding|dengue|malaria|diseases?\s+spreading|falling\s+sick|epidemic)\b",
            r"\b(?:public\s+toilet|stagnant\s+water|foul\s+smell|garbage\s+burning)\b",
        ],
        "moderate_patterns": [
            r"\bsanitation\b",
            r"\bcontaminated\b",
            r"\bwaste\b",
            r"\bhygiene\b",
        ],
        "responsibility": (
            "Clear accumulated waste or biological hazards, perform sanitization and "
            "vector control, and mitigate public health risks."
        ),
        "action": "Deploy sanitation crew, waste clearance vehicles, and public health disinfection unit.",
    },
    "Town Planning & Parks": {
        "category": "Parks & Urban Planning",
        "strong_patterns": [
            r"\b(?:public\s+park|community\s+park|neighborhood\s+park|park\s+bench|playground)\b",
            r"\b(?:overgrown\s+grass|grass\s+in\s+a?\s*(?:public\s+)?park|lawn|tree\s+trimming|fallen\s+tree)\b",
            r"\b(?:encroachment|illegal\s+hoarding|unsafe\s+construction|zoning|building\s+permit)\b",
        ],
        "moderate_patterns": [
            r"\bpark\b",
            r"\bgrass\b",
            r"\bbenches\b",
            r"\bgardens?\b",
        ],
        "responsibility": (
            "Inspect municipal park grounds or urban planning site and execute landscaping, "
            "facility maintenance, or zoning remediation."
        ),
        "action": "Dispatch parks & urban planning maintenance team to inspect and remediate the site.",
    },
}


def _strip_address_roads(text: str) -> str:
    """Remove address-like road references so 'Road 36' does not falsely imply road damage."""
    return _ADDRESS_ROAD_PATTERN.sub(" ", text or "")


def _is_dept_exclusively_named(text_low: str, dept_name: str) -> bool:
    escaped = re.escape(dept_name.lower())
    return bool(re.search(rf"\bonly\s+{escaped}\b", text_low))


def _score_department_responsibilities(text_en: str, original_text: str = "") -> dict:
    """
    Dynamically evaluates each of the 7 municipal departments for independent operational
    responsibility based on incident facts, infrastructure, and safety risks.
    """
    combined = f"{text_en or ''} {original_text or ''}".strip()
    low = combined.lower()
    road_clean_low = _strip_address_roads(low)

    scores = {}
    matched_signals = {}

    for dept, profile in _DEPARTMENT_PROFILES.items():
        haystack = road_clean_low if dept == "Roads & Infrastructure" else low
        strong_hits = 0
        moderate_hits = 0
        for pat in profile["strong_patterns"]:
            if re.search(pat, haystack, flags=re.IGNORECASE):
                strong_hits += 1
        for pat in profile["moderate_patterns"]:
            if re.search(pat, haystack, flags=re.IGNORECASE):
                moderate_hits += 1

        # Avoid counting bare 'gas' or 'smoke' as fire if not paired with hazard, or 'water' alone without pipeline/leak
        if strong_hits == 0 and moderate_hits == 0:
            score = 0.0
        else:
            raw_score = 0.56 + min(0.32, strong_hits * 0.22) + min(0.18, moderate_hits * 0.09)
            # Boost when multiple independent strong signals confirm operational role
            if strong_hits >= 2:
                raw_score = max(raw_score, 0.90)
            elif strong_hits == 1 and moderate_hits >= 1:
                raw_score = max(raw_score, 0.85)
            elif strong_hits == 1:
                raw_score = max(raw_score, 0.80)
            else:
                # Moderate hits only (e.g. single word like 'fire' or 'grass')
                raw_score = 0.74 if moderate_hits >= 2 else 0.66
            score = round(min(0.97, raw_score), 4)

        scores[dept] = score
        matched_signals[dept] = {"strong": strong_hits, "moderate": moderate_hits}

    # Contextual check: "spreading rapidly" + fire in a residential/apartment/commercial/multi-unit building
    # implies trapped/evacuation/perimeter safety risks even if only "surrounding residents" or "people trapped" is stated.
    if scores["Public Safety & Police"] > 0 and scores["Public Safety & Police"] < 0.82:
        if any(w in low for w in ("danger", "trapped", "residents", "evacuat", "crowd", "traffic", "cordon")):
            scores["Public Safety & Police"] = max(scores["Public Safety & Police"], 0.85)

    # Guard: If Roads & Infrastructure was only matched via "excavation" without road/street/pavement context, keep modest unless road is affected
    if scores["Roads & Infrastructure"] > 0 and "excavation" in low and "road" not in road_clean_low and "street" not in road_clean_low:
        scores["Roads & Infrastructure"] = min(scores["Roads & Infrastructure"], 0.72)

    return {"scores": scores, "signals": matched_signals}


class GroqService:
    _client = None

    @classmethod
    def get_client(cls):
        if cls._client is None and Config.GROQ_API_KEY and Groq is not None:
            try:
                cls._client = Groq(api_key=Config.GROQ_API_KEY)
            except Exception as e:
                print(f"[CivicAI Groq Warning] Client init failed: {e}")
                cls._client = None
        return cls._client

    @classmethod
    def call_text(cls, system_prompt: str, user_prompt: str) -> str:
        """Standard text generation call."""
        client = cls.get_client()
        if not client:
            return ""
        try:
            chat_completion = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                model=Config.GROQ_MODEL,
                temperature=0.2,
                max_tokens=600
            )
            return chat_completion.choices[0].message.content
        except Exception as e:
            print(f"[CivicAI Groq Call Error] {e}")
            return ""

    @classmethod
    def analyze_complaint(
        cls,
        complaint_text: str,
        ml_prediction: dict,
        original_text: str = "",
        original_language: str = "en",
    ) -> dict:
        """
        Evaluates the complaint (original + English translation + ML hints) for:
        - Complaint category
        - Primary department + confidence + responsibility explanation
        - Optional Secondary department + confidence + responsibility explanation
        - Urgency, Severity, Priority
        - Responsibility type (PRIMARY_ONLY / SEQUENTIAL / SHARED) & recommended assignment strategy
        - Safety risk, Public impact, Affected people/groups, Sentiment, Summary
        """
        client = cls.get_client()
        if not client:
            return cls._fallback_enrichment(
                complaint_text, ml_prediction, original_text=original_text, original_language=original_language
            )

        system_prompt = (
            "You are CivicAI, an expert municipal emergency triage and multi-department classification engine.\n"
            "Valid departments (ONLY use exact names from this list):\n"
            "- Fire & Emergency Services\n"
            "- Electricity & Power\n"
            "- Public Safety & Police\n"
            "- Roads & Infrastructure\n"
            "- Water Supply & Sewerage\n"
            "- Public Health & Sanitation\n"
            "- Town Planning & Parks\n\n"
            "Classification Rules:\n"
            "1. Evaluate the original complaint text, English translation, incident circumstances, affected infrastructure, "
            "safety risks, and each department's operational responsibilities.\n"
            "2. Do NOT stop after identifying primary_department. Check whether a second distinct department has a genuinely "
            "necessary independent operational responsibility.\n"
            "3. Never force two departments; never include a merely indirectly related department; never return the same department twice.\n"
            "4. If no second department is genuinely needed, return secondary_department: 'No Secondary Department', "
            "secondary_department_confidence: 0.0, secondary_department_responsibility: null, responsibility_type: 'PRIMARY_ONLY'.\n"
            "5. Choose responsibility_type 'SHARED' ONLY when two distinct departments have independently necessary, equally important "
            "responsibilities requiring simultaneous action. Choose 'SEQUENTIAL' when the primary department must complete its work "
            "before the secondary department begins.\n"
            "6. Respect explicit non-emergency phrasing (e.g. 'no immediate emergency') — do NOT assign CRITICAL urgency when negated.\n"
            "7. Return strictly valid JSON without markdown fences or extra text.\n\n"
            "Required JSON fields:\n"
            "{\n"
            '  "complaint_category": "Descriptive category e.g. Fire Emergency & Public Safety",\n'
            '  "primary_department": "Exact primary department name",\n'
            '  "primary_department_confidence": 0.0 to 1.0,\n'
            '  "primary_department_responsibility": "Clear explanation of primary department operational duties",\n'
            '  "secondary_department": "Exact secondary department name or \'No Secondary Department\'",\n'
            '  "secondary_department_confidence": 0.0 to 1.0,\n'
            '  "secondary_department_responsibility": "Clear explanation of secondary department duties, or null",\n'
            '  "urgency": "CRITICAL"|"VERY HIGH"|"WITHIN 24 HOURS"|"WITHIN 3 DAYS"|"WITHIN 7 DAYS"|"ROUTINE",\n'
            '  "severity": "CRITICAL"|"HIGH"|"MEDIUM"|"LOW",\n'
            '  "priority": "CRITICAL"|"VERY HIGH"|"HIGH"|"MEDIUM"|"LOW",\n'
            '  "responsibility_type": "PRIMARY_ONLY"|"SEQUENTIAL"|"SHARED",\n'
            '  "responsibility_relationship": "PRIMARY_ONLY"|"SEQUENTIAL"|"SHARED",\n'
            '  "simultaneous_work_required": true/false,\n'
            '  "recommended_assignment_strategy": "AUTOMATIC_SHARED"|"SUPER_ADMIN_SHARED"|"AUTOMATIC_PRIMARY"|"AUTOMATIC_SEQUENTIAL"|"SUPER_ADMIN_REVIEW",\n'
            '  "relationship_explanation": "Clear explanation of primary vs secondary responsibility and coordination",\n'
            '  "multiple_issues_detected": true/false,\n'
            '  "multi_issue_explanation": "Explanation if multiple departmental roles exist, or null",\n'
            '  "summary": "Brief 1-2 sentence executive summary of the issue.",\n'
            '  "safety_risk": "LOW"|"MEDIUM"|"HIGH"|"CRITICAL",\n'
            '  "public_impact": "LOW"|"MODERATE"|"HIGH"|"CATASTROPHIC",\n'
            '  "affected_people_estimate": "Estimated number e.g. 50-200 residents",\n'
            '  "affected_groups": "Target groups e.g. Residents, Commuters, School children",\n'
            '  "recommended_action": "Actionable step for municipal engineers or emergency crew",\n'
            '  "recommended_response_time": "Timeframe e.g. Immediate or 24 hours",\n'
            '  "citizen_impact": "Specific impact on citizens",\n'
            '  "infrastructure_impact": "Impact on public roads, grid, pipes, buildings",\n'
            '  "health_risk": "Public health consequences",\n'
            '  "environmental_risk": "Environmental harm or contamination",\n'
            '  "sentiment": "NEGATIVE"|"VERY_NEGATIVE"|"URGENT_DISTRESS"|"NEUTRAL"\n'
            "}"
        )

        user_prompt = (
            f"Original Language: {original_language or 'en'}\n"
            f"Original Complaint Text: \"{original_text or complaint_text}\"\n"
            f"English Translated Complaint Text: \"{complaint_text}\"\n"
            f"Local ML Model Hint (may miss unseen phrasing): Department={ml_prediction.get('department')} "
            f"(conf={ml_prediction.get('per_target_confidence', {}).get('department', ml_prediction.get('confidence'))}), "
            f"Category={ml_prediction.get('category')}, Severity={ml_prediction.get('severity')}, "
            f"Priority={ml_prediction.get('priority')}, Urgency={ml_prediction.get('urgency')}."
        )

        try:
            response = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                model=Config.GROQ_MODEL,
                temperature=0.1,
                response_format={"type": "json_object"}
            )
            raw_json = response.choices[0].message.content
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict) and parsed.get("primary_department"):
                return parsed
            return cls._fallback_enrichment(
                complaint_text, ml_prediction, original_text=original_text, original_language=original_language
            )
        except Exception as e:
            print(f"[CivicAI Groq Analysis Fallback] {e}")
            return cls._fallback_enrichment(
                complaint_text, ml_prediction, original_text=original_text, original_language=original_language
            )

    @classmethod
    def _fallback_enrichment(
        cls,
        text: str,
        ml: dict,
        original_text: str = "",
        original_language: str = "en",
    ) -> dict:
        """
        Dynamic responsibility-based NLP analyzer & enrichment when Groq LLM is unavailable.
        Evaluates all 7 departments independently without hardcoding department pair combinations.
        """
        combined = f"{text or ''} {original_text or ''}".strip()
        t = combined.lower()

        eval_res = _score_department_responsibilities(text or "", original_text or "")
        scores = eval_res["scores"]
        signals = eval_res["signals"]

        ml_dept = ml.get("department")
        ml_per_target = ml.get("per_target_confidence") or {}
        ml_dept_conf = float(ml_per_target.get("department", ml.get("confidence", 0.5)) or 0.5)
        ml_severity = str(ml.get("severity") or "MEDIUM").upper()
        ml_urgency = str(ml.get("urgency") or "WITHIN 3 DAYS").upper()
        ml_priority = str(ml.get("priority") or "MEDIUM").upper()

        has_non_emergency_cue = any(cue in t for cue in _NON_EMERGENCY_CUES)
        has_exclusivity_cue = any(cue in t for cue in _EXCLUSIVITY_CUES)
        has_sequential_cue = any(cue in t for cue in _SEQUENTIAL_CUES)

        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        top_dept, top_score = ranked[0]
        second_dept, second_score = ranked[1]

        # Determine primary department dynamically
        if top_score >= 0.66:
            primary_dept = top_dept
            # Blend domain strength with ML agreement when ML agrees
            if ml_dept == primary_dept and ml_dept_conf >= 0.70:
                primary_conf = round(min(0.98, max(top_score, (top_score + ml_dept_conf) / 2.0)), 4)
            else:
                primary_conf = top_score
            primary_confident = True
        elif ml_dept in _DEPARTMENT_PROFILES and ml_dept_conf >= Config.AI_CONFIDENCE_THRESHOLD:
            primary_dept = ml_dept
            primary_conf = round(ml_dept_conf, 4)
            primary_confident = True
        else:
            primary_dept = ml_dept if ml_dept in _DEPARTMENT_PROFILES else "Public Safety & Police"
            primary_conf = round(min(ml_dept_conf, 0.55), 4)
            primary_confident = False

        # Respect explicit "only <dept>" statements if that department is valid and scored > 0
        for d in VALID_DEPARTMENTS:
            if _is_dept_exclusively_named(t, d) and scores.get(d, 0.0) > 0:
                primary_dept = d
                primary_conf = max(scores[d], 0.88)
                primary_confident = True
                has_exclusivity_cue = True
                break

        # Evaluate secondary department independently (must have genuine distinct operational necessity)
        sec_threshold = float(getattr(Config, "SHARED_SECONDARY_CONFIDENCE_THRESHOLD", 0.70))
        secondary_dept = NO_SECONDARY_DEPARTMENT
        secondary_conf = 0.0
        has_secondary = False

        # Pick highest scoring department distinct from primary_dept
        other_candidates = [(d, sc) for d, sc in ranked if d != primary_dept and sc > 0.0]
        if other_candidates and not has_exclusivity_cue:
            cand_dept, cand_score = other_candidates[0]
            cand_sig = signals.get(cand_dept, {})
            # Require either strong signal match or multiple moderate signals
            if cand_score >= sec_threshold and (cand_sig.get("strong", 0) >= 1 or cand_sig.get("moderate", 0) >= 2):
                secondary_dept = cand_dept
                secondary_conf = cand_score
                has_secondary = True

        # Derive emergency/severity/urgency from actual incident circumstances & negations
        life_safety_critical = any(
            re.search(pat, t)
            for pat in (
                r"\b(?:caught\s+fire|building\s+(?:fire|collapse)|warehouse\s+fire|fire\s+(?:is\s+)?spreading|trapped|explosion|blast|gas\s+leak(?:age)?|live\s+wire|11\s*kv|electrocution|open\s+borewell|violent\s+mob)\b",
                r"\bsurrounding\s+residents\s+(?:are\s+)?in\s+danger\b",
                r"\bdanger\s+to\s+life\b",
            )
        )
        catastrophic_markers = any(
            w in t for w in ("explosion", "blast", "collapse", "lpg", "cylinder", "electrocution", "11kv", "short circuit")
        )
        high_markers = any(
            w in t for w in ("spreading rapidly", "major", "severe", "burst", "trapped", "residents are in danger", "urgent", "accident", "open manhole")
        )
        low_markers = any(
            w in t for w in ("overgrown grass", "grass", "lawn", "bench", "benches", "trimming", "maintenance", "minor", "streetlight not functioning")
        )

        if has_non_emergency_cue:
            severity = "MEDIUM" if (high_markers or has_secondary) else "LOW"
            priority = "MEDIUM" if severity == "MEDIUM" else "LOW"
            urgency = "WITHIN 3 DAYS" if severity == "MEDIUM" else "WITHIN 7 DAYS"
        elif life_safety_critical and primary_confident:
            urgency = "CRITICAL"
            if catastrophic_markers or ml_severity == "CRITICAL":
                severity = "CRITICAL"
            else:
                severity = "HIGH"
            priority = "CRITICAL"
        elif not primary_confident and any(w in t for w in ("dangerous", "emergency", "critical", "urgent")):
            # Ambiguous/uncertain emergency: keep CRITICAL flag for Emergency Review fallback, low confidence prevents blind routing
            urgency = "CRITICAL"
            severity = "HIGH"
            priority = "CRITICAL"
        elif high_markers and not low_markers:
            severity = "HIGH"
            priority = "HIGH"
            urgency = "WITHIN 24 HOURS"
        elif low_markers:
            severity = "LOW"
            priority = "LOW"
            urgency = "ROUTINE"
        else:
            severity = ml_severity if ml_severity in {"LOW", "MEDIUM", "HIGH", "CRITICAL"} else "MEDIUM"
            priority = ml_priority if ml_priority in {"LOW", "MEDIUM", "HIGH", "VERY HIGH", "CRITICAL"} else severity
            urgency = ml_urgency if ml_urgency in {"IMMEDIATE", "CRITICAL", "VERY HIGH", "WITHIN 24 HOURS", "WITHIN 3 DAYS", "WITHIN 7 DAYS", "ROUTINE"} else "WITHIN 3 DAYS"

        # Determine responsibility type (PRIMARY_ONLY / SEQUENTIAL / SHARED)
        primary_resp = _DEPARTMENT_PROFILES[primary_dept]["responsibility"]
        secondary_resp = None

        if not has_secondary:
            relationship = "PRIMARY_ONLY"
            simultaneous = False
            rel_exp = f"{primary_dept} holds sole operational responsibility. {primary_resp}"
            multi_issue = False
            multi_exp = None
        else:
            secondary_resp = _DEPARTMENT_PROFILES[secondary_dept]["responsibility"]
            multi_issue = True
            explicit_simultaneous = any(
                w in t for w in ("simultaneous", "simultaneously", "both departments", "at the same time", "joint")
            )
            # Sequential when explicit sequential ordering cue exists AND not explicitly marked simultaneous
            # (or when an active upstream leak/blockage is explicitly stated as needing repair before downstream restoration)
            if has_sequential_cue and not explicit_simultaneous and not (life_safety_critical and not has_sequential_cue):
                # Ensure primary is the prerequisite stage if "before <dept>" puts primary first
                relationship = "SEQUENTIAL"
                simultaneous = False
                rel_exp = (
                    f"{primary_dept} must complete Stage 1 ({primary_resp}) before "
                    f"{secondary_dept} executes Stage 2 ({secondary_resp})."
                )
            else:
                relationship = "SHARED"
                simultaneous = True
                rel_exp = (
                    f"Both {primary_dept} ({primary_resp}) and {secondary_dept} ({secondary_resp}) "
                    f"hold independent, simultaneous operational responsibilities."
                )
            multi_exp = rel_exp

        # Category derivation
        if has_secondary and primary_dept == "Fire & Emergency Services" and secondary_dept == "Public Safety & Police":
            complaint_category = "Fire Emergency & Public Safety"
        elif has_secondary:
            p_cat = _DEPARTMENT_PROFILES[primary_dept]["category"]
            s_cat = _DEPARTMENT_PROFILES[secondary_dept]["category"]
            complaint_category = p_cat if p_cat == s_cat else f"{p_cat} & {s_cat}"
        else:
            complaint_category = _DEPARTMENT_PROFILES[primary_dept]["category"]

        # Recommended assignment strategy
        is_crit_urg = urgency in {"CRITICAL", "IMMEDIATE"}
        is_high_sev = severity in {"HIGH", "CRITICAL"}
        if not primary_confident:
            recommended_strategy = "EMERGENCY_REVIEW" if is_crit_urg else "SUPER_ADMIN_REVIEW"
        elif relationship == "SHARED" and is_crit_urg and is_high_sev and secondary_conf >= sec_threshold:
            recommended_strategy = "AUTOMATIC_SHARED"
        elif relationship == "SHARED":
            recommended_strategy = "SUPER_ADMIN_SHARED"
        elif relationship == "SEQUENTIAL" and is_crit_urg:
            recommended_strategy = "AUTOMATIC_SEQUENTIAL"
        elif is_crit_urg or urgency in {"VERY HIGH", "VERY_HIGH"}:
            recommended_strategy = "AUTOMATIC_PRIMARY"
        else:
            recommended_strategy = "SUPER_ADMIN_REVIEW"

        safety_risk = "CRITICAL" if (urgency == "CRITICAL" or severity == "CRITICAL") else ("HIGH" if severity == "HIGH" else ("LOW" if severity == "LOW" else "MEDIUM"))
        public_impact = "CATASTROPHIC" if severity == "CRITICAL" else ("HIGH" if (severity == "HIGH" or urgency == "CRITICAL") else ("LOW" if severity == "LOW" else "MODERATE"))

        return {
            "complaint_category": complaint_category,
            "primary_department": primary_dept,
            "primary_department_confidence": primary_conf,
            "primary_department_responsibility": primary_resp,
            "secondary_department": secondary_dept,
            "secondary_department_confidence": secondary_conf,
            "secondary_department_responsibility": secondary_resp,
            "urgency": urgency,
            "severity": severity,
            "priority": priority,
            "responsibility_type": relationship,
            "responsibility_relationship": relationship,
            "simultaneous_work_required": simultaneous,
            "recommended_assignment_strategy": recommended_strategy,
            "relationship_explanation": rel_exp,
            "multiple_issues_detected": multi_issue,
            "multi_issue_explanation": multi_exp,
            "primary_confident": primary_confident,
            "summary": f"{primary_dept} issue: {text[:140]}..." if len(text) > 140 else text,
            "safety_risk": safety_risk,
            "public_impact": public_impact,
            "affected_people_estimate": "100-500 local residents/commuters" if severity in {"HIGH", "CRITICAL"} else "10-50 citizens",
            "affected_groups": "Nearby residents, commuters, pedestrians" if severity in {"HIGH", "CRITICAL"} else "Local residents",
            "recommended_action": _DEPARTMENT_PROFILES[primary_dept]["action"],
            "recommended_response_time": (
                "Immediate (within 15 minutes)"
                if urgency in {"CRITICAL", "IMMEDIATE"}
                else ("Within 24 hours" if urgency in {"VERY HIGH", "WITHIN 24 HOURS"} else "Within 3-7 business days")
            ),
            "citizen_impact": "Direct safety hazard and civic disruption." if severity in {"HIGH", "CRITICAL"} else "Routine municipal service inconvenience.",
            "infrastructure_impact": f"Operational impact on {complaint_category} assets.",
            "health_risk": "Immediate safety/health hazard." if severity in {"HIGH", "CRITICAL"} else "Low immediate health risk.",
            "environmental_risk": "Local hazard or contamination risk." if severity in {"HIGH", "CRITICAL"} else "Negligible environmental impact.",
            "sentiment": "URGENT_DISTRESS" if urgency in {"CRITICAL", "IMMEDIATE"} else ("VERY_NEGATIVE" if severity == "HIGH" else "NEGATIVE"),
        }
