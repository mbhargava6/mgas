"""
Redactor — merges annotation layers, deduplicates spans, assigns consistent tags,
applies redactions to produce anonymized output text.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from worker.pipeline.pass1_regex import AnnotationLayer, Entity  # type: ignore


@dataclass
class RedactionResult:
    original_text: str
    redacted_text: str
    redaction_map: dict[str, str]          # tag → entity_type (e.g. "[PERSON_001]" → "PERSON")
    annotation_layer: list[dict]           # serialisable list of entity dicts
    entity_count: int = 0


def merge_and_redact(
    text: str,
    pass1: AnnotationLayer,
    pass2: AnnotationLayer,
    pass3_additional: list[Entity],
) -> RedactionResult:
    """
    1. Merge all entity lists.
    2. Deduplicate overlapping spans (prefer higher confidence).
    3. Assign consistent [TYPE_nnn] tags (same matched_text → same tag within doc).
    4. Apply redactions.
    5. Return RedactionResult.
    """
    all_entities = pass1.entities + pass2.entities + pass3_additional

    # Sort by span_start, then prefer higher confidence
    all_entities.sort(key=lambda e: (e.span_start, -e.confidence))

    # Deduplicate: keep highest-confidence non-overlapping entities
    selected: list[Entity] = []
    last_end = -1
    for ent in all_entities:
        if ent.span_start >= last_end:
            selected.append(ent)
            last_end = ent.span_end
        else:
            # Overlap: keep if higher confidence than what's there
            if selected and ent.confidence > selected[-1].confidence:
                selected[-1] = ent
                last_end = ent.span_end

    # Assign consistent tags: same matched text → same tag number per type
    type_counters: dict[str, int] = {}
    text_to_tag: dict[str, str] = {}  # normalised matched_text → tag

    for ent in selected:
        normalised = ent.matched_text.strip().lower()
        # Base entity type (strip _RARE_SPECIALTY suffix)
        base_type = ent.entity_type.replace("_RARE_SPECIALTY", "").replace("_CANDIDATE", "")
        if normalised not in text_to_tag:
            type_counters[base_type] = type_counters.get(base_type, 0) + 1
            tag = f"[{base_type}_{type_counters[base_type]:03d}]"
            text_to_tag[normalised] = tag
        ent.tag = text_to_tag[normalised]

    # Build redaction map: tag → entity_type
    redaction_map: dict[str, str] = {}
    for ent in selected:
        base_type = ent.entity_type.replace("_RARE_SPECIALTY", "").replace("_CANDIDATE", "")
        redaction_map[ent.tag] = base_type

    # Apply redactions (process in reverse order to preserve char offsets)
    redacted_chars = list(text)
    for ent in reversed(selected):
        tag_chars = list(ent.tag)
        redacted_chars[ent.span_start:ent.span_end] = tag_chars

    redacted_text = "".join(redacted_chars)

    # Build serialisable annotation layer
    annotation_layer = []
    for ent in selected:
        annotation_layer.append({
            "span_start": ent.span_start,
            "span_end": ent.span_end,
            "entity_type": ent.entity_type,
            "tag": ent.tag,
            "confidence": ent.confidence,
            "source": ent.source,
            # NOTE: matched_text is included here for HITL review only.
            # It is encrypted at rest and never logged in the audit log.
        })

    return RedactionResult(
        original_text=text,
        redacted_text=redacted_text,
        redaction_map=redaction_map,
        annotation_layer=annotation_layer,
        entity_count=len(selected),
    )
