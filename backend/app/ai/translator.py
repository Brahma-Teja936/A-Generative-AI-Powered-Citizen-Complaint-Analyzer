import datetime
import json
import re
import urllib.parse
import urllib.request
from langdetect import detect, DetectorFactory
from backend.config import Config

DetectorFactory.seed = 0

COMMON_ENGLISH_WORDS = {
    "the", "is", "are", "was", "were", "in", "on", "at", "near", "for", "and", "or",
    "to", "of", "from", "with", "no", "not", "has", "have", "been", "this", "that",
    "water", "dirty", "tap", "road", "pothole", "potholes", "broken", "streetlight",
    "streetlights", "garbage", "waste", "fire", "wire", "power", "electricity",
    "pipe", "leak", "leaking", "drain", "sewage", "manhole", "open", "traffic",
    "signal", "park", "tree", "fallen", "urgent", "critical", "hospital", "school",
    "issue", "problem", "complaint", "please", "fix", "repair", "clean", "dark"
}

# Unicode script ranges for Indian & regional languages
TELUGU_RANGE = (0x0C00, 0x0C7F)
DEVANAGARI_RANGE = (0x0900, 0x097F)
TAMIL_RANGE = (0x0B80, 0x0BFF)
KANNADA_RANGE = (0x0C80, 0x0CFF)
MALAYALAM_RANGE = (0x0D00, 0x0D7F)
BENGALI_RANGE = (0x0980, 0x09FF)
GUJARATI_RANGE = (0x0A80, 0x0AFF)
GURMUKHI_RANGE = (0x0A00, 0x0A7F)
ARABIC_URDU_RANGE = (0x0600, 0x06FF)

SCRIPT_RANGES = [
    ("te", TELUGU_RANGE),
    ("hi", DEVANAGARI_RANGE),
    ("ta", TAMIL_RANGE),
    ("kn", KANNADA_RANGE),
    ("ml", MALAYALAM_RANGE),
    ("bn", BENGALI_RANGE),
    ("gu", GUJARATI_RANGE),
    ("pa", GURMUKHI_RANGE),
    ("ur", ARABIC_URDU_RANGE),
]

# Romanized Telugu / Hindi indicators for Latin-script transliterated complaints
ROMANIZED_TELUGU_MARKERS = {
    "neeru", "neellu", "gunta", "gunthalu", "roddulu", "chetha", "chettha",
    "manta", "mantalu", "karant", "vaagu", "kalava", "muriki", "undi", "ledu",
    "chesindi", "chestunnaru", "vundhi", "vastondi", "padutunnaru", "twaraga",
    "parishkarinchandi", "pramadam", "bavi", "veedhi", "cheruvu"
}

ROMANIZED_HINDI_MARKERS = {
    "paani", "pani", "sadak", "gadda", "gaddhe", "bijli", "kachra", "naali",
    "nala", "nalla", "ganda", "gandagi", "badbu", "badboo", "aag", "dhuan",
    "batti", "kharab", "toota", "tuta", "beemar", "bimar", "bacho", "bachon",
    "kripaya", "jaldi", "turant", "samasya", "pareshani", "nahi", "raha", "rahi", "hai"
}

