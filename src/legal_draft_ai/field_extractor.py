from __future__ import annotations

import json
import logging
import re
from collections import Counter
from typing import Any

from .utils import clean_text, normalize_whitespace

logger = logging.getLogger(__name__)

# ── Regex patterns (used as fallback + enrichment) ────────────────────────────
DATE_PATTERN = re.compile(
    r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{2,4})\b",
    re.IGNORECASE,
)
AMOUNT_PATTERN = re.compile(
    r"(?:Rs\.?|INR|₹|USD|\$)\s?[0-9][0-9,]*(?:\.\d{1,2})?|[0-9][0-9,]*\s?(?:rupees|dollars)",
    re.IGNORECASE,
)
CASE_PATTERN = re.compile(
    r"\b(?:case|suit|appeal|notice|ref(?:erence)?|registration|doc(?:ument)?)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9/\-]{3,})",
    re.IGNORECASE,
)
PARTY_LINE_PATTERN = re.compile(
    r"\b(?:seller|vendor|purchaser|buyer|lessor|lessee|landlord|tenant|applicant|respondent|petitioner|owner|executant)\s*[:\-]\s*([^\n;]{2,160})",
    re.IGNORECASE,
)
NOTICE_DEADLINE_PATTERN = re.compile(
    r"\b(?:within|not later than|by)\s+([0-9]{1,3}\s+(?:days?|working days?|business days?)|[0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4})",
    re.IGNORECASE,
)

# ── Property and title patterns for deed extraction ────────────────────────────
PROPERTY_PATTERN = re.compile(
    r"(?:plot|property|land|suite|unit|building|house|flat)\s+(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9/\-\.]+)",
    re.IGNORECASE,
)
SURVEY_PATTERN = re.compile(
    r"survey\s+(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9/\-\.]+)",
    re.IGNORECASE,
)
KHATA_PATTERN = re.compile(
    r"khata\s+(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9/\-\.]+)",
    re.IGNORECASE,
)
KHASRA_PATTERN = re.compile(
    r"khasra\s+(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9/\-\.]+)",
    re.IGNORECASE,
)
AREA_PATTERN = re.compile(
    r"(?:measuring|area|measuring approximately)\s+([0-9]{1,5}(?:[.,][0-9]{1,3})*)\s+(?:square|sq\.?|feet|ft|meters|m2|m²)",
    re.IGNORECASE,
)
LOCATION_PATTERN = re.compile(
    r"(?:situated|located|address|situated\s+(?:at|near))\s+(?:at|near)?\s*([^\n.]{10,100}?)(?:\.|,|;|\n|$)",
    re.IGNORECASE,
)

_GROQ_PROMPT_SYSTEM = (
    "You are a document intelligence assistant. "
    "Extract structured fields from legal documents with incomplete or unclear text. "
    "Return ONLY valid JSON — no markdown fences, no commentary, no extra text."
)

_GROQ_PROMPT_USER = """\
Extract fields from this legal document text. Return ONLY a valid JSON object with these keys
(use null for missing fields, empty lists [] if none found, always include all keys):

{{
  "document_type": "Sale Deed | Lease | Legal Notice | Court Order | Title Record | Agreement | Unknown",
  "parties": [{{"role": "seller/purchaser/petitioner/etc", "name": "full name"}}],
  "dates": ["list of all dates found in context"],
  "amounts": [{{"value": "string", "context": "what it refers to"}}],
  "case_or_reference_numbers": ["list"],
  "property_mentions": [{{"type": "plot/survey/khata/etc", "identifier": "value", "location": "if mentioned"}}],
  "jurisdiction": "court/city/state if mentioned, else null",
  "subject_matter": "2-3 sentence plain-English summary",
  "notice_deadlines": ["list of deadline phrases"],
  "key_obligations": ["up to 4 key obligations or claims"],
  "confidence_notes": "note anything unclear, garbled by OCR, or potentially inaccurate"
}}

Document text (may contain [UNCLEAR] markers from OCR or gaps):
---
{text}
---
"""


