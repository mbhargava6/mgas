"""
Pass 2 — NLP NER using spaCy.
Loads en_core_web_trf (GPU); falls back to en_core_web_lg (CPU).
Flags entities implying rare specialty through context.
"""
import logging
from dataclasses import dataclass, field
from typing import Optional

from worker.pipeline.pass1_regex import AnnotationLayer, Entity  # type: ignore

logger = logging.getLogger(__name__)

# Clinical terms that may indicate specialty/rarity
CLINICAL_TERMS = {
    "glioblastoma", "huntington", "amyotrophic", "als", "ehlers-danlos",
    "progeria", "fabry", "pompe", "gaucher", "niemann-pick", "prader-willi",
    "angelman", "rett syndrome", "maple syrup", "phenylketonuria", "pku",
    "cystic fibrosis", "haemophilia", "hemophilia", "sickle cell",
    "thalassemia", "marfan", "tuberous sclerosis", "neurofibromatosis",
    "specialist", "rare disease", "orphan", "unique presentation",
}

RARITY_SIGNALS = {
    "only", "sole", "unique", "one of", "rare", "specialist in",
    "only known", "extremely rare", "very rare", "infrequent",
}

_nlp = None
_model_name: Optional[str] = None


def _load_model():
    global _nlp, _model_name
    if _nlp is not None:
        return _nlp

    import spacy  # type: ignore

    # Try transformer model first (GPU-capable)
    for model in ["en_core_web_trf", "en_core_web_lg", "en_core_web_md", "en_core_web_sm"]:
        try:
            _nlp = spacy.load(model)
            _model_name = model
            logger.info("Loaded spaCy model: %s", model)
            return _nlp
        except OSError:
            logger.debug("spaCy model %s not available, trying next", model)

    raise RuntimeError(
        "No spaCy NLP model found. "
        "Install with: python -m spacy download en_core_web_lg"
    )


def _tokens_within_window(doc, entity_start_token: int, entity_end_token: int, window: int = 10):
    """Return token texts within ±window tokens of the entity."""
    start = max(0, entity_start_token - window)
    end = min(len(doc), entity_end_token + window)
    return [tok.text.lower() for tok in doc[start:end]]


def _is_rare_specialty_context(doc, ent) -> bool:
    """Check if entity appears with rarity signal words within 10 tokens."""
    context_tokens = _tokens_within_window(doc, ent.start, ent.end)
    context_text = " ".join(context_tokens)

    has_clinical = any(term in context_text for term in CLINICAL_TERMS)
    has_rarity = any(sig in context_text for sig in RARITY_SIGNALS)
    return has_clinical and has_rarity


def run_pass2(text: str, pass1_layer: AnnotationLayer) -> AnnotationLayer:
    """
    Run spaCy NER and return a merged annotation layer.
    Only adds entities not already covered by Pass 1.
    Flags rare specialty contexts.
    """
    try:
        nlp = _load_model()
    except RuntimeError as exc:
        logger.warning("Pass 2 NLP skipped: %s", exc)
        return AnnotationLayer(entities=[])

    # Build set of already-covered character spans from Pass 1
    covered_spans: set[tuple[int, int]] = {
        (e.span_start, e.span_end) for e in pass1_layer.entities
    }

    doc = nlp(text)
    new_entities: list[Entity] = []

    SPACY_TO_MGAS = {
        "PERSON": "PERSON",
        "ORG": "ORGANIZATION",
        "GPE": "LOCATION",
        "LOC": "LOCATION",
        "FAC": "FACILITY",
        "DATE": "DATE",
        "TIME": "DATE",
        "CARDINAL": "NUMBER",
        "MONEY": "FINANCIAL",
        "PRODUCT": "DEVICE_ID",
        "NORP": "DEMOGRAPHIC",
        "EVENT": "EVENT",
        "LANGUAGE": "LANGUAGE",
    }

    for ent in doc.ents:
        span = (ent.start_char, ent.end_char)
        # Skip if already covered (overlap check)
        if _overlaps_any(span, covered_spans):
            continue

        mgas_type = SPACY_TO_MGAS.get(ent.label_, ent.label_)

        # Only include PHI-relevant entity types
        if mgas_type not in {
            "PERSON", "ORGANIZATION", "LOCATION", "FACILITY",
            "DATE", "DEMOGRAPHIC", "FINANCIAL",
        }:
            continue

        is_rare = _is_rare_specialty_context(doc, ent)

        entity = Entity(
            span_start=ent.start_char,
            span_end=ent.end_char,
            entity_type=mgas_type + ("_RARE_SPECIALTY" if is_rare else ""),
            tag=mgas_type,
            confidence=0.85,  # NLP is slightly less certain than regex
            source="pass2_nlp",
            matched_text=ent.text,
        )
        new_entities.append(entity)
        covered_spans.add(span)

    new_entities.sort(key=lambda e: e.span_start)
    return AnnotationLayer(entities=new_entities)


def _overlaps_any(span: tuple[int, int], covered: set[tuple[int, int]]) -> bool:
    """Check if span overlaps with any span in the covered set (simple O(n) check)."""
    s, e = span
    for cs, ce in covered:
        if s < ce and e > cs:
            return True
    return False