# Offline Telugu / Hindi / Romanized civic phrase & word lexicon (longest match first)
OFFLINE_PHRASE_MAP = {
    # Telugu phrases & words
    "డ్రింకింగ్ వాటర్": "drinking water",
    "తాగునీరు": "drinking water",
    "మంచి నీరు": "drinking water",
    "మురికి నీరు": "dirty contaminated water",
    "మురుగు నీరు": "sewage water",
    "కలిసి వస్తోంది": "is mixing and flowing",
    "వస్తోంది": "is coming",
    "రోగాల బారిన పడుతున్నారు": "are falling sick with diseases",
    "రోగాల బారిన": "affected by diseases",
    "వ్యాధులు ప్రబలుతున్నాయి": "diseases are spreading",
    "త్వరగా పరిష్కరించండి": "please resolve urgently",
    "తక్షణమే తొలగించాలి": "must be removed immediately",
    "రోడ్డుపై": "on the road",
    "రోడ్డు": "road",
    "పెద్ద గుంతలు": "large potholes",
    "గుంతలు పడ్డాయి": "potholes have formed",
    "గుంతలు": "potholes",
    "గుంత": "pothole",
    "వాహనాలు తిరగడం కష్టంగా ఉంది": "vehicles are facing difficulty moving",
    "మ్యాన్‌హోల్ మూత లేకుండా తెరిచి ఉంది": "manhole is open without a cover",
    "మ్యాన్‌హోల్": "manhole",
    "తెరిచి ఉంది": "is open",
    "చాలా ప్రమాదకరం": "very dangerous",
    "ప్రమాదకరంగా ఉన్నాయి": "are dangerous",
    "కరెంట్ వైర్ తెగి": "electric wire snapped",
    "కరెంట్ వైర్": "electric wire",
    "కరెంట్": "electricity",
    "నిప్పులు చెరుగుతున్నాయి": "is sparking fire",
    "ప్రాణాపాయం ఉంది": "there is danger to life",
    "స్ట్రీట్ లైట్లు వెలగడం లేదు": "streetlights are not working",
    "స్ట్రీట్ లైట్లు": "streetlights",
    "చీకటిగా ఉంది": "it is dark",
    "దొంగతనాలు జరుగుతున్నాయి": "thefts are happening",
    "చెత్త కుప్పలు పేరుకుపోయి": "garbage piles have accumulated",
    "చెత్త": "garbage",
    "దుర్వాసన వస్తోంది": "foul smell is coming",
    "ఆసుపత్రి వ్యర్థాలు": "hospital waste",
    "బయోమెడికల్ వేస్ట్": "biomedical waste",
    "మంటలు చెలరేగాయి": "fire broke out",
    "మంటలు": "fire flames",
    "ప్రజలు చిక్కుకుపోయారు": "people are trapped",
    "ప్రజలు": "citizens",
    "సహాయం కావాలి": "need help",
    "ట్రాఫిక్ సిగ్నల్ పనిచేయడం లేదు": "traffic signal is not working",
    "ట్రాఫిక్ సిగ్నల్": "traffic signal",
    "ప్రమాదాలు జరుగుతున్నాయి": "accidents are happening",
    "పార్కులో పిల్లల ఆట స్థలంలో": "in the park children's playground",
    "పరికరాలు విరిగిపోయి": "equipment is broken",
    "నీరు": "water",
    "అపార్ట్‌మెంట్‌లో": "in the apartment",
    "చౌరస్తాలో": "at the junction",
    "వద్ద": "near",
    "లో": "in",
    "నుండి": "from",
    "లేదు": "not available",
    "ఉంది": "exists",

    # Hindi (Devanagari) phrases & words
    "पीने का पानी": "drinking water",
    "गंदा बदबूदार पानी": "dirty foul-smelling water",
    "गंदा पानी": "dirty water",
    "सड़क पर गहरे गड्ढे हो गये है": "deep potholes have formed on the road",
    "सड़क पर": "on the road",
    "गहरे गड्ढे": "deep potholes",
    "गड्ढे": "potholes",
    "गड्ढा": "pit / pothole",
    "सड़क": "road",
    "हादसे हो रहे है": "accidents are happening",
    "नल से": "from the tap",
    "आ रहा है": "is coming",
    "बीमार पड़ रहे है": "are falling sick",
    "बीमारियां फैल रही है": "diseases are spreading",
    "ट्रांसफार्मर में आग लग गयी है": "the transformer has caught fire",
    "ट्रांसफार्मर": "transformer",
    "आग लग गयी": "caught fire",
    "आग": "fire",
    "बड़ा धमाका हो सकता है": "a major explosion could happen",
    "कचरे का ढेर लगा है": "garbage pile has accumulated",
    "कचरा": "garbage",
    "गैस लीकेज हो रहा है": "gas leakage is happening",
    "गैस लीकेज": "gas leakage",
    "भयंकर स्थिति": "critical situation",
    "खुला बोरवेल गड्ढा": "open borewell pit",
    "बच्चों के खेलने की जगह पर है": "is at children's play area",
    "तुरंत बंद किया जाये": "must be closed immediately",
    "बिजली का तार": "electric wire",
    "बिजली": "electricity",
    "नाली": "drain",
    "सीवर": "sewage",
    "अस्पताल": "hospital",
    "स्कूल": "school",
    "मदद": "help",
    "तुरंत": "immediately",
    "जल्दी": "urgently",
    "के पास": "near",
    "पर": "at",
    "में": "in",
    "से": "from",
    "और": "and",
    "नहीं": "not",
    "है": "",

    # Romanized Telugu / Hindi civic words
    "neeru": "water",
    "neellu": "water",
    "muriki": "dirty",
    "gunta": "pothole",
    "gunthalu": "potholes",
    "roddulu": "roads",
    "chetha": "garbage",
    "chettha": "garbage",
    "karant": "electricity",
    "mantalu": "fire flames",
    "manta": "fire",
    "pramadam": "danger",
    "twaraga": "urgently",
    "parishkarinchandi": "please resolve",
    "paani": "water",
    "pani": "water",
    "sadak": "road",
    "gadda": "pothole",
    "gaddhe": "potholes",
    "bijli": "electricity",
    "kachra": "garbage",
    "naali": "drain",
    "nala": "drain",
    "ganda": "dirty",
    "gandagi": "filth",
    "badbu": "foul smell",
    "badboo": "foul smell",
    "aag": "fire",
    "dhuan": "smoke",
    "batti": "streetlight",
    "kharab": "broken",
    "toota": "broken",
    "tuta": "broken",
    "beemar": "sick",
    "bimar": "sick",
    "jaldi": "urgently",
    "turant": "immediately",
    "kripaya": "please",
    "samasya": "problem",
    "nahi": "not",
    "undi": "is present",
    "ledu": "is missing",
    "hai": "is",
}