def extract_structured_fields(text: str) -> dict[str, Any]:
    """
    Extract structured fields using Groq when available,
    falling back to regex extraction if Groq is unavailable or fails.
    Results are merged: Groq provides semantics, regex fills gaps and adds confidence.
    """
    cleaned = clean_text(text)
    normalized = normalize_whitespace(cleaned)

    regex_fields = _regex_extract(normalized, cleaned)

    groq_fields = _groq_extract(cleaned)
    if groq_fields:
        # Merge: Groq wins for semantic fields, regex fills gaps
        merged = {**regex_fields}
        # Use Groq data where it has high confidence
        if groq_fields.get("document_type") != "unknown" and groq_fields.get("document_type"):
            merged["document_type"] = groq_fields["document_type"]
        if groq_fields.get("subject_matter"):
            merged["subject_matter"] = groq_fields["subject_matter"]
        if groq_fields.get("parties"):
            merged["parties"] = groq_fields["parties"]
        if groq_fields.get("jurisdiction"):
            merged["jurisdiction"] = groq_fields["jurisdiction"]
        if groq_fields.get("key_obligations"):
            merged["key_obligations"] = groq_fields["key_obligations"]
        
        # Always use regex dates/amounts as they're more reliable for pattern matching
        if not groq_fields.get("dates"):
            merged["dates"] = regex_fields["dates"]
        if not groq_fields.get("amounts"):
            merged["amounts"] = regex_fields["amounts"]
        
        # Merge property mentions - keep as dict lists, avoid converting to strings
        if groq_fields.get("property_mentions"):
            regex_props = merged.get("property_mentions", [])
            groq_props = groq_fields.get("property_mentions", [])
            
            # Create unique set based on identifier
            merged_props = {}
            for prop in regex_props:
                if isinstance(prop, dict):
                    key = (prop.get("type"), prop.get("identifier"))
                    merged_props[key] = prop
            for prop in groq_props:
                if isinstance(prop, dict):
                    key = (prop.get("type"), prop.get("identifier"))
                    merged_props[key] = prop
            
            merged["property_mentions"] = list(merged_props.values())
        
        merged["_extraction_method"] = "groq+regex"
        merged["_groq_confidence"] = True
        return merged

    # Regex-only fallback
    regex_fields["_extraction_method"] = "regex_fallback"
    regex_fields["_groq_confidence"] = False
    return regex_fields


def _groq_extract(text: str) -> dict[str, Any] | None:
    """Call Groq for semantic field extraction. Returns None on any failure."""
    try:
        from .config import settings
        if not settings.groq_api_key:
            return None

        from groq import Groq
        client = Groq(api_key=settings.groq_api_key)
        trimmed = text[:6000]  # stay within token budget
        resp = client.chat.completions.create(
            model=settings.groq_model,
            temperature=0.0,
            max_tokens=1000,
            messages=[
                {"role": "system", "content": _GROQ_PROMPT_SYSTEM},
                {"role": "user", "content": _GROQ_PROMPT_USER.format(text=trimmed)},
            ],
        )
        raw = resp.choices[0].message.content or ""
        
        # More robust JSON extraction: try multiple cleaning strategies
        raw = raw.strip()
        
        # Remove markdown code fences
        raw = re.sub(r"^```(?:json)?", "", raw, flags=re.MULTILINE).strip()
        raw = re.sub(r"```$", "", raw, flags=re.MULTILINE).strip()
        
        # Try to find JSON object if wrapped in text
        json_match = re.search(r"\{[\s\S]*\}", raw)
        if json_match:
            raw = json_match.group(0)
        
        # Validate before parsing
        if not raw.startswith("{"):
            logger.warning("Groq response doesn't start with '{': %s...", raw[:50])
            return None
            
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            # Ensure all expected keys are present
            expected_keys = {
                "document_type", "parties", "dates", "amounts", 
                "case_or_reference_numbers", "property_mentions",
                "jurisdiction", "subject_matter", "notice_deadlines", 
                "key_obligations", "confidence_notes"
            }
            # Fill missing keys with defaults
            for key in expected_keys:
                if key not in parsed:
                    if "confidence" in key or "subject" in key or "jurisdiction" in key:
                        parsed[key] = None
                    else:
                        parsed[key] = []
            
            # Normalize document_type to snake_case if it's not already
            if parsed.get("document_type"):
                doc_type = parsed["document_type"].lower().replace(" ", "_").replace("|", "").strip()
                # Map common variations to standard types
                doc_type_map = {
                    "sale_deed": "sale_deed",
                    "deed_of_sale": "sale_deed",
                    "lease": "lease",
                    "lease_deed": "lease",
                    "legal_notice": "legal_notice",
                    "notice": "legal_notice",
                    "court_order": "court_order",
                    "order": "court_order",
                    "title_record": "title_record",
                    "agreement": "agreement",
                    "unknown": "unknown",
                }
                parsed["document_type"] = doc_type_map.get(doc_type, doc_type)
            
            return parsed
        return None
    except json.JSONDecodeError as e:
        logger.warning("Groq JSON parsing failed (JSON error): %s", e)
        return None
    except Exception as exc:
        logger.warning("Groq field extraction failed, using regex fallback: %s", exc)
        return None


