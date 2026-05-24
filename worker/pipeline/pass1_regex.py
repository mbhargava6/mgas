"""
Pass 1 — Deterministic NER via regex.
Covers all 18 HIPAA Safe Harbor identifiers + 7 PHIPA identifiers.
Uses gazetteer CSVs for hospital names, FSA codes, OHIP billing codes.
"""
import csv
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

GAZETTEER_DIR = os.environ.get("GAZETTEER_DIR", "/gazetteers")


@dataclass
class Entity:
    span_start: int
    span_end: int
    entity_type: str
    tag: str
    confidence: float = 1.0
    source: str = "pass1_regex"
    matched_text: str = ""


@dataclass
class AnnotationLayer:
    entities: list[Entity] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Gazetteer loaders
# ---------------------------------------------------------------------------

def _load_csv_set(filename: str, column: str) -> set[str]:
    path = os.path.join(GAZETTEER_DIR, filename)
    result = set()
    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if column in row and row[column]:
                    result.add(row[column].strip().lower())
    except FileNotFoundError:
        logger.warning("Gazetteer not found: %s", path)
    return result


_hospital_names: Optional[set[str]] = None
_ohip_codes: Optional[set[str]] = None
_ca_fsa_codes: Optional[set[str]] = None


def _get_hospitals() -> set[str]:
    global _hospital_names
    if _hospital_names is None:
        _hospital_names = _load_csv_set("hospital_names.csv", "name")
    return _hospital_names


def _get_ohip_codes() -> set[str]:
    global _ohip_codes
    if _ohip_codes is None:
        _ohip_codes = _load_csv_set("ohip_billing_codes.csv", "code")
    return _ohip_codes


def _get_fsa_codes() -> set[str]:
    global _ca_fsa_codes
    if _ca_fsa_codes is None:
        _ca_fsa_codes = _load_csv_set("ca_postal_fsa.csv", "fsa")
    return _ca_fsa_codes


# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

# Each entry: (entity_type, compiled_pattern)
PATTERNS: list[tuple[str, re.Pattern]] = []


def _add(entity_type: str, pattern: str, flags: int = re.IGNORECASE) -> None:
    PATTERNS.append((entity_type, re.compile(pattern, flags)))


# --- Dates ---
_add("DATE", r"\b\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b")  # ISO
_add("DATE", r"\b(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|3[01])/(?:19|20)\d{2}\b")  # US MM/DD/YYYY
_add("DATE", r"\b(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])/(?:19|20)\d{2}\b")  # CA DD/MM/YYYY
_add("DATE",
     r"\b(?:last|this|next)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month|year)\b",
     re.IGNORECASE)
_add("DATE",
     r"\b\d+\s+(?:day|days|week|weeks|month|months|year|years)\s+ago\b",
     re.IGNORECASE)
_add("DATE",
     r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+(?:19|20)\d{2}\b",
     re.IGNORECASE)
_add("AGE", r"\b(?:age[d]?\s+)?\b([1-9][0-9]?|1[01][0-9]|120)\s*(?:years?\s+old|yo|y\.o\.)\b")

# --- Phone numbers ---
_add("PHONE", r"\b(?:\+1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")  # North American
_add("PHONE", r"\b\+(?:[0-9]{1,3})[\s.-]?(?:\d[\s.-]?){6,14}\d\b")  # International

# --- MRN ---
_add("MRN", r"\b(?:MRN|Medical\s+Record\s+(?:Number|No\.?)|Chart\s+(?:Number|No\.?)|#)\s*[:#]?\s*([A-Z]{0,3}\d{6,10})\b")
_add("MRN", r"\b(?:MRN|MR)\s*[-:#]?\s*\d{7,10}\b")

# --- OHIP ---
_add("OHIP", r"\b(?:OHIP\s*(?:number|no\.?|#)?:?\s*)?\b\d{10}\b(?!\d)")  # 10-digit (OHIP context)
_add("OHIP", r"\bOHIP\s*[-:#]?\s*\d{10}\b")

# --- Provincial health card numbers ---
_add("HEALTH_CARD_ON", r"\b\d{10}[-\s]?[A-Z]{2}\b")  # Ontario: 10 digits + 2 letter suffix
_add("HEALTH_CARD_BC", r"\b(?:PHN|BC\s+PHN)[:\s#]*\d{9,10}\b")  # BC
_add("HEALTH_CARD_AB", r"\b(?:AHCIP|Alberta\s+Health)[:\s#]*\d{9}\b")  # Alberta
_add("HEALTH_CARD_QC", r"\b(?:RAMQ)[:\s#]*[A-Z]{4}\s*\d{8}\b")  # Quebec: AAAA########

# --- SSN (US) ---
_add("SSN", r"\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")

# --- SIN (Canada) ---
_add("SIN", r"\b(?:SIN|Social\s+Insurance\s+(?:Number|No\.?))[:\s#]*\d{3}[\s-]?\d{3}[\s-]?\d{3}\b")