_SORTED_LEXICON_KEYS = sorted(OFFLINE_PHRASE_MAP.keys(), key=len, reverse=True)


def contains_script(text: str, script_range: tuple) -> bool:
    return any(script_range[0] <= ord(char) <= script_range[1] for char in text)


def has_non_latin_script(text: str) -> bool:
    return any(contains_script(text, rng) for _, rng in SCRIPT_RANGES)


def detect_language(text: str) -> str:
    """
    Detects language of complaint text: 'te', 'hi', 'en', or detected ISO code.
    Supports native scripts, romanized Telugu/Hindi, and general ISO detection.
    """
    if not text or not text.strip():
        return "en"

    for code, rng in SCRIPT_RANGES:
        if contains_script(text, rng):
            return code

    # Check romanized Telugu / Hindi markers in Latin text
    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if len(tokens & ROMANIZED_TELUGU_MARKERS) >= 2:
        return "te-Latn"
    if len(tokens & ROMANIZED_HINDI_MARKERS) >= 2:
        return "hi-Latn"

    # Guard against langdetect misclassifying short/English ASCII strings (e.g. "Broken streetlight" -> "af")
    if text.isascii():
        if tokens & COMMON_ENGLISH_WORDS or len(tokens) < 5 or len(text.strip()) < 25:
            return "en"

    try:
        lang = detect(text)
        if lang in ["te", "tel"]:
            return "te"
        if lang in ["hi", "hin", "mr"]:
            return "hi"
        return lang
    except Exception:
        return "en"


def _translate_via_google_free(text: str, source_lang: str = "auto") -> str:
    """Free Google Translate public endpoint fallback (no API key required)."""
    sl = "auto" if source_lang in ("te-Latn", "hi-Latn", "", None) else source_lang
    try:
        query = urllib.parse.urlencode({
            "client": "gtx", "sl": sl, "tl": "en", "dt": "t", "q": text
        })
        url = f"https://translate.googleapis.com/translate_a/single?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                payload = json.loads(resp.read().decode("utf-8"))
                if isinstance(payload, list) and payload and isinstance(payload[0], list):
                    translated = "".join(seg[0] for seg in payload[0] if isinstance(seg, list) and seg and seg[0])
                    if translated and translated.strip():
                        return translated.strip()
    except Exception as e:
        print(f"[CivicAI Translator] Google Translate fallback error: {e}")
    return ""