def _regex_extract(normalized: str, cleaned: str) -> dict[str, Any]:
    """Pure regex extraction — always available, used as fallback."""
    dates = sorted(set(DATE_PATTERN.findall(normalized)))[:30]
    amounts = sorted(set(AMOUNT_PATTERN.findall(normalized)))[:20]
    case_numbers = sorted(set(CASE_PATTERN.findall(normalized)))[:20]
    
    # Extract parties
    party_candidates = []
    for m in PARTY_LINE_PATTERN.finditer(cleaned):
        role = m.group(0).split(":")[0].split("-")[0].strip().lower()
        name = normalize_whitespace(m.group(1))
        party_candidates.append({"role": role, "name": name})
    
    deadlines = sorted(set(m.group(1) for m in NOTICE_DEADLINE_PATTERN.finditer(normalized)))[:10]
    
    # Extract property information
    property_mentions = _extract_properties(normalized, cleaned)
    
    return {
        "document_type": _detect_document_type(normalized),
        "parties": party_candidates[:20],
        "dates": dates,
        "amounts": [{"value": a, "context": ""} for a in amounts],
        "case_or_reference_numbers": case_numbers,
        "property_mentions": property_mentions,
        "jurisdiction": None,
        "subject_matter": None,
        "notice_deadlines": deadlines,
        "key_obligations": [],
        "confidence_notes": None,
        "keywords": _extract_keywords(normalized),
    }




def _extract_properties(normalized: str, cleaned: str) -> list[dict[str, str | None]]:
    """Extract property mentions from legal documents (plots, surveys, khata, khasra, etc.)."""
    properties = []
    
    # Extract plots
    for match in PROPERTY_PATTERN.finditer(cleaned):
        prop_id = normalize_whitespace(match.group(1))
        properties.append({
            "type": "plot",
            "identifier": prop_id,
            "location": None,
        })
    
    # Extract survey numbers
    for match in SURVEY_PATTERN.finditer(cleaned):
        survey_id = normalize_whitespace(match.group(1))
        properties.append({
            "type": "survey",
            "identifier": survey_id,
            "location": None,
        })
    
    # Extract khata numbers
    for match in KHATA_PATTERN.finditer(cleaned):
        khata_id = normalize_whitespace(match.group(1))
        properties.append({
            "type": "khata",
            "identifier": khata_id,
            "location": None,
        })
    
    # Extract khasra numbers
    for match in KHASRA_PATTERN.finditer(cleaned):
        khasra_id = normalize_whitespace(match.group(1))
        properties.append({
            "type": "khasra",
            "identifier": khasra_id,
            "location": None,
        })
    
    # Try to find location context for properties
    location_match = LOCATION_PATTERN.search(cleaned)
    if location_match and properties:
        location = normalize_whitespace(location_match.group(1))
        for prop in properties:
            if not prop["location"]:
                prop["location"] = location
    
    # Extract area information
    areas = AREA_PATTERN.findall(cleaned)
    if areas and properties:
        for area in areas[:1]:  # Take first area found
            if properties:
                properties[0]["area"] = area
    
    # Deduplicate
    seen = set()
    unique_props = []
    for prop in properties:
        key = (prop["type"], prop["identifier"])
        if key not in seen:
            seen.add(key)
            unique_props.append(prop)
    
    return unique_props[:30]


def _detect_document_type(text: str) -> str:
    lowered = text.lower()
    doc_types = {
        "sale_deed": ["sale deed", "deed of sale", "vendor", "purchaser", "consideration"],
        "lease": ["lease deed", "lessor", "lessee", "rent", "tenancy"],
        "legal_notice": ["legal notice", "notice", "reply within", "advocate"],
        "court_order": ["court", "order", "petition", "respondent", "judge"],
        "title_record": ["title", "encumbrance", "mutation", "survey", "khata", "khasra"],
        "agreement": ["agreement", "party of the first part", "party of the second part"],
    }
    scores = {k: sum(1 for t in v if t in lowered) for k, v in doc_types.items()}
    best, score = max(scores.items(), key=lambda x: x[1])
    return best if score > 0 else "unknown"


def _extract_keywords(text: str, limit: int = 18) -> list[str]:
    stop = {
        "the", "and", "for", "that", "this", "with", "from", "have", "has", "was",
        "were", "shall", "will", "party", "document", "said", "thereof", "whereas",
        "hereby", "into", "been", "being", "under", "over", "such", "after", "before",
    }
    tokens = re.findall(r"\b[A-Za-z][A-Za-z-]{3,}\b", text.lower())
    counts = Counter(t for t in tokens if t not in stop)
    return [word for word, _ in counts.most_common(limit)]