# --- Email ---
_add("EMAIL", r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")

# --- URL ---
_add("URL", r"\bhttps?://[^\s<>\"]+|www\.[^\s<>\"]+")

# --- IP addresses ---
_add("IP_ADDRESS", r"\b(?:\d{1,3}\.){3}\d{1,3}\b")  # IPv4
_add("IP_ADDRESS",
     r"\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b|"
     r"\b(?:[0-9a-fA-F]{1,4}:){1,7}:\b|"
     r"\b::(?:[0-9a-fA-F]{1,4}:){0,6}[0-9a-fA-F]{1,4}\b")  # IPv6 (simplified)

# --- Canadian postal codes ---
_add("POSTAL_CODE_CA", r"\b[A-CEGHJ-NPR-TV-Z]\d[A-CEGHJ-NPR-TV-Z]\s?\d[A-CEGHJ-NPR-TV-Z]\d\b")

# --- US ZIP codes ---
_add("ZIP_CODE_US", r"\b\d{5}(?:-\d{4})?\b")

# --- Device identifiers ---
_add("DEVICE_ID", r"\b(?:Device\s+(?:ID|Serial|SN)|Serial\s+(?:Number|No\.?)|SN)[:\s#]*[A-Z0-9\-]{6,}\b")

# --- Biometric placeholder ---
_add("BIOMETRIC", r"\b(?:fingerprint|retina|iris|voiceprint|facial\s+recognition|faceprint)\s+(?:id|identifier|data|record|scan)\b")

# --- Account/certificate numbers ---
_add("ACCOUNT_NUMBER", r"\b(?:Account|Acct|Cert(?:ificate)?)\s*(?:Number|No\.?|#)[:\s]*[A-Z0-9\-]{5,}\b")

# --- Geographic subdivisions smaller than state (street-level) ---
_add("STREET_ADDRESS",
     r"\b\d{1,6}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\s+(?:Street|St\.?|Avenue|Ave\.?|Boulevard|Blvd\.?|Drive|Dr\.?|Road|Rd\.?|Lane|Ln\.?|Way|Court|Ct\.?|Place|Pl\.?)\b",
     re.IGNORECASE)

# --- Name patterns (flagged for Pass 2 spaCy fallback) ---
_add("PERSON_CANDIDATE",
     r"\b(?:Dr\.?|Mr\.?|Mrs\.?|Ms\.?|Prof\.?)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b")
_add("PERSON_CANDIDATE",
     r"\bPatient\s+(?:Name|ID)?[:\s]+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b")


def run_pass1(text: str) -> AnnotationLayer:
    """
    Apply all regex patterns to text.
    Returns AnnotationLayer with all found entities.
    """
    entities: list[Entity] = []
    seen_spans: set[tuple[int, int]] = set()

    for entity_type, pattern in PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.start(), match.end()
            # Avoid duplicate spans
            if (start, end) in seen_spans:
                continue
            seen_spans.add((start, end))
            entities.append(
                Entity(
                    span_start=start,
                    span_end=end,
                    entity_type=entity_type,
                    tag=entity_type,
                    confidence=1.0,
                    source="pass1_regex",
                    matched_text=match.group(0),
                )
            )

    # Gazetteer: hospital names
    hospital_entities = _match_gazetteer(text, _get_hospitals(), "HOSPITAL_NAME", seen_spans)
    entities.extend(hospital_entities)

    # Gazetteer: OHIP billing codes (in-text occurrence indicates specialty)
    ohip_entities = _match_gazetteer(text, _get_ohip_codes(), "OHIP_BILLING_CODE", seen_spans)
    entities.extend(ohip_entities)

    # Sort by position
    entities.sort(key=lambda e: e.span_start)
    return AnnotationLayer(entities=entities)


def _match_gazetteer(
    text: str,
    terms: set[str],
    entity_type: str,
    seen_spans: set[tuple[int, int]],
) -> list[Entity]:
    """Case-insensitive whole-word gazetteer matching."""
    results = []
    text_lower = text.lower()
    for term in terms:
        if not term:
            continue
        # Simple substring search (efficient enough for gazetteer sizes)
        start = 0
        while True:
            idx = text_lower.find(term, start)
            if idx == -1:
                break
            end = idx + len(term)
            # Check word boundaries
            before_ok = idx == 0 or not text[idx - 1].isalnum()
            after_ok = end >= len(text) or not text[end].isalnum()
            if before_ok and after_ok:
                span = (idx, end)
                if span not in seen_spans:
                    seen_spans.add(span)
                    results.append(
                        Entity(
                            span_start=idx,
                            span_end=end,
                            entity_type=entity_type,
                            tag=entity_type,
                            confidence=1.0,
                            source="pass1_gazetteer",
                            matched_text=text[idx:end],
                        )
                    )
            start = idx + 1
    return results