def _translate_via_mymemory(text: str, source_lang: str) -> str:
    """Free MyMemory API fallback for ISO language pairs."""
    if not source_lang or source_lang in ("en", "auto") or "-Latn" in source_lang:
        return ""
    try:
        query = urllib.parse.urlencode({"q": text[:500], "langpair": f"{source_lang}|en"})
        url = f"https://api.mymemory.translated.net/get?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                translated = data.get("responseData", {}).get("translatedText", "")
                if translated and translated.strip() and translated.strip().lower() != text.strip().lower():
                    return translated.strip()
    except Exception as e:
        print(f"[CivicAI Translator] MyMemory fallback error: {e}")
    return ""


def _translate_offline_civic_lexicon(text: str, lang: str) -> str:
    """
    Deterministic offline fallback translator for Telugu, Hindi, and Romanized civic text
    when external APIs (Groq / Google / MyMemory) are unavailable.
    """
    working = text
    is_latin = not has_non_latin_script(text)

    for src in _SORTED_LEXICON_KEYS:
        tgt = OFFLINE_PHRASE_MAP[src]
        if is_latin and src.isascii():
            working = re.sub(rf"\b{re.escape(src)}\b", f" {tgt} ", working, flags=re.IGNORECASE)
        elif not src.isascii():
            working = working.replace(src, f" {tgt} ")

    # Remove leftover untranslated non-ASCII script fragments while keeping translated English & numbers
    cleaned = re.sub(r"[^\x00-\x7F]+", " ", working)
    cleaned = re.sub(r"\s+([.,!?])", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if cleaned and cleaned.lower() != text.strip().lower() and len(re.findall(r"[a-zA-Z]{2,}", cleaned)) >= 1:
        # Capitalize first letter cleanly
        return cleaned[0].upper() + cleaned[1:]
    return ""


def _protect_entities(text: str):
    """Mask phone numbers, voltages/measurements, dates, times, and numeric codes prior to translation."""
    placeholders = {}
    counter = 0

    def _sub(pattern, s):
        nonlocal counter

        def _repl(match):
            nonlocal counter
            token = f"__CIVICENT_{counter}__"
            placeholders[token] = match.group(0)
            counter += 1
            return token

        return re.sub(pattern, _repl, s)

    working = text
    # Phone numbers (e.g. +91-9876543210, 9876543210)
    working = _sub(r"(?:\+?\d{1,3}[\s-]?)?\b\d{10}\b", working)
    # Voltages & measurements (11kV, 440V, 250m, 12km, 50mm, 100L)
    working = _sub(r"\b\d+(?:\.\d+)?\s*(?:kV|KV|kv|V|MW|kW|km|KM|m|cm|mm|kg|liters|L)\b", working)
    # ISO / slash dates and times (2026-12-14, 14/12/2026, 10:30 AM)
    working = _sub(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}:\d{2}(?:\s?(?:AM|PM|am|pm))?\b", working)
    return working, placeholders


def _restore_entities(text: str, placeholders: dict) -> str:
    restored = text
    for token, original in (placeholders or {}).items():
        restored = restored.replace(token, original)
    return re.sub(r"\s+", " ", restored).strip()


def translate_to_english(text: str, groq_client_func=None) -> dict:
    """
    Translates any supported language (Telugu, Hindi, regional/global languages, or romanized Telugu/Hindi)
    into English while preserving original_text immutably and attaching rich translation metadata.
    """
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if not text or not text.strip():
        return {
            "original_text": text or "",
            "original_language": "en",
            "translated_text_en": text or "",
            "translation_status": "SUCCESS",
            "translation_source": "DIRECT",
            "translation_provider": "DIRECT",
            "translation_timestamp": now_iso,
            "translation_confidence": 1.0,
            "is_ai_generated": False,
            "review_required": False,
        }

    lang = detect_language(text)

    # Already standard English (no non-Latin scripts and not romanized Telugu/Hindi)
    if lang == "en" and not has_non_latin_script(text):
        return {
            "original_text": text,
            "original_language": "en",
            "translated_text_en": text,
            "translation_status": "SUCCESS",
            "translation_source": "DIRECT",
            "translation_provider": "DIRECT",
            "translation_timestamp": now_iso,
            "translation_confidence": 0.99,
            "is_ai_generated": False,
            "review_required": False,
        }

    masked_text, placeholders = _protect_entities(text)

    # Tier 1: Groq LLM (best quality for any language including mixed/romanized text)
    if groq_client_func and Config.GROQ_API_KEY:
        try:
            translation = groq_client_func(
                system_prompt=(
                    "You are a civic complaint translator. Translate the user's text from any language "
                    "(including Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Marathi, Urdu, or Romanized "
                    "Telugu/Hindi) into clear, accurate English. Keep tokens like __CIVICENT_0__ exact, and "
                    "preserve proper names, landmarks, and addresses accurately. Output ONLY the English translation."
                ),
                user_prompt=masked_text
            )
            if translation and translation.strip() and not has_non_latin_script(translation):
                restored = _restore_entities(translation.strip(), placeholders)
                return {
                    "original_text": text,
                    "original_language": lang,
                    "translated_text_en": restored,
                    "translation_status": "SUCCESS",
                    "translation_source": "GROQ_LLM",
                    "translation_provider": f"Groq ({Config.GROQ_MODEL})",
                    "translation_timestamp": now_iso,
                    "translation_confidence": 0.92,
                    "is_ai_generated": True,
                    "review_required": False,
                }
        except Exception as e:
            print(f"[CivicAI Translator Warning] Groq translation failed ({e}). Falling back.")

    # Tier 2a: Free Google Translate endpoint
    gt = _translate_via_google_free(masked_text, source_lang=lang)
    if gt and not has_non_latin_script(gt):
        restored = _restore_entities(gt, placeholders)
        return {
            "original_text": text,
            "original_language": lang,
            "translated_text_en": restored,
            "translation_status": "SUCCESS",
            "translation_source": "GOOGLE_TRANSLATE",
            "translation_provider": "Google Translate GTX",
            "translation_timestamp": now_iso,
            "translation_confidence": 0.85,
            "is_ai_generated": True,
            "review_required": False,
        }

    # Tier 2b: Free MyMemory endpoint
    mm = _translate_via_mymemory(masked_text, source_lang=lang)
    if mm and not has_non_latin_script(mm):
        restored = _restore_entities(mm, placeholders)
        return {
            "original_text": text,
            "original_language": lang,
            "translated_text_en": restored,
            "translation_status": "SUCCESS",
            "translation_source": "MYMEMORY",
            "translation_provider": "MyMemory API",
            "translation_timestamp": now_iso,
            "translation_confidence": 0.78,
            "is_ai_generated": True,
            "review_required": False,
        }

    # Tier 3: Offline civic lexicon translator (ensures Telugu/Hindi complaints work even completely offline)
    offline = _translate_offline_civic_lexicon(masked_text, lang)
    if offline:
        restored = _restore_entities(offline, placeholders)
        word_cnt = len(re.findall(r"[a-zA-Z]{2,}", restored))
        conf = round(min(0.80, 0.48 + (word_cnt * 0.05)), 2)
        is_uncertain = conf < 0.65 or word_cnt < 3
        return {
            "original_text": text,
            "original_language": lang,
            "translated_text_en": restored,
            "translation_status": "PARTIAL" if is_uncertain else "SUCCESS",
            "translation_source": "OFFLINE_LEXICON",
            "translation_provider": "CivicAI Offline Civic Lexicon",
            "translation_timestamp": now_iso,
            "translation_confidence": conf,
            "is_ai_generated": True,
            "review_required": is_uncertain,
        }

    return {
        "original_text": text,
        "original_language": lang,
        "translated_text_en": text,
        "translation_status": "UNAVAILABLE",
        "translation_source": "NONE",
        "translation_provider": "NONE",
        "translation_timestamp": now_iso,
        "translation_confidence": 0.0,
        "is_ai_generated": False,
        "review_required": True,
    }


LOCALIZED_NOTIFICATION_PREFIXES = {
    "te": {
        "COMPLAINT_SUBMITTED": "మీ ఫిర్యాదు విజయవంతంగా నమోదు చేయబడింది.",
        "TRANSLATION_COMPLETED": "మీ ఫిర్యాదు భాషా ప్రాసెసింగ్ పూర్తయింది.",
        "COMPLAINT_UNDER_REVIEW": "మీ ఫిర్యాదు పరిశీలనలో ఉంది.",
        "DEPARTMENT_ASSIGNED": "మీ ఫిర్యాదు సంబంధిత శాఖకు కేటాయించబడింది.",
        "DEPARTMENT_ACKNOWLEDGED": "సంబంధిత శాఖ మీ ఫిర్యాదును స్వీకరించింది.",
        "SECONDARY_ACKNOWLEDGED": "సహాయక శాఖ మీ ఫిర్యాదును స్వీకరించింది.",
        "INVESTIGATION_STARTED": "శాఖ మీ ఫిర్యాదుపై విచారణ ప్రారంభించింది.",
        "WORK_IN_PROGRESS": "శాఖ మీ ఫిర్యాదుపై పని చేస్తోంది.",
        "PROGRESS_UPDATED": "మీ ఫిర్యాదుకు సంబంధించిన తాజా పురోగతి నవీకరణ:",
        "COMPLAINT_ON_HOLD": "మీ ఫిర్యాదు పని తాత్కాలికంగా నిలిపివేయబడింది.",
        "WORK_RESUMED": "శాఖ మీ ఫిర్యాదుపై పనిని తిరిగి ప్రారంభించింది.",
        "TRANSFER_APPROVED": "మీ ఫిర్యాదు మరొక శాఖకు బదిలీ చేయబడింది.",
        "COMPLETION_REPORT_SUBMITTED": "శాఖ పూర్తి నివేదికను సమర్పించింది; సూపర్ అడ్మిన్ ధృవీకరణ పెండింగ్‌లో ఉంది.",
        "AWAITING_VERIFICATION": "మీ ఫిర్యాదు సూపర్ అడ్మిన్ ధృవీకరణ కోసం వేచి ఉంది.",
        "VERIFICATION_REJECTED": "సూపర్ అడ్మిన్ అదనపు పనిని అభ్యర్థించారు.",
        "ADDITIONAL_INFO_REQUESTED": "మీ ఫిర్యాదుపై అదనపు సమాచారం లేదా ఆధారాలు అవసరం.",
        "COMPLAINT_REOPENED": "మీ ఫిర్యాదు తిరిగి తెరవబడింది.",
        "COMPLAINT_RESOLVED": "సూపర్ అడ్మిన్ ఆమోదం తర్వాత మీ ఫిర్యాదు విజయవంతంగా పరిష్కరించబడింది.",
        "CRITICAL_EMERGENCY_ALERT": "మీ అత్యవసర ఫిర్యాదుపై తక్షణ చర్య ప్రారంభించబడింది.",
    },
    "hi": {
        "COMPLAINT_SUBMITTED": "आपकी शिकायत सफलतापूर्वक दर्ज कर ली गई है।",
        "TRANSLATION_COMPLETED": "आपकी शिकायत की भाषा प्रोसेसिंग पूरी हो गई है।",
        "COMPLAINT_UNDER_REVIEW": "आपकी शिकायत की समीक्षा की जा रही है।",
        "DEPARTMENT_ASSIGNED": "आपकी शिकायत संबंधित विभाग को सौंप दी गई है।",
        "DEPARTMENT_ACKNOWLEDGED": "संबंधित विभाग ने आपकी शिकायत स्वीकार कर ली है।",
        "SECONDARY_ACKNOWLEDGED": "सहायक विभाग ने आपकी शिकायत स्वीकार कर ली है।",
        "INVESTIGATION_STARTED": "विभाग ने आपकी शिकायत की जांच शुरू कर दी है।",
        "WORK_IN_PROGRESS": "विभाग आपकी शिकायत पर कार्य कर रहा है।",
        "PROGRESS_UPDATED": "आपकी शिकायत पर नवीनतम प्रगति अपडेट:",
        "COMPLAINT_ON_HOLD": "आपकी शिकायत पर कार्य अस्थायी रूप से रोका गया है।",
        "WORK_RESUMED": "विभाग ने आपकी शिकायत पर कार्य फिर से शुरू कर दिया है।",
        "TRANSFER_APPROVED": "आपकी शिकायत दूसरे विभाग को स्थानांतरित की गई है।",
        "COMPLETION_REPORT_SUBMITTED": "विभाग ने कार्य पूर्ण होने की रिपोर्ट जमा कर दी है; सुपर एडमिन सत्यापन लंबित है।",
        "AWAITING_VERIFICATION": "आपकी शिकायत सुपर एडमिन सत्यापन की प्रतीक्षा में है।",
        "VERIFICATION_REJECTED": "सुपर एडमिन ने अतिरिक्त कार्य का अनुरोध किया है।",
        "ADDITIONAL_INFO_REQUESTED": "आपकी शिकायत के लिए अतिरिक्त जानकारी या प्रमाण आवश्यक है।",
        "COMPLAINT_REOPENED": "आपकी शिकायत फिर से खोली गई है।",
        "COMPLAINT_RESOLVED": "सुपर एडमिन की स्वीकृति के बाद आपकी शिकायत सफलतापूर्वक हल हो गई है।",
        "CRITICAL_EMERGENCY_ALERT": "आपकी आपातकालीन शिकायत पर तत्काल कार्रवाई शुरू कर दी गई है।",
    },
    "ta": {
        "COMPLAINT_SUBMITTED": "உங்கள் புகார் வெற்றிகரமாக பதிவு செய்யப்பட்டது.",
        "DEPARTMENT_ASSIGNED": "உங்கள் புகார் தொடர்புடைய துறைக்கு ஒதுக்கப்பட்டுள்ளது.",
        "COMPLAINT_RESOLVED": "சூப்பர் அட்மின் ஒப்புதலுக்குப் பிறகு உங்கள் புகார் தீர்க்கப்பட்டது.",
    },
    "kn": {
        "COMPLAINT_SUBMITTED": "ನಿಮ್ಮ ದೂರು ಯಶಸ್ವಿಯಾಗಿ ದಾಖಲಾಗಿದೆ.",
        "DEPARTMENT_ASSIGNED": "ನಿಮ್ಮ ದೂರನ್ನು ಸಂಬಂಧಿಸಿದ ಇಲಾಖೆಗೆ ನಿಯೋಜಿಸಲಾಗಿದೆ.",
        "COMPLAINT_RESOLVED": "ಸೂಪರ್ ಅಡ್ಮಿನ್ ಅನುಮೋದನೆಯ ನಂತರ ನಿಮ್ಮ ದೂರು ಪರಿಹರಿಸಲಾಗಿದೆ.",
    },
}


def translate_notification_message(
    text_en: str,
    target_lang: str,
    event_type: str = "",
    complaint_id: str = None,
    department_name: str = None,
) -> dict:
    """
    Produces a localized notification summary in `target_lang` while preserving complaint IDs,
    department names, and offering guaranteed fallback if external translation fails.
    """
    lang = (target_lang or "en").strip().lower()
    if lang in {"", "en", "english"}:
        return {"language": "en", "localized_text": text_en, "translated": False}

    ev_key = (event_type or "").strip().upper()
    lang_map = LOCALIZED_NOTIFICATION_PREFIXES.get(lang, {})
    localized_prefix = lang_map.get(ev_key)

    if not localized_prefix:
        # Attempt quick online GTX translation (non-blocking short timeout) with entity protection
        try:
            masked, placeholders = _mask_entities(text_en)
            url = (
                "https://translate.googleapis.com/translate_a/single?client=gtx"
                f"&sl=en&tl={urllib.parse.quote(lang)}&dt=t&q={urllib.parse.quote(masked[:600])}"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                chunks = [item[0] for item in (data[0] or []) if item and item[0]]
                joined = "".join(chunks).strip()
                if joined:
                    localized_prefix = _restore_entities(joined, placeholders)
        except Exception:
            localized_prefix = None

    if not localized_prefix:
        return {"language": "en", "localized_text": text_en, "translated": False}

    context_bits = []
    if complaint_id:
        context_bits.append(f"[{complaint_id}]")
    if department_name:
        context_bits.append(f"({department_name})")
    header = " ".join(context_bits)
    full_localized = f"{header} {localized_prefix}".strip() if header else localized_prefix
    return {"language": lang, "localized_text": full_localized, "translated": True}
